# Dead Code Cleanup Report

**Review date:** 2026-12-01

## Completed cleanup

Removed confirmed unused imports/catch bindings and redundant setup identified by source search and frontend lint:

- `ChatbotWindow.jsx`: `RefreshCw` and five unused `err` catch bindings.
- `LoginPage.jsx`: `ShieldCheck`.
- `ChatInput.jsx`: `CornerDownLeft`.
- `AuditLogsPage.jsx`: `ShieldAlert`, `Clock`, and one unused `err` binding.
- `CategoryManagementPage.jsx`: `ShieldAlert`.
- `TicketDetailsPage.jsx`: `Link`, `TableSkeleton`, `EmptyState`, `ArrowLeft`, and the unused error binding from the download catch.
- `AuthContext.jsx`: two unused `err` catch bindings.
- `ToastContext.jsx`: unnecessary `useCallback` wrappers around local helpers.
- `ChatbotWindow.jsx`: redundant `async`/`return await` wrapper; the active orchestration service's unused `GeminiProvider` import was removed.
- `main.jsx` / `services/firebase.js`: Firebase Analytics startup side effect and module; no Firebase API consumers existed and the user confirmed it was unused.
- Frontend manifest/lock: `firebase`, `@types/react`, and `@types/react-dom` (no TypeScript source/configuration exists).
- `backend/requirements.txt`: duplicate Pydantic/email-validator and Argon2 declarations already supplied by `pydantic[email]` and `passlib[argon2]`.

Removed the unused Firebase service module and redundant dependency declarations. No application components, functions, routes, migrations, public assets, or environment settings were deleted. No backend function/class dead code was asserted because Python static-analysis tooling was unavailable.

## Preserved items requiring more evidence

- `frontend/public/computer.gif` and root-level untracked `computer.gif` were preserved; public/runtime references and user ownership make search absence insufficient evidence for removal.
- The Firebase Analytics initializer had no API consumers beyond its startup side effect. Per the user's confirmation that Firebase is not used, its entry-point import and source module were removed, and `firebase` was removed from the manifest and lockfile.
- Duplicate `EmptyState` names were not consolidated because equivalent behavior and contracts were not established.
- Backend scripts, scheduled cleanup entry points, SQL assets, and historical migrations were retained.
- Pre-existing user edits to chatbot provider files and `ChatMessage.jsx` were preserved.

## Verification

`npm.cmd run lint` exits successfully after cleanup. Remaining warnings include React hook/state-in-effect, render-purity, and fast-refresh warnings. `npm.cmd audit --package-lock-only --offline` reports zero vulnerabilities after removing Firebase. Backend dead-code scans were not run because the Python launcher could not start its configured interpreter. See `FINAL_DEAD_CODE_AUDIT.md` for the full updated inventory.
