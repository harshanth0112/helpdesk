# Security Remediation Report

**Date:** 2026-12-01

## Changes made

- `backend/app/config.py`: production settings reject the development JWT fallback, JWT secrets shorter than 32 characters, and a missing/default standalone DB password.
- `backend/app/core/permissions.py`: employees may comment only on their own tickets and cannot create internal notes; technicians may comment only when assigned; admin behavior remains allowed.
- `backend/app/routes/api.py`: database health failures log only exception class and return a generic HTTP 503 response.
- `backend/app/routes/auth.py`: forgot-password requests are limited to 3/minute/IP; response remains generic.
- `backend/app/services/attachment_service.py`: uploaded MIME is derived from extension; common signatures and DOCX/XLSX archive members are checked; files are read in 64 KiB chunks and rejected above 10 MiB; resolved download paths must remain under the upload directory.
- `frontend/src/services/api.js`: concurrent 401 responses in the same page context share one refresh request.
- `frontend/src/main.jsx` and `frontend/src/services/firebase.js`: removed the unused Firebase Analytics startup initializer, based on the user's confirmation that the project does not use Firebase; removed the `firebase` dependency from `package.json` and lockfile.
- `backend/app/main.py`: middleware documentation now describes the headers actually set.
- Focused tests were added or extended for production settings, ticket comments, DB health failures, upload spoofing/size, and forgot-password throttling.
- Confirmed unused frontend imports/catch bindings were removed; see `DEAD_CODE_CLEANUP_REPORT.md`.

## Limitations and follow-up

- Backend tests could not be executed because the Python launcher is unavailable/broken in this environment. Added tests are not represented as passing.
- Frontend refresh concurrency was not dynamically tested; cross-tab behavior and atomic refresh-token consumption on the backend remain unresolved.
- The 10 MiB handler cap limits application buffering but does not prove the multipart parser or deployment proxy rejects large ingress bodies early.
- Format checks do not scan malware and do not fully parse image/PDF/document content.
- CSP was not introduced because it needs validation against deployed frontend/API integrations. The inaccurate middleware comment was corrected.
- `npm audit --package-lock-only --offline` reports zero vulnerabilities after removing Firebase and its transitive dependency tree. Backend dependency audit remains pending.
- No production DB, records, secrets, or live services were modified or inspected. No commit or push was performed.
