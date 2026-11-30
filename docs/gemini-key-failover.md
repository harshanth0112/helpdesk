# Gemini key failover and request-budget operations

## Current behavior

The backend `GeminiKeyManager` owns generation and embedding requests. Its aggregate request window and per-user chatbot windows use in-memory, process-local deques protected by a thread lock. They count outbound API attempts, including retries. Process restart clears these windows; each application worker or replica has an independent budget. With `N` workers, the effective aggregate allowance can approach `N × GEMINI_MAX_REQUESTS_PER_MINUTE`.

The current deployment configuration does not use Redis for these budgets. Authentication route limits are SlowAPI per-IP limits; with the default in-memory SlowAPI storage, those counters are also process-local. Do not treat either as a cross-worker/global quota.

Configured Gemini keys are server-side only. They are attempted in deterministic order with duplicate values removed. Temporary provider/network failures may retry and fail over within the bounded configuration. Project-scoped quota errors do not trigger key rotation. Key rotation is not a way to bypass provider project quotas, billing, or account restrictions.

## Future shared Redis budget (not implemented)

If the service is scaled across workers, introduce a shared Redis-backed budget as a separate change:

1. Give the manager a small budget-store interface and implement a Redis adapter; retain an in-memory adapter for isolated unit tests only.
2. Reserve budget atomically (Lua script or an equivalent Redis transaction) using a time-window/token-bucket algorithm. Use separate namespaced counters for environment, service-wide Gemini attempts, and authenticated user IDs. Set expirations on all window keys.
3. Reserve once for **each** outbound provider attempt, including retries and embedding calls. Never create one budget per API key; all configured keys consume the same service budget.
4. Emit counters for allowed, denied, and unavailable reservations without logging keys, prompts, or tokens. Alert before the configured cap is exhausted.

**Redis outage policy:** fail closed for provider calls with a sanitized temporary-service response (HTTP 503 with a bounded `Retry-After`), and do not silently fall back to process-local counters or another API key. Where it is safe to do so, retrieval may still return BM25-only results; do not claim Gemini generation succeeded. Apply a similarly explicit policy to authentication rate-limit storage—prefer rejecting protected auth flows while the shared limiter is unavailable over silently disabling brute-force limits. Configure health checks and alerts for Redis availability before enabling this architecture.

No Redis dependency or deployment setting is introduced by this document.
