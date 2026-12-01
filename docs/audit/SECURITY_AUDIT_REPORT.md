# Security audit report

**Audit date:** 2026-12-01  
**Repository baseline:** branch main, commit cd6d214f58eb6863f5f1e6f2fc66966d0b9078e1  
**Review target:** checked-out working tree, including existing user changes  
**Status:** initial static audit with remediation status recorded below; Python execution remains unverified

## Scope and method

Reviewed the FastAPI routes, security dependencies, ticket and chatbot services, configuration, upload handling, frontend authentication/API flow, migrations, manifests, deployment configuration, tests, and project security documentation. The worktree has existing edits in three chatbot provider modules and frontend ChatMessage.jsx, plus an untracked computer.gif. These were preserved. Environment files were not opened and no credential values are reproduced here.

Standards checked: OWASP Top 10:2025, OWASP API Security Top 10:2023, OWASP Top 10 for LLM Applications:2025, and ASVS 5.0.0. Findings cite versioned category IDs where applicable. This is a source review, not a penetration test. Python tests, dynamic endpoint tests, database checks, and API fuzzing could not run because Python is not launchable in this environment. Frontend lint and production build ran; results appear below.

## Summary

| Severity | Confirmed findings |
|---|---:|
| Critical | 0 |
| High | 1 |
| Medium | 5 |
| Low | 2 |
| Informational | 0 |

Confirmed findings are implementation facts with a credible impact. Whether the production secret fallback is actually active depends on deployment environment values, which were not inspected. Several additional items are marked suspected and require deployment or concurrency verification.

## Confirmed findings

### SEC-001 — Production can fall back to a known JWT signing secret

- **Severity:** High; **confidence:** High for the unsafe fallback, production exploitability conditional
- **Standards:** OWASP A02:2025 Security Misconfiguration; A04:2025 Cryptographic Failures; API2:2023 Broken Authentication; CWE-798 (Use of Hard-coded Credentials)
- **Affected:** backend/app/config.py:19-24, 100-120; backend/app/core/security.py:56-80; backend/render.yaml environment declarations
- **Evidence:** Settings supplies a fixed development JWT secret when JWT_SECRET_KEY is absent. JWT encode and decode use that setting. Render declares the key as externally supplied, but the application does not fail startup in production if it is absent or left at the fallback. The database password also has a development fallback.
- **Impact:** If a production deployment omits the override, someone who knows the source default can forge HS256 tokens and impersonate users, including administrators. Production configuration was not read, so active exposure is unverified.
- **Safe reproduction:** In an isolated test configuration, instantiate production settings without JWT_SECRET_KEY and confirm the fallback remains accepted; never attempt this against production.
- **Remediation:** Require non-default, sufficiently strong JWT and database credentials in production settings and fail startup when missing or equal to development defaults. Keep development defaults isolated to local development.
- **Regression tests:** Production settings reject missing/default secrets; normal development settings and token validation remain functional.
- **Status:** Remediated in `backend/app/config.py`; regression tests added in `backend/tests/test_config.py`. Runtime verification is pending because Python is unavailable.

### SEC-002 — Ticket comment authorization omits requester and assignee checks

- **Severity:** Medium; **confidence:** High
- **Standards:** OWASP A01:2025 Broken Access Control; API1:2023 Broken Object Level Authorization; CWE-862 (Missing Authorization)
- **Affected:** backend/app/core/permissions.py:25-34; backend/app/routes/tickets.py:351-370
- **Evidence:** The helper docstring says employees may comment only on their own tickets and technicians only on assigned tickets. Its implementation calls global ticket access validation and only rejects employees when is_internal is true. The route invokes this helper before inserting comments. Global ticket visibility is explicitly an application rule for reading tickets, so that rule alone is not counted as a finding.
- **Impact:** Any approved employee can add public comments to another employee’s ticket. A technician can add comments, including internal notes, to tickets not assigned to them. This allows unauthorized modification and may expose internal operational discussion to technicians without an assignment relationship.
- **Safe reproduction:** In a local test database, create two employees and a technician plus a ticket owned by one employee; attempt comments as the other employee and as the unassigned technician.
- **Remediation:** Enforce the role-specific ownership/assignment policy in the helper or route, retaining the documented admin exception and internal-note policy.
- **Regression tests:** Own-ticket employee comment succeeds; other-ticket employee and unassigned technician comments fail; assigned technician/admin permissions and internal-note rules remain correct.
- **Status:** Remediated in `backend/app/core/permissions.py`; route-level regression coverage added in `backend/tests/test_rbac.py`. Runtime verification is pending.

