# Dead code and duplication report

**Audit date:** 2026-12-01  
**Target:** current working tree, including existing user edits  
**Status:** confirmed unused frontend imports and catch bindings removed; no components or features deleted

## Method and limits

Reviewed repository references with rg and ran the existing frontend oxlint script. Python static analyzers (Ruff/Vulture) and dependency graph tools were unavailable because Python cannot be launched and they are not installed as project tools. Static absence of a direct import is not sufficient to remove framework routes, public files, migration revisions, scripts, or deployment entry points. The root-level computer.gif is untracked user content and is explicitly preserved.

## Confirmed safe cleanup

The unused imports and catch bindings listed below were identified by frontend lint and have now been removed. Changes were limited to unused symbols.

| File and line | Candidate | Evidence | Risk / proposed action |
|---|---|---|---|
| frontend/src/components/chatbot/ChatbotWindow.jsx:9 | RefreshCw import | oxlint no-unused-vars | Low; remove import only. |
| frontend/src/pages/LoginPage.jsx:5 | ShieldCheck import | oxlint no-unused-vars | Low; remove import only. |
| frontend/src/components/chatbot/ChatInput.jsx:2 | CornerDownLeft import | oxlint no-unused-vars | Low; remove import only. |
| frontend/src/pages/AuditLogsPage.jsx:5 | ShieldAlert and Clock imports | oxlint no-unused-vars | Low; remove imports only. |
| frontend/src/pages/CategoryManagementPage.jsx:5 | ShieldAlert import | oxlint no-unused-vars | Low; remove import only. |
| frontend/src/pages/TicketDetailsPage.jsx:2,7,10 | Link, TableSkeleton, EmptyState, ArrowLeft imports | oxlint no-unused-vars | Low; remove imports only. Components remain used elsewhere and are not candidates for deletion. |
| frontend/src/context/AuthContext.jsx:20,49 | err catch bindings | oxlint no-unused-vars | Low; use optional catch binding or handle the error intentionally. |
| frontend/src/components/chatbot/ChatbotWindow.jsx:47,64,79,96,112 | err catch bindings | oxlint no-unused-vars | Low; use optional catch binding or handle intentionally. |
| frontend/src/pages/AuditLogsPage.jsx:41 | err catch binding | oxlint no-unused-vars | Low; use optional catch binding or handle intentionally. |
| frontend/src/pages/TicketDetailsPage.jsx:157 | err catch binding | oxlint no-unused-vars | Low; use optional catch binding or handle intentionally. |

## REQUIRES_REVIEW

| File and line | Candidate | Reference evidence | Risk / proposed action |
|---|---|---|---|
| frontend/public/computer.gif | Public asset with no source-text reference found | Public files can be referenced by URL at runtime or externally; rg found no local URL reference | Do not delete based on search alone. Confirm deployment and external usage. |
| frontend/src/components/UIComponents.jsx:91 | Exported EmptyState component | A separate EmptyState exists in TableControls.jsx; current pages import the UIComponents version | Similar name does not prove duplicate behavior. Compare props and callers before any consolidation. |
| frontend/src/services/firebase.js | Firebase app/analytics exports and startup initializer | No API consumers beyond the entry-point side-effect import; user confirmed Firebase is not used | Removed initializer, entry-point import, and npm dependency; resulting audit reports zero vulnerabilities. |
| frontend/src/assets/computer.gif | Imported by ChatbotIcon.jsx | Direct import found | Keep; active UI asset. |
| backend/app/services/chatbot/cleanup_service.py | CleanupService scheduled-job entry point | Called by its __main__ block and documented external cron invocation; no deployment schedule found | Keep pending confirmation of external scheduler; lack of in-app scheduler is not proof of dead code. |
| backend/scripts/*, backend/eval_bm25.py, backend/probe_register.py | Operational/evaluation scripts | Script entry points exist; some are documented only partially | Review developer and operator usage before removal. |
| backend/database/* SQL and backend/alembic/versions/* | SQL examples and historical migrations | Referenced by docs, deployment setup, migration chain, or operators | Keep; user prompt expressly protects historical migrations and DB assets. |
| changed provider modules and ChatMessage.jsx | Existing uncommitted edits | Git diff shows provider protocol/model-content updates and markup formatting | Preserve user edits. They are in scope for security review, not dead-code cleanup. |
| computer.gif at repository root | Untracked user file | Git status marks untracked | Keep; do not infer that it is disposable. |

## KEEP

- All FastAPI routes registered from backend/app/main.py, including routes without frontend references. They are public API surface and cannot be deleted from client reference searches alone.
- The Firebase initialization module and npm dependency were removed after the user confirmed Firebase is not used; no Firebase API consumers remained.
- The chatbot icon asset imported by ChatbotIcon.jsx.
- Alembic history, migration fixtures, tests, SQL setup/seed files, cron entry points, and external integration definitions until owner usage is established.

## REFACTOR candidates

- The project has two components named EmptyState (UIComponents.jsx and TableControls.jsx). Their existence is confirmed; behavioral duplication has not been established. Compare and consolidate only if the prop contracts and rendered states are equivalent.
- oxlint reports a callback initialization warning in frontend/src/components/chatbot/ChatbotWindow.jsx:33 and effect dependency/state warnings in several pages/contexts. These are maintainability or correctness candidates, not proven dead code; do not remove those effects or callbacks solely to silence lint.

## Scan evidence

Frontend lint exited successfully with warnings after cleanup. Remaining warnings concern hooks, callback initialization, render purity, and fast-refresh exports. No confirmed unused backend function, class, route, model, migration, or environment variable is reported because Python static analysis did not run. `frontend/src/services/firebase.js` was the only source module removed; see the final audit for the complete list.

