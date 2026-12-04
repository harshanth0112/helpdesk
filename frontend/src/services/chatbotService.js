// Thin HTTP wrapper over services/api.js for ChatbotWindow and draft confirmation.
// Includes user-scoped in-flight request deduplication, short-lived TTL caching,
// AbortSignal cancellation, cache invalidation, and SSE streaming support.

import api from './api';

const CACHE_TTL_MS = 15_000;
const inFlightRequests = new Map();
const responseCache = new Map();

// Scope all cache/dedup keys to the current access token so cross-user cache leakage is impossible.
function getSessionScope() {
  const token = sessionStorage.getItem('access_token');
  if (!token) return 'anon';
  // Use the signature/tail segment + length as a lightweight per-token scope key.
  return `${token.length}:${token.slice(-16)}`;
}

function makeKey(operation, suffix = '') {
  return `${getSessionScope()}::${operation}::${suffix}`;
}

function getCached(key) {
  const entry = responseCache.get(key);
  if (!entry) return null;
  if (Date.now() > entry.expiresAt) {
    responseCache.delete(key);
    return null;
  }
  return entry.data;
}

function setCached(key, data, ttlMs = CACHE_TTL_MS) {
  responseCache.set(key, {
    data,
    expiresAt: Date.now() + ttlMs,
  });
}

function deduplicate(key, fetcher) {
  if (inFlightRequests.has(key)) {
    return inFlightRequests.get(key);
  }
  const promise = Promise.resolve()
    .then(fetcher)
    .finally(() => {
      inFlightRequests.delete(key);
    });
  inFlightRequests.set(key, promise);
  return promise;
}

function isAbortError(err) {
  return err?.name === 'AbortError' || err?.name === 'CanceledError' || err?.code === 'ERR_CANCELED';
}