### SEC-003 — Database health route returns raw exception details with HTTP 200

- **Severity:** Medium; **confidence:** High
- **Standards:** OWASP A10:2025 Mishandling of Exceptional Conditions; API8:2023 Security Misconfiguration; CWE-209 (Generation of Error Message Containing Sensitive Information)
- **Affected:** backend/app/routes/api.py:21-39
- **Evidence:** The route catches all exceptions and includes str(e) in a JSON response. It does not raise an error status when the database is disconnected. The route has no authentication dependency.
- **Impact:** A public caller may receive database driver, host, schema, or connection diagnostics. Monitoring can also treat a failed database check as HTTP success.
- **Safe reproduction:** In a local test, force the DB dependency to raise a synthetic exception and inspect response status/body.
- **Remediation:** Return a generic health status with a non-success status when the dependency cannot ping; log sanitized diagnostic context server-side.
- **Regression tests:** Healthy DB response succeeds; failed DB response is non-2xx, contains no exception text, and emits a sanitized server log.
- **Status:** Remediated in `backend/app/routes/api.py`; deterministic healthy/failing dependency tests added in `backend/tests/test_api.py`. Runtime verification is pending.

### SEC-004 — Attachment type checks trust client metadata and skip checks for three extensions

- **Severity:** Medium; **confidence:** High
- **Standards:** OWASP A05:2025 Injection; API8:2023 Security Misconfiguration; CWE-434 (Unrestricted Upload of File with Dangerous Type)
- **Affected:** backend/app/services/attachment_service.py:65-99; backend/app/routes/tickets.py:421-434, 481-490
- **Evidence:** The service uses UploadFile.content_type, which comes from the multipart request, as its detected MIME type. It accepts .txt, .docx, and .xlsx regardless of MIME type, and does not inspect file signatures or parse the file format. Download uses the stored MIME type and sends a file response.
- **Impact:** Authenticated users with access to a ticket can store arbitrary bytes under allowed extensions and distribute them as attachments. The upload check does not establish that the payload is actually the declared format. The evidence does not establish direct browser script execution; downloads are sent as attachments.
- **Safe reproduction:** In a local test, upload arbitrary non-document bytes with an allowed filename and a client-declared allowlisted MIME type; confirm whether the service stores them.
- **Remediation:** Validate actual file content with format-aware checks, use a conservative allowlist, and serve downloads with safe content-disposition and nosniff behavior. Consider malware scanning appropriate to the deployment.
- **Regression tests:** Valid formats accepted; mismatched content, spoofed MIME, malformed office documents, and disallowed types rejected; authorized download behavior preserved.
- **Status:** Remediated in `backend/app/services/attachment_service.py` with extension-derived MIME and content checks; spoofed-content regression coverage added. Runtime verification is pending. Content checks are format signatures/structure checks, not malware scanning or full format parsing.

### SEC-005 — Attachment size limit is enforced only after the whole file is read into memory

