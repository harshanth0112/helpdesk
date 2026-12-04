// Owns active conversation, message history and in-flight UI state.

import React, { useState, useEffect, useRef, useCallback } from 'react';
import { ChatbotHeader } from './ChatbotHeader';
import { ChatSidebar } from './ChatSidebar';
import { ChatMessage } from './ChatMessage';
import { ChatInput } from './ChatInput';
import { SuggestedQuestions } from './SuggestedQuestions';
import { TypingIndicator } from './TypingIndicator';
import { chatbotService } from '../../services/chatbotService';
import { AlertTriangle } from 'lucide-react';
import { ChatbotIcon } from './ChatbotIcon';

const MESSAGES_PAGE_SIZE = 50;

// Main chat window managing conversations, message history, and ticket confirmation.
export const ChatbotWindow = ({ onClose }) => {
  const [conversations, setConversations] = useState([]);
  const [activeConversationId, setActiveConversationId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [hasMoreMessages, setHasMoreMessages] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [sending, setSending] = useState(false);
  const [streamingContent, setStreamingContent] = useState('');
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [error, setError] = useState(null);

  const messagesEndRef = useRef(null);
  const sendingRef = useRef(false);
  const selectSeqRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  // Smooth-scroll the message pane to the newest message, stream chunk, or typing indicator.
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending, streamingContent]);

  // Load message history for the selected conversation and collapse mobile sidebar.
  const selectConversation = useCallback(async (convId) => {
    const reqSeq = ++selectSeqRef.current;
    setActiveConversationId(convId);
    setError(null);
    setHasMoreMessages(false);
    try {
      const details = await chatbotService.getConversationDetails(convId, {
        limit: MESSAGES_PAGE_SIZE,
        offset: 0,
      });
      if (!mountedRef.current || reqSeq !== selectSeqRef.current) return;
      setMessages(details.messages || []);
      setHasMoreMessages(Boolean(details.has_more));
      if (window.innerWidth < 640) {
        setSidebarOpen(false);
      }
    } catch (err) {
      if (!mountedRef.current || reqSeq !== selectSeqRef.current) return;
      if (!chatbotService.isAbortError(err)) {
        setError('Failed to load conversation history.');
      }
    }
  }, []);

  // Create a fresh backend conversation and switch the active chat view to it.
  const handleNewChat = useCallback(async () => {
    setError(null);
    try {
      const newConv = await chatbotService.createConversation();
      if (!mountedRef.current) return;
      setConversations((prev) => [newConv, ...prev]);
      setActiveConversationId(newConv.id);
      setMessages([]);
      setHasMoreMessages(false);
      if (window.innerWidth < 640) {
        setSidebarOpen(false);
      }
    } catch {
      if (mountedRef.current) {
        setError('Failed to create a new conversation.');
      }
    }
  }, []);

  // Load earlier messages when the user requests older conversation history.
  const handleLoadEarlierMessages = useCallback(async () => {
    if (!activeConversationId || loadingMore || !hasMoreMessages) return;
    setLoadingMore(true);
    try {
      const details = await chatbotService.getConversationDetails(activeConversationId, {
        limit: MESSAGES_PAGE_SIZE,
        offset: messages.length,
      });
      if (!mountedRef.current) return;
      const older = details.messages || [];
      if (older.length > 0) {
        setMessages((prev) => {
          const existingIds = new Set(prev.map((m) => m.id));
          const uniqueOlder = older.filter((m) => !existingIds.has(m.id));
          return [...uniqueOlder, ...prev];
        });
      }
      setHasMoreMessages(Boolean(details.has_more));
    } catch {
      if (mountedRef.current) {
        setError('Failed to load earlier messages.');
      }
    } finally {
      if (mountedRef.current) {
        setLoadingMore(false);
      }
    }
  }, [activeConversationId, hasMoreMessages, loadingMore, messages.length]);

  // Initial load on mount: deduplicated in chatbotService so StrictMode triggers only 1 network request.
  useEffect(() => {
    let cancelled = false;

    const init = async () => {
      setLoading(true);
      setError(null);
      try {
        const data = await chatbotService.listConversations();
        if (cancelled || !mountedRef.current) return;
        setConversations(data);
        if (data.length > 0) {
          await selectConversation(data[0].id);
        } else {
          await handleNewChat();
        }
      } catch (err) {
        if (!cancelled && mountedRef.current && !chatbotService.isAbortError(err)) {
          setError('Could not load conversations. Please try again.');
        }
      } finally {
        if (!cancelled && mountedRef.current) {
          setLoading(false);
        }
      }
    };

    init();
    return () => {
      cancelled = true;
    };
  }, [selectConversation, handleNewChat]);

  // Pick a replacement only when deleting the active conversation.
  const handleDeleteConversation = useCallback(async (convId) => {
    try {
      await chatbotService.deleteConversation(convId);
      if (!mountedRef.current) return;
      setConversations((prev) => {
        const remaining = prev.filter((c) => c.id !== convId);
        if (activeConversationId === convId) {
          if (remaining.length > 0) {
            selectConversation(remaining[0].id);
          } else {
            handleNewChat();
          }
        }
        return remaining;
      });
    } catch {
      if (mountedRef.current) {
        setError('Failed to delete conversation.');
      }
    }
  }, [activeConversationId, selectConversation, handleNewChat]);

  // Submit a user message (from ChatInput or SuggestedQuestions) with duplicate-submit guard & SSE streaming.
  const handleSendMessage = useCallback(async (textToSend) => {
    const trimmed = (textToSend || '').trim();
    if (!trimmed || sendingRef.current) return;

    sendingRef.current = true;
    setSending(true);
    setStreamingContent('');
    setError(null);

    try {
      // Create a conversation on the backend first if the user sends a message before one is selected.
      let targetConvId = activeConversationId;
      if (!targetConvId) {
        const newConv = await chatbotService.createConversation();
        if (!mountedRef.current) return;
        setConversations((prev) => [newConv, ...prev]);
        targetConvId = newConv.id;
        setActiveConversationId(targetConvId);
      }

      // Show the user message immediately.
      const tempUserMsg = {
        id: `tmp-user-${Date.now()}`,
        role: 'user',
        content: trimmed,
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, tempUserMsg]);

      // Optimistically update "New Conversation" title in sidebar without an extra listConversations() call.
      setConversations((prev) =>
        prev.map((c) => {
          if (c.id === targetConvId && c.title === 'New Conversation') {
            const cleanTitle = trimmed.length > 40 ? `${trimmed.slice(0, 40)}...` : trimmed;
            return { ...c, title: cleanTitle };
          }
          return c;
        })
      );

      let accumulated = '';
      const response = await chatbotService.sendMessageStream(targetConvId, trimmed, {
        onToken: (chunk) => {
          if (!mountedRef.current) return;
          accumulated += chunk;
          setStreamingContent(accumulated);
        },
        onDone: (finalPayload) => {
          if (!mountedRef.current || !finalPayload) return;
          setStreamingContent('');
          setMessages((prev) => [
            ...prev,
            {
              id: finalPayload.id,
              role: 'assistant',
              content: finalPayload.content,
              ticket_draft: finalPayload.ticket_draft,
              sources: finalPayload.sources,
              created_at: finalPayload.created_at,
            },
          ]);
        },
      });

      // If stream ended without an explicit 'done' event (defensive fallback)
      if (!response && accumulated && mountedRef.current) {
        setStreamingContent('');
        setMessages((prev) => [
          ...prev,
          {
            id: `tmp-assistant-${Date.now()}`,
            role: 'assistant',
            content: accumulated,
            created_at: new Date().toISOString(),
          },
        ]);
      }
    } catch (err) {
      if (mountedRef.current && !chatbotService.isAbortError(err)) {
        setStreamingContent('');
        setError(err.response?.data?.detail || err.message || 'Failed to deliver message. Please retry.');
      }
    } finally {
      sendingRef.current = false;
      if (mountedRef.current) {
        setSending(false);
        setStreamingContent('');
      }
    }
  }, [activeConversationId]);

  // Forward confirmed ticket draft data from TicketDraftCard to POST /chatbot/tickets/confirm.
  const handleConfirmTicket = useCallback((draftData) => chatbotService.confirmTicket(draftData), []);

  const toggleSidebar = useCallback(() => {
    setSidebarOpen((prev) => !prev);
  }, []);

  return (
    <div className="flex h-[min(560px,calc(100dvh_-_6rem_-_env(safe-area-inset-bottom)))] w-[calc(100vw_-_1.5rem)] flex-col overflow-hidden rounded-lg border border-neutral-300 bg-neutral-100 font-sans text-neutral-900 shadow-2xl z-50 sm:h-[560px] sm:max-h-[85vh] sm:w-[480px]">
      <ChatbotHeader
        onClose={onClose}
        onNewChat={handleNewChat}
        toggleSidebar={toggleSidebar}
        sidebarOpen={sidebarOpen}
      />

      <div className="flex flex-1 overflow-hidden relative">
        {/* Sidebar History Pane */}
        {sidebarOpen && (
          <div className="absolute inset-y-0 left-0 z-20 sm:static sm:z-auto">
            <ChatSidebar
              conversations={conversations}
              activeId={activeConversationId}
              onSelectConversation={selectConversation}
              onNewChat={handleNewChat}
              onDeleteConversation={handleDeleteConversation}
            />
          </div>
        )}

        <div className="flex-1 flex flex-col bg-white overflow-hidden">
          {/* Welcome Screen & Suggested questions when no messages */}
          {messages.length === 0 && !loading && !sending && (
            <div className="overflow-y-auto flex-1">
              <div className="p-4 sm:p-5 text-center space-y-2 bg-gradient-to-b from-cyan-50/40 to-white border-b border-neutral-200">
                <div className="w-14 h-14 sm:w-16 sm:h-16 mx-auto rounded-2xl bg-white border border-neutral-200 p-2 flex items-center justify-center shadow-md">
                  <ChatbotIcon className="w-full h-full" alt="IT Helpdesk Logo" />
                </div>
                <h4 className="font-bold text-sm sm:text-base text-neutral-900">IT Helpdesk Assistant</h4>
                <p className="text-xs text-neutral-600 max-w-sm mx-auto leading-relaxed">
                  Hello! I'm your IT Helpdesk Assistant. I can help troubleshoot technical problems,
                  explain your support tickets, and create a support request when needed. What can I help you with today?
                </p>
              </div>

              <SuggestedQuestions onSelectQuestion={handleSendMessage} />
            </div>
          )}

          {(messages.length > 0 || sending) && (
            <div className="flex-1 overflow-y-auto p-4 space-y-2 bg-neutral-50/40">
              {hasMoreMessages && (
                <div className="text-center pb-2">
                  <button
                    type="button"
                    onClick={handleLoadEarlierMessages}
                    disabled={loadingMore}
                    className="px-3 py-1 text-[11px] font-mono text-neutral-600 bg-white border border-neutral-200 rounded hover:bg-neutral-100 disabled:opacity-50"
                  >
                    {loadingMore ? 'Loading earlier messages…' : 'Load earlier messages'}
                  </button>
                </div>
              )}

              {messages.map((msg) => (
                <ChatMessage
                  key={msg.id}
                  message={msg}
                  onConfirmTicket={handleConfirmTicket}
                />
              ))}

              {streamingContent && (
                <ChatMessage
                  message={{
                    id: 'streaming-assistant',
                    role: 'assistant',
                    content: streamingContent,
                    created_at: null,
                  }}
                  onConfirmTicket={handleConfirmTicket}
                />
              )}

              {sending && !streamingContent && <TypingIndicator />}
              <div ref={messagesEndRef} />
            </div>
          )}

          {error && (
            <div className="p-2.5 bg-red-50 border-t border-red-200 text-red-800 text-xs flex items-center justify-between">
              <div className="flex items-center gap-1.5 truncate">
                <AlertTriangle className="w-3.5 h-3.5 text-red-600 shrink-0" />
                <span className="truncate">{error}</span>
              </div>
              <button
                onClick={() => setError(null)}
                className="text-[10px] font-mono underline hover:text-red-900 shrink-0 ml-2"
              >
                Dismiss
              </button>
            </div>
          )}

          <ChatInput
            onSend={handleSendMessage}
            disabled={sending}
          />
        </div>
      </div>
    </div>
  );
};