export const chatbotService = {
  // Clear all cached chatbot responses (e.g., on login or logout).
  clearCache: () => {
    responseCache.clear();
    inFlightRequests.clear();
  },

  // Invalidate conversation list and optional conversation detail cache entries for current user.
  invalidateCache: (conversationId = null) => {
    const scopePrefix = `${getSessionScope()}::`;
    for (const key of responseCache.keys()) {
      if (!key.startsWith(scopePrefix)) continue;
      if (key.includes('::listConversations::')) {
        responseCache.delete(key);
      } else if (conversationId != null && key.includes(`::getConversationDetails::${conversationId}:`)) {
        responseCache.delete(key);
      }
    }
  },

  // Fetch active (unexpired) chat conversations for the signed-in user.
  listConversations: async ({ limit = 50, offset = 0, signal, forceRefresh = false } = {}) => {
    const cacheKey = makeKey('listConversations', `${limit}:${offset}`);
    if (!forceRefresh) {
      const cached = getCached(cacheKey);
      if (cached) return cached;
    }

    return deduplicate(cacheKey, async () => {
      const response = await api.get('/chatbot/conversations', {
        params: { limit, offset },
        signal,
      });
      setCached(cacheKey, response.data);
      return response.data;
    });
  },

  // Create a new conversation session with a 7-day retention window.
  createConversation: async () => {
    const response = await api.post('/chatbot/conversations');
    chatbotService.invalidateCache();
    return response.data;
  },

  // Load message history for a specific owned conversation (paginated tail by default).
  getConversationDetails: async (conversationId, { limit = 50, offset = 0, signal, forceRefresh = false } = {}) => {
    const cacheKey = makeKey('getConversationDetails', `${conversationId}:${limit}:${offset}`);
    if (!forceRefresh) {
      const cached = getCached(cacheKey);
      if (cached) return cached;
    }

    return deduplicate(cacheKey, async () => {
      const response = await api.get(`/chatbot/conversations/${conversationId}`, {
        params: { limit, offset },
        signal,
      });
      setCached(cacheKey, response.data);
      return response.data;
    });
  },

  // Permanently delete an owned conversation and its messages.
  deleteConversation: async (conversationId) => {
    await api.delete(`/chatbot/conversations/${conversationId}`);
    chatbotService.invalidateCache(conversationId);
  },

  // routes/chatbot.py returns reply content, citations and any ticket draft.
  sendMessage: async (conversationId, content, { signal } = {}) => {
    const response = await api.post(
      `/chatbot/conversations/${conversationId}/messages`,
      { content },
      { signal }
    );
    chatbotService.invalidateCache(conversationId);
    return response.data;
  },

  // Stream assistant reply tokens via Server-Sent Events (SSE) for low TTFT.
  // Falls back to non-streaming sendMessage if the streaming endpoint is unavailable.
  sendMessageStream: async (
    conversationId,
    content,
    { onToken, onMeta, onDone, signal } = {}
  ) => {
    const baseUrl = api.defaults.baseURL || 'http://127.0.0.1:8000/api/v1';
    const url = `${baseUrl}/chatbot/conversations/${conversationId}/messages/stream`;

    const doFetch = (token) =>
      fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'text/event-stream',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({ content }),
        signal,
      });

    let token = sessionStorage.getItem('access_token');
    let res = await doFetch(token);

    // Handle expired access token via refresh endpoint once before failing.
    if (res.status === 401) {
      const refreshToken = sessionStorage.getItem('refresh_token');
      if (refreshToken) {
        const refreshRes = await api.post('/auth/refresh', { refresh_token: refreshToken });
        const { access_token, refresh_token: newRefreshToken } = refreshRes.data;
        sessionStorage.setItem('access_token', access_token);
        if (newRefreshToken) {
          sessionStorage.setItem('refresh_token', newRefreshToken);
        }
        res = await doFetch(access_token);
      }
    }

    if (res.status === 404 || res.status === 405) {
      // Graceful fallback if streaming route is not enabled on the server.
      const data = await chatbotService.sendMessage(conversationId, content, { signal });
      onDone?.(data);
      return data;
    }

    if (!res.ok) {
      let detail = 'Failed to deliver message. Please retry.';
      try {
        const errBody = await res.json();
        if (errBody?.detail) detail = errBody.detail;
      } catch {
        // Ignore non-JSON error body
      }
      const err = new Error(detail);
      err.status = res.status;
      throw err;
    }

    if (!res.body) {
      const data = await chatbotService.sendMessage(conversationId, content, { signal });
      onDone?.(data);
      return data;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    let finalPayload = null;

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const events = buffer.split('\n\n');
      buffer = events.pop() || '';

      for (const rawEvent of events) {
        if (!rawEvent.trim()) continue;
        let eventType = 'message';
        const dataLines = [];

        for (const line of rawEvent.split('\n')) {
          if (line.startsWith('event:')) {
            eventType = line.slice(6).trim();
          } else if (line.startsWith('data:')) {
            dataLines.push(line.slice(5).trim());
          }
        }

        if (dataLines.length === 0) continue;
        const dataStr = dataLines.join('\n');
        let parsed;
        try {
          parsed = JSON.parse(dataStr);
        } catch {
          parsed = { text: dataStr };
        }

        if (eventType === 'token') {
          onToken?.(parsed.text || '');
        } else if (eventType === 'meta') {
          onMeta?.(parsed);
        } else if (eventType === 'done') {
          finalPayload = parsed;
          onDone?.(parsed);
        } else if (eventType === 'error') {
          const err = new Error(parsed.detail || 'Failed to deliver message. Please retry.');
          throw err;
        }
      }
    }

    chatbotService.invalidateCache(conversationId);
    return finalPayload;
  },

  // The confirmation route saves the draft through ticket_service.py.
  confirmTicket: async (draftData) => {
    const response = await api.post('/chatbot/tickets/confirm', draftData);
    return response.data;
  },

  isAbortError,
};