- **Severity:** Medium; **confidence:** High
- **Standards:** OWASP API4:2023 Unrestricted Resource Consumption; OWASP A06:2025 Insecure Design; CWE-400 (Uncontrolled Resource Consumption)
- **Affected:** backend/app/services/attachment_service.py:32, 75-89; backend/app/routes/tickets.py:421-428
- **Evidence:** The service calls await file.read() without a size argument, creates a complete in-memory byte string, and only then checks the 10 MB limit. The application-level check therefore does not bound memory used per request. No request-body cap was identified in the reviewed ASGI configuration.
- **Impact:** Concurrent authenticated uploads larger than the allowed size can consume memory before being rejected. The actual deployment proxy body limit was not verified.
- **Safe reproduction:** In an isolated test, submit an oversized multipart file and observe that it is fully read before rejection; do not load-test production.
- **Remediation:** Enforce request limits at the proxy/server and stream files in bounded chunks, aborting as soon as the configured limit is exceeded.
- **Regression tests:** Over-limit uploads stop before full buffering, temporary files are cleaned up, and valid-size uploads still work.
- **Status:** Partially remediated in `backend/app/services/attachment_service.py`: bounded chunk reads reject above 10 MiB before application-memory buffering of the full file. No ASGI/proxy request-body cap was configured or verified, so multipart parser/spool ingress remains deployment-dependent. Regression test added; runtime verification is pending.

### SEC-006 — Password reset has no explicit rate limit

- **Severity:** Medium; **confidence:** High
- **Standards:** OWASP A07:2025 Authentication Failures; API4:2023 Unrestricted Resource Consumption; CWE-770 (Allocation of Resources Without Limits)
- **Affected:** backend/app/routes/auth.py:234-269; backend/app/services/auth_service.py:307-336
- **Evidence:** The route accepts unauthenticated requests, creates a reset token and schedules an email for active accounts, but unlike register/login/refresh it has no SlowAPI limit. The service does not enforce a per-user reset-send cooldown. Response text is generic, which is a useful anti-enumeration protection but not an abuse limit.
- **Impact:** Repeated requests can generate reset records and email dispatches, enabling email harassment and provider/resource consumption.
- **Safe reproduction:** In a local test with a mocked email dispatcher, issue repeated reset requests and count scheduled sends.
- **Remediation:** Add appropriate IP and account keyed throttling or cooldowns without revealing whether an address exists; ensure limits behave correctly across application instances.
- **Regression tests:** Limits apply to repeated requests; existing generic responses and normal reset delivery remain intact.
- **Status:** Remediated with a 3-per-minute IP limit on the forgot-password route; generic response behavior retained. Regression coverage added in `backend/tests/test_auth.py`. SlowAPI's deployment-wide multi-instance behavior is not verified.

### SEC-007 — Documented Content Security Policy is not sent

- **Severity:** Low; **confidence:** High
- **Standards:** OWASP A02:2025 Security Misconfiguration; ASVS 5.0.0 configuration verification
- **Affected:** backend/app/main.py:53-71
- **Evidence:** The middleware docstring lists Content-Security-Policy and X-XSS-Protection, but the response only sets X-Content-Type-Options, X-Frame-Options, HSTS, Referrer-Policy, and X-Permitted-Cross-Domain-Policies. No CSP header is set here.
- **Impact:** The code and its security documentation disagree, and the browser receives no CSP from this middleware. CSP can reduce impact of a future injection flaw; its absence is not evidence of an existing XSS vulnerability.
- **Safe reproduction:** Inspect response headers from a local application response.
- **Remediation:** Either configure a CSP compatible with the frontend and integrations or correct the documentation to match the intended policy. Test the policy in report-only mode before enforcement if necessary.
- **Regression tests:** Assert the intended security headers and frontend asset/API behavior.
- **Status:** Documentation mismatch remediated by correcting the middleware docstring. A Content-Security-Policy is still not configured; choose and verify one separately against deployed frontend integrations before enabling it.

### SEC-008 — Concurrent 401 refresh handling can race token rotation

