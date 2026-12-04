# Frontend performance audit — 2026-12-02

## Scope and method

Inspected the React 19/Vite 8 frontend entry, routing, providers, API client, pages, dashboard shell, chat, styles, package tree, assets, and existing browser tests. Built with `npm.cmd run build` and served `dist` through `vite preview` on `127.0.0.1:5191`. Browser measurements used local installed Chrome headless via `frontend/tests/performance-audit.mjs`. The original 58-request/17.6 MB observation came from Vite development mode and is not a production baseline.

## Findings

| Severity | Finding, root cause, affected files | Action and evidence |
| --- | --- | --- |
| High | Every route was statically imported by `frontend/src/App.jsx`; the initial production bundle included dashboard charts, admin, tickets, and chat. | Added route-level `React.lazy` with a loading fallback. Initial login JavaScript fell from one 943.51 KB file to approximately 346.5 KB across entry, icon runtime, page and icons. Cold transfer fell from 280,481 to 131,455 bytes in the same local setup. |
| Medium | The chat window and its API/UI logic loaded with the dashboard launcher; `frontend/src/components/chatbot/ChatbotWidget.jsx`. | Lazy-load `ChatbotWindow` when opened. Focused browser regression confirms it is absent from login requests. Real-API chat interaction passed; authenticated first-load transfer savings were not measured. |
| Medium | Audit log form changes triggered fetching before submit and submit fetched again; requests were not cancelled. `frontend/src/pages/AuditLogsPage.jsx`. | Separate draft and applied filters, fetch only on applied state or page change, cancel superseded requests. Mocked authenticated browser test observes one initial and one submitted request. |
| Medium | Animated chatbot GIF is 1,623,817 bytes and requested on authenticated launcher load; `frontend/src/assets/computer.gif`, `ChatbotIcon.jsx`. | Left intact to preserve animation. Compress or replace only after visual comparison and authenticated transfer measurement. |
| Low | Vite emits small shared icon modules, raising login requests from 5 to 10; `lucide-react` imports. | Retained automatic splitting: transfer fell 53% and requests remain below 20. A manual vendor chunk has no measured benefit. |
| Low | Vite preview returned gzip for CSS/JS and 304 responses on revisits, but production CDN/server headers are unknown. | Verify deployment compression and long-lived caching for hashed assets; keep HTML revalidated. Do not cache authenticated API responses in public caches. |
| Medium | The authenticated workspace initially failed mobile axe checks for muted text, two unnamed audit pager buttons and an unlabeled status select; `DashboardLayout.jsx`, `index.css`, `AuditLogsPage.jsx`, `TicketDetailsPage.jsx`. | Darkened small workspace labels and named controls. The isolated real-API workspace test reports zero serious/critical axe violations. |
| Medium | Chat launcher appeared above the open navigation backdrop; `ChatbotWidget.jsx`, `DashboardLayout.jsx`. | Lowered and hid the launcher while mobile navigation is open. Isolated workspace test confirms it is below the backdrop. |

## Runtime and network review

`AuthContext` restores a session only when a token exists and calls `/auth/me`; login calls `/auth/login` then `/auth/me` to obtain the full role profile. `api.js` shares one refresh request across concurrent 401s. No browser response caching was added. The dashboard already starts stats and recent-ticket requests in parallel, and `MyTicketsPage` uses server pagination (10 rows) with request aborts on filter changes. Large table virtualization is not warranted by this page size. No periodic polling was found. A disposable real API/database fixture verified role-specific workflows; their runtime profiles and response sizes were not measured.

## Limits and readiness

The local preview is not the deployed host. CPU and slow-network emulation were run only after optimization, so those results have no comparable before value. Lighthouse CLI is not installed; no Lighthouse score, INP, production CDN cache policy, or real-user metric is claimed. The disposable fixture passed authenticated ticket, chat, logout, role, admin and invalid-session/refresh workflows; staging behavior remains untested. Exact pixel comparisons against tracked `HEAD` differ after the intentional contrast correction and pre-existing local UI work; captured screenshots need manual review. **Recommendation: hold production release until deployed-host performance and visual signoff are complete.**
