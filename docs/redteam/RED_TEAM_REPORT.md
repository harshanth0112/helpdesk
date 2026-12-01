# Red Team Review

**Review date:** 2026-12-01  
**Baseline:** `main` at `cd6d214f58eb6863f5f1e6f2fc66966d0b9078e1`  
**Review type:** source review and focused regression-test additions; not a penetration test

## Scope

Reviewed backend configuration, authentication, authorization, upload/download paths, health endpoints, middleware, frontend token refresh, dependency metadata, and code references. Existing user edits in chatbot provider files, `ChatMessage.jsx`, and root `computer.gif` were preserved. No environment files or production credentials were inspected. Per the user's confirmation that Firebase is not used, the startup initializer and package were removed after source search found no Firebase API consumers.

## Findings and disposition

| Finding | Severity | Disposition |
|---|---|---|
| Production can accept the known development JWT secret and default database password | High | Startup validation added for production; backend test added, not executed. |
| Ticket comments lacked requester/assignee authorization | Medium | Ownership and assignment checks added; regression cases added, not executed. |
| Database health endpoint disclosed exception text and returned success status | Medium | Generic HTTP 503 and sanitized exception-class logging added; tests added, not executed. |
| Upload MIME metadata was trusted and several allowed formats lacked content checks | Medium | MIME now derives from extension; basic signature/structure checks added; tests added, not executed. |
| Full uploads were copied into application memory before size rejection | Medium | Reads now stop above 10 MiB in bounded chunks. No request ingress/proxy body cap was configured or verified. |
| Forgot-password route lacked an abuse limit | Medium | Added 3 requests per minute per client IP; generic response is retained. Multi-instance behavior remains deployment-dependent. |
| Middleware documentation claimed headers it did not send | Low | Corrected the docstring. CSP remains unconfigured and should be evaluated against deployed integrations. |
| Concurrent 401s could race token rotation | Low | Browser requests in a single page context now share one refresh promise. Server-side atomic token consumption and cross-tab coordination remain open. |

## Additional review notes

- Global ticket visibility for reading remains unchanged; comment mutation authorization is checked separately.
- Attachment download path containment now uses `Path.is_relative_to` after resolution.
- The upload checks are basic type identification, not full document parsing or malware scanning. The ASGI multipart parser or reverse proxy may accept/spool a large request before the handler rejects it; deployment limits need separate verification.
- After removing unused Firebase, `npm audit --package-lock-only --offline` reported zero vulnerabilities in the resulting lockfile. Backend dependency scanning remains unavailable without Python.
- Static review cannot establish production configuration, proxy limits, multi-instance limiter storage, Firebase project restrictions, or live exploitability. No production services were contacted.

## Overall assessment

The confirmed application-code findings above have been addressed or explicitly marked partial in the current working tree. Backend behavior still needs execution in a working Python environment. The package advisory, CSP decision, request ingress cap, backend refresh-token atomicity, and deployment-specific rate-limit behavior remain follow-up items.