- **Severity:** Low; **confidence:** Medium (source-level behavior; concurrency not executed)
- **Standards:** OWASP A07:2025 Authentication Failures; API2:2023 Broken Authentication; CWE-362 (Race Condition)
- **Affected:** frontend/src/services/api.js:28-55; backend/app/services/auth_service.py:219-279
- **Evidence:** Each failed request independently attempts refresh; there is no shared in-flight refresh promise/queue. Backend refresh rotation treats presentation of an already revoked token as token theft and revokes all active refresh tokens for that user. Several simultaneous 401 responses can therefore send the same refresh token more than once; ordering may cause the later request to revoke the newly issued token.
- **Impact:** Concurrent requests near access-token expiry may unexpectedly log the user out. This is primarily a reliability/security-control interaction, not a confirmed unauthorized access path.
- **Safe reproduction:** In isolated frontend/backend tests, expire an access token and trigger several simultaneous API calls using one refresh token.
- **Remediation:** Serialize refresh in the client and make server rotation atomic with a conditional consume operation; keep replay detection for genuinely reused tokens.
- **Regression tests:** Multiple concurrent 401s result in a single refresh and all original requests retry; actual replay remains rejected.
- **Status:** Partially remediated in `frontend/src/services/api.js` using a shared in-flight refresh promise for requests in one page context. Backend refresh consumption is not made atomic, and cross-tab behavior was not addressed. No frontend concurrency test was run.

## Suspected items requiring further verification

| ID | Severity | Area | Evidence and reason not confirmed |
|---|---|---|---|
| SUS-001 | Medium | LLM prompt injection and retrieval trust | User text is redacted and tool execution is allowlisted and argument-validated. Prompt instructions and tool guards reduce risk, but prompt injection cannot be established or dismissed by static review alone. Test adversarial user prompts and poisoned knowledge documents in an isolated environment. |
| SUS-002 | Low | Multi-instance rate-limit consistency | SlowAPI is configured with its default limiter construction and the Gemini key manager keeps process-local counters. Deployment scaling/storage settings were not verified; limits may be per process rather than global. |
| SUS-003 | Low | Attachment path containment | Download containment uses string startswith after resolving a DB path. Generated paths are rooted under UPLOAD_DIR, and no user-controlled file_path write was found. A path-prefix sibling edge exists if DB contents can be changed; no reachable attacker write path was established. |
| SUS-004 | Informational | Firebase client project configuration | Firebase is imported for Analytics and configuration is embedded in frontend source. Firebase browser configuration is normally public; project API restrictions and deployed Firebase rules are external and were not inspected. Do not treat this value as a private server credential without evidence. |

## Endpoint inventory

Inventory is derived from the 56 HTTP route handlers in backend/app/routes and backend/app/main.py. Middleware is not an endpoint. “Auth” means a valid current user; where roles are not stated, service rules may further restrict mutation. All request schemas and exact response models are visible at the cited route declarations. Only register, login, and refresh have explicit SlowAPI route limits in the reviewed auth router; chatbot message generation has a process-local per-user application limit.

