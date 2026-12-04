# Mobile Phase 2 validation

## Scope and evidence

The frontend was reviewed across the public routes, employee and technician ticket flows, admin directory pages, shared dashboard shell, dialogs, tables, notifications, and chat components. Backend and API behavior were not changed for this phase. Existing working-tree changes from earlier tasks were preserved.

| Check | Status | Evidence |
| --- | --- | --- |
| Production build | PASS | `npm.cmd run build` in `frontend`; Vite completed. |
| Lint errors | PASS | `npm.cmd run lint -- --quiet` in `frontend`; no errors. |
| Git whitespace | PASS | `git diff --check`; exit code 0. |
| Automated mobile viewport tests | BLOCKED | Browser native pipe unavailable; installed Chrome and Edge headless processes terminated before screenshots. |
| Desktop screenshot comparison | BLOCKED | No browser screenshot could be captured. |
| Authenticated workflows | NOT TESTED | No browser session or test accounts were available. |
| Accessibility automation | BLOCKED | No runnable browser automation or axe setup. Static semantics and keyboard behavior were reviewed in code. |
| Unit and integration tests | NOT TESTED | Frontend has no test script or test runner configured. |

## Findings and fixes

| Severity | Root cause | Fix |
| --- | --- | --- |
| High | Mobile ticket list used a wide desktop table. | Added a mobile card view retaining ticket ID, title, category, status, priority, requester, technician, created and updated dates, and view action. Desktop table remains at `md` and above. |
| High | Mobile navigation drawer did not trap focus or lock background scroll. | Added Escape handling, focus return, route-selection focus, scroll lock, and a viewport-fitting drawer width. |
| Medium | Chat history used mouse-only row interaction and hid deletion until hover. | Added keyboard-selectable row buttons and visible mobile delete controls. |
| Medium | Small-screen cards, controls, notifications and chat panel were cramped or could collide with safe areas. | Added mobile-only density, 44px targets, safe-area placement, dynamic-height chat window and wrapping for long ticket content. |
| Medium | Admin table scrolling lacked a keyboard-accessible named region. | Added labelled, focusable scroll regions and a mobile-only table minimum width. |
| Low | Mobile ticket cards omitted the last update date. | Added the update date and an Updated sort option supported by the existing API. |

## Browser blocker diagnosis

- The bundled Browser computer-use connection returned: `Computer Use native pipe is unavailable: failed to connect native pipe`.
- Chrome 158.0.8127.37 and Edge 158.0.4370.33 are installed. Both headless launches exited with a GPU-process fatal error before producing a screenshot, even with GPU acceleration disabled.
- Playwright, Puppeteer, Selenium WebDriver, Firefox, chromedriver, and geckodriver were not present in the local frontend environment.
- Plugin discovery found a cloud browser option, but it is unconnected and cannot access this local `127.0.0.1` app without a reachable deployment.

## Manual test checklist

Run `npm.cmd run dev` in `frontend`. Use authorized employee, technician, and admin test accounts against a non-production backend with representative tickets, long text, empty lists and at least two pages of results.

At each viewport below, inspect horizontal page overflow, clipped text, overlapping fixed controls, readable form inputs, visible focus, modal fit, scrolling, and touch target size:

`320×568`, `360×800`, `375×667`, `390×844`, `412×915`, `430×932`, `768×1024`, `1024×768`, `1280×720`, `1440×900`, `1920×1080`. Also rotate one small phone and one large phone to landscape.

1. Public: open home, sign in, register, forgot password, and reset password. Check keyboard zoom, validation text, success and error messages.
2. Navigation: open the mobile drawer; Tab and Shift+Tab through it; press Escape and verify focus returns to Menu; reopen and select a route; verify the drawer closes and focus reaches workspace content. Check background scroll remains locked while open.
3. Dashboard: review loading, populated, empty, and error states. Check metric cards and charts at narrow widths.
4. Tickets: search, filter, sort each supported field, reverse order, paginate, open a long-title card, and verify ID, category, status, priority, requester, technician, created and updated dates. Repeat with no tickets and 20+ tickets.
5. Ticket workflow: create a ticket, upload an attachment, view details, add a comment, download an attachment, and exercise assignment/status controls with authorized roles. Check error recovery.
6. Admin: review users, pending registrations, categories, audit logs, and recycle bin. Scroll each table horizontally with touch and keyboard. Open each confirmation dialog and verify focus, close control, and content scrolling.
7. Chat: open the panel, toggle history, select and delete a conversation, type a long message, send it, and check the virtual keyboard does not hide the composer.
8. Toasts: trigger success and error notices; verify they can be read and dismissed without blocking primary controls.
9. Desktop regression: capture the same routes and states at 1024, 1280, 1440 and 1920 pixels from the pre-mobile revision and current working tree. Compare sidebar, tables, forms, dialogs, typography, spacing and navigation interactions.

## Performance and release decision

The Vite build still warns about a JavaScript chunk above 500 kB (about 943 kB minified). Route-level splitting is a separate architectural change and was not introduced into this mobile-only phase. Reduced-motion support already exists in global CSS.

**Release recommendation: HOLD.** Build and static checks pass, but the required viewport, interaction, accessibility and desktop visual checks are blocked or not tested. Complete the manual checklist or restore a working browser automation runtime before declaring the mobile experience production-ready.
