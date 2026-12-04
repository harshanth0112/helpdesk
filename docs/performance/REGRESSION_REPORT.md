# Regression report — 2026-12-02

| Check | Result | Evidence / limit |
| --- | --- | --- |
| Production build | PASS | `npm.cmd run build`, Vite 8.3.8, exit 0 after route and audit-log changes. |
| Lint execution | PASS | `npm.cmd run lint`, exit 0. Existing warnings remain in auth, registration, chat, ticket and admin files; no lint failure. |
| Public browser suite | PASS | Production preview, installed Chrome: 66 tests passed (including four focused performance/security regressions) across 320, 360, 375, 390, 412, 430, 768, 1024, 1280, 1440 and 1920 px, including mobile axe checks, navigation and registration validation. |
| Login route isolation | PASS | Focused Playwright test confirms dashboard, layout, chat window and GIF are absent from login requests. |
| Audit filter request count | PASS | Mocked authenticated browser test: one initial request; typing caused none; one request on submit. |
| Authenticated lifecycle | PASS | `backend/.venv/Scripts/python.exe frontend/tests/isolated_run.py tests/workspace.spec.js`: disposable SQLite/API, production assets; 3/3 tests passed. Employee, admin and technician ticket lifecycle, login/logout, assignment, status, notifications and chat passed. |
| Authenticated mobile layout and accessibility | PASS | Same isolated run: zero persistent horizontal overflow findings at tested widths, chat below open drawer, zero serious/critical axe findings across nine workspace routes. |
| Exact desktop screenshot comparison | FAIL | 36/36 tracked-commit pixel pairs differed after the intentional contrast change and existing local UI work. Screenshots and difference list remain in `frontend/test-results/evidence/`; manual visual signoff is NOT TESTED. Exact pixel equality was removed as an automated gate because its reference predates those changes. |
| Session expiry | PASS | Isolated real-API browser test: invalid access token plus valid refresh token restored the dashboard and rotated access; invalid access and refresh tokens redirected to login and cleared storage. |
| Cold/warm production login browser timing | PASS | `tests/performance-audit.mjs` ran on production preview before and after changes; numbers in `BEFORE_AFTER_METRICS.md`. |
| Slow-network/CPU mobile emulation | PASS | After-only CDP test at 320, 360, 390, 414, 768 px; no before comparison. |
| Lighthouse audits | BLOCKED | Lighthouse package/CLI unavailable locally. No score fabricated. |
| INP and real-device touch responsiveness | NOT TESTED | No field telemetry or physical device run. |
| API payload size, deployed compression/cache headers | NOT TESTED | The disposable backend was functional, but response-size profiling and deployed hosting were not measured. Preview gzip/304 observed only. |

**Release recommendation:** HOLD pending deployed-host performance/cache validation, Lighthouse and manual desktop visual review. Functional authenticated, session-expiry and mobile accessibility tests passed on the disposable fixture.
