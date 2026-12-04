# Optimization log — 2026-12-02

| Change | Files | Reason | Validation |
| --- | --- | --- | --- |
| Lazy-load public pages, authenticated layout, dashboard, ticket and admin routes with a route loading state. | `frontend/src/App.jsx` | Keep non-login modules out of the production login entry. | Production build PASS; browser asset-regression PASS; cold login transfer 280,481 → 131,455 bytes. |
| Load chat window on launcher activation. | `frontend/src/components/chatbot/ChatbotWidget.jsx` | Avoid chat UI code until requested. | Build PASS; login asset-regression PASS; real-API chat interaction PASS. |
| Apply audit filters once and abort obsolete fetches. | `frontend/src/pages/AuditLogsPage.jsx` | Prevent duplicate filter requests and stale results. | Mocked browser test PASS, two requests total for initial load and one apply. |
| Use an installed Chrome binary for browser QA; remove forced sandbox mode. Pass Chrome through disposable fixture. | `frontend/playwright.config.js`, `frontend/tests/isolated_run.py` | Bundled Chromium was absent; forced sandbox caused page setup timeouts. | Public suite PASS: 66 tests; isolated real-API workspace tests PASS: 3/3. |
| Add repeatable production login measurement and focused regression checks. | `frontend/tests/performance-audit.mjs`, `frontend/tests/performance-regression.spec.js` | Preserve reproducible request/transfer and route-isolation evidence. | Script PASS; focused tests PASS (4/4). |
| Correct authenticated mobile contrast, control names and chat stacking. | `frontend/src/index.css`, `frontend/src/layouts/DashboardLayout.jsx`, `frontend/src/components/chatbot/ChatbotWidget.jsx`, `frontend/src/pages/AuditLogsPage.jsx`, `frontend/src/pages/TicketDetailsPage.jsx` | Isolated axe and mobile drawer checks found real accessibility failures. | Isolated workspace test PASS: zero serious/critical axe findings, zero sustained horizontal overflow findings, chat below backdrop. |
| Wait for lazy route shell and viewport layout, verify token expiry, and reuse the disposable admin session across reference/current views. | `frontend/tests/workspace.spec.js` | Redirect/resize timing caused false failures; a sixth login exceeded the real API's 5/minute rate limit. Exact pixel equality is invalid after intentional contrast and older reference UI. | Isolated tests PASS: 3/3; 36 desktop screenshot pairs remain recorded for manual review. |

No backend contract, token storage, RBAC route list, package, or dependency was changed for this audit. Existing unrelated local modifications were preserved.