| Method and path | Handler | Access / explicit limit | Inputs and database behavior / notes |
|---|---|---|---|
| GET / | main.root | Public | No DB; service root response. |
| GET /health | api.health_check | Public | No DB. |
| GET /health/db | api.database_health_check | Public | SELECT 1; generic 503 on DB errors after SEC-003 remediation. |
| GET /api/v1 | api.api_v1_root | Public | No DB. |
| POST /api/v1/auth/register | auth.register | Public; 10/min/IP | RegisterRequest; creates pending employee and schedules email. |
| POST /api/v1/auth/login | auth.login | Public; 5/min/IP | LoginRequest; DB credential checks and token creation. |
| POST /api/v1/auth/refresh | auth.refresh_token | Public; 20/min/IP | RefreshRequest; token rotation; race interaction: SEC-008. |
| POST /api/v1/auth/logout | auth.logout | Auth | LogoutRequest; revokes supplied refresh token. |
| POST /api/v1/auth/forgot-password | auth.forgot_password | Public; 3/min/IP after remediation | ForgotPasswordRequest; reset row/email; SEC-006. |
| POST /api/v1/auth/reset-password | auth.reset_password | Public; no explicit limit | ResetPasswordRequest; consumes reset token and updates password. |
| GET /api/v1/auth/me | auth.me | Auth | Returns UserMeResponse. |
| POST /api/v1/auth/change-password | auth.change_password | Auth | ChangePasswordRequest; changes current user credential. |
| GET /api/v1/tickets/stats/dashboard | tickets.get_dashboard_stats | Auth | Aggregates ticket/user counts; role-scoped query. |
| POST /api/v1/tickets | tickets.create_ticket | Auth | TicketCreate; creates ticket and audit/notifications. |
| GET /api/v1/tickets | tickets.list_tickets | Auth | Query filters, page size 1–100; global visibility is documented. |
| GET /api/v1/tickets/categories | tickets.list_active_categories | Auth | Lists active categories. |
| GET /api/v1/tickets/team-members | tickets.get_team_members | Auth | Returns approved user names, email, role. |
| GET /api/v1/tickets/{ticket_id} | tickets.get_ticket | Auth | Ticket read; global visibility is documented. |
| PUT /api/v1/tickets/{ticket_id} | tickets.put_update_ticket | Auth | TicketPutUpdate; service checks role/ownership. |
| PATCH /api/v1/tickets/{ticket_id} | tickets.patch_ticket_general | Auth | Untyped dict dispatches to status/priority/assignment/title updates; service validation follows. |
| DELETE /api/v1/tickets/{ticket_id} | tickets.delete_ticket | Admin | Optional SoftDeleteRequest; soft delete. |
| PATCH /api/v1/tickets/{ticket_id}/status | tickets.patch_status | Auth | TicketStatusUpdate; state machine and email task. |
| PATCH /api/v1/tickets/{ticket_id}/priority | tickets.patch_priority | Auth; service admin-only | TicketPriorityUpdate. |
| PATCH /api/v1/tickets/{ticket_id}/assign | tickets.patch_assign | Auth; service admin-only | TicketAssignUpdate; notification/email. |
| GET /api/v1/tickets/{ticket_id}/history | tickets.get_ticket_history | Auth | Returns ticket audit rows. |
| POST /api/v1/tickets/{ticket_id}/comments | tickets.add_comment | Auth | CommentCreate; permission gap SEC-002. |
| GET /api/v1/tickets/{ticket_id}/comments | tickets.get_comments | Auth | Lists comments; employees filter internal notes. |
| DELETE /api/v1/tickets/{ticket_id}/comments/{comment_id} | tickets.delete_comment | Admin | SoftDeleteRequest; soft deletion. |
| POST /api/v1/tickets/{ticket_id}/attachments | tickets.upload_attachment | Auth | Multipart UploadFile; upload findings SEC-004/005. |
| GET /api/v1/tickets/{ticket_id}/attachments | tickets.list_attachments | Auth | Lists attachment metadata. |
| DELETE /api/v1/tickets/{ticket_id}/attachments/{attachment_id} | tickets.delete_attachment | Admin | SoftDeleteRequest; soft deletion. |
| GET /api/v1/tickets/attachments/{attachment_id}/download | tickets.download_attachment | Auth | Authorized FileResponse; path check in service. |
| GET /api/v1/tickets/user/notifications | tickets.get_my_notifications | Auth | Optional unread_only; user-scoped query. |
| PATCH /api/v1/tickets/user/notifications/{notification_id}/read | tickets.mark_read | Auth | User-scoped update. |
| GET /api/v1/admin/users/pending | admin.list_pending_users | Admin | Lists pending user response records. |
| GET /api/v1/admin/users | admin.list_users | Admin | Optional approval_status; user list. |
| PATCH /api/v1/admin/users/{user_id}/approve | admin.approve_user | Admin | UserApproveRequest; updates approval and schedules email. |
| PATCH /api/v1/admin/users/{user_id}/reject | admin.reject_user | Admin | UserRejectRequest; updates approval and schedules email. |
| PATCH /api/v1/admin/users/{user_id}/role | admin.update_user_role | Admin | UserRoleUpdate; changes role. |
| PATCH /api/v1/admin/users/{user_id}/status | admin.update_user_status | Admin | UserStatusUpdate; changes account state and revokes refresh tokens. |
| GET /api/v1/admin/audit-logs | admin.get_audit_logs | Admin | Page size 1–100; filters and audit data. |
| GET /api/v1/admin/technicians/workload | admin.get_technicians_workload | Admin | Counts workload per technician. |
| GET /api/v1/admin/analytics | admin.get_analytics | Admin | Optional date filters; aggregate queries. |
| GET /api/v1/admin/categories | admin.list_categories | Admin | Lists categories. |
| POST /api/v1/admin/categories | admin.create_category | Admin | CategoryCreate; inserts category. |
| PATCH /api/v1/admin/categories/{category_id} | admin.update_category | Admin | CategoryUpdate; updates category. |
| DELETE /api/v1/admin/users/{user_id} | admin.delete_user | Admin | SoftDeleteRequest; soft delete and safeguards. |
| DELETE /api/v1/admin/categories/{category_id} | admin.delete_category | Admin | SoftDeleteRequest; soft delete. |
| GET /api/v1/admin/recycle-bin/{entity} | admin.get_recycle_bin | Admin | Bounded pagination and filters. |
| POST /api/v1/admin/recycle-bin/{entity}/{record_id}/restore | admin.restore_deleted_record | Admin | Restore request/path; restores eligible entity. |
| GET /api/v1/chatbot/conversations | chatbot.list_conversations | Auth | Lists current user’s non-expired conversations; not paginated. |
| POST /api/v1/chatbot/conversations | chatbot.create_conversation | Auth | Creates conversation. |
| GET /api/v1/chatbot/conversations/{conversation_id} | chatbot.get_conversation_details | Auth | Ownership and expiry filter; returns messages. |
| DELETE /api/v1/chatbot/conversations/{conversation_id} | chatbot.delete_conversation | Auth | Owner-scoped delete. |
| POST /api/v1/chatbot/conversations/{conversation_id}/messages | chatbot.send_message | Auth; per-process user limit | SendMessageRequest; RAG/provider/tools; bounded message schema. |
| POST /api/v1/chatbot/tickets/confirm | chatbot.confirm_ticket_creation | Auth | ConfirmTicketRequest; category check and ticket service. |

