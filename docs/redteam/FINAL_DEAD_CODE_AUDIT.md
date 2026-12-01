# Final Dead Code Audit

**Date:** 2026-12-01  
**Method:** source/reference search, frontend lint, manifest/lockfile review, and build output inspection. Python execution and Python static-analysis tools were unavailable.

## Verified removals

- Removed unused Firebase Analytics initialization (`frontend/src/services/firebase.js` and its import from `main.jsx`) after confirming no code used Firebase APIs and the user confirmed Firebase was not used. Removed `firebase` from frontend dependencies and lockfile.
- Removed `@types/react` and `@types/react-dom`: no TypeScript source files, TypeScript config, or type-check script exist.
- Removed redundant Python requirements: standalone `pydantic` and `email-validator` were covered by `pydantic[email]`; standalone `argon2-cffi` was covered by `passlib[argon2]`.
- Removed unused `GeminiProvider` import from `chatbot_service.py` and unused `JSONResponse` import from `main.py`.
- Removed frontend unused imports and catch bindings listed in the previous audit; no component implementations were deleted.
- Simplified toast helpers by removing unnecessary `useCallback` wrappers, and removed a redundant `async`/`return await` in `ChatbotWindow`.

## Reviewed and retained

- `frontend/src/services/chatbotService.js` delegates to the shared `api.js` Axios instance; it is not a duplicate network client.
- Auth and toast contexts own state used across the application, so they remain justified.
- FastAPI routes, services, schemas, and models serve distinct HTTP, business, validation, and persistence responsibilities.
- Security middleware, ticket permission helpers, chatbot tool allowlisting, provider failover, and hybrid retrieval were retained because each protects or implements distinct behavior.
- The older `backend/app/services/chatbot/gemini_client.py` adapter has no application-runtime references, but tests still import its provider class. It remains until those tests are migrated and can run in a working Python environment.
- The two `EmptyState` components have not been proven behaviorally equivalent; they remain.
- Public/static assets, including `frontend/public/computer.gif` and the untracked root `computer.gif`, were preserved. No externally addressable/runtime-referenced asset was removed.
- No route, model, database migration, scheduled-job entry point, SQL asset, or operational script was deleted.

## Dependency audit

- `npm.cmd audit --package-lock-only --offline` reported **0 vulnerabilities** after removal of Firebase and its transitive dependency tree.
- Backend dependency audit could not run without Python. `requirements.txt` remains a set of compatible ranges rather than a lockfile.

## Confidence and limits

Frontend lint found no remaining unused-symbol errors. Its remaining warnings concern React effects/hooks, render purity, and fast-refresh exports. Complete backend dead-code confidence is limited until Python-based tests and reference analysis can run. No unverified candidate was deleted.