## Positive controls observed

- JWT validation resolves a current user from the database and rejects deleted, pending, rejected, suspended, or inactive accounts.
- Public registration assigns the employee role instead of accepting a role from the client; password hashes use Argon2.
- Refresh/reset tokens are generated randomly and stored hashed. Refresh replay detection is implemented, though concurrent client refresh behavior needs testing (SEC-008).
- Admin routes generally use role dependencies; ticket priority and assignment also enforce admin role in the service layer.
- Ticket list sorting uses an allowlist and pagination is bounded to 100; audit and recycle-bin queries are paginated.
- Chat conversations are filtered by authenticated owner and expiry. Model tools are explicitly allowlisted and Pydantic-validated, and ticket draft creation requires a separate authenticated confirmation.
- SQLAlchemy query construction observed uses parameterized ORM expressions. No raw dynamic SQL injection path was confirmed in reviewed routes.
- Email service uses an explicit timeout and avoids logging the webhook secret or full payload.
- Frontend renders chatbot message content as ordinary React text nodes, not raw HTML. The message component inspected does not use dangerouslySetInnerHTML.

## Verification record

- Backend: pytest command unavailable; Python launcher cannot start its configured interpreter. No backend test result is claimed.
- Frontend lint: npm.cmd run lint exited 0 with warnings, including unused imports and unused catch variables listed in DEAD_CODE_REPORT.md, React effect dependency/state warnings, and a callback initialization warning in ChatbotWindow.jsx.
- Frontend build: npm.cmd run build exited 0. Vite reported a JavaScript chunk larger than 500 kB.
- Dependency advisory scan: npm audit --package-lock-only completed once after network approval; it reported four high-severity dependency findings for @grpc/grpc-js 1.9.16 through Firebase’s transitive Firestore dependency path. A repeat invocation later failed to reach the registry. See DEPENDENCY_AUDIT_REPORT.md.
- No production API, database, or third-party service was contacted.

