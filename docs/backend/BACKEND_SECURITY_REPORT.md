# Backend Security Report

Reviewed the application against relevant [OWASP Web](https://owasp.org/projects/top-ten), [API](https://api-security.owasp.org/) and [GenAI](https://genai.owasp.org/llm-top-10/) risks. This was a source and regression review. Live infrastructure and model services were outside the verified environment.

## Changes

- Knowledge initialization now logs the exception class without its message or traceback. Exceptions from database or provider calls can contain sensitive details. The added regression checks both log redaction and the existing degraded state.
- The pytest declaration now requires at least 9.0.3. Version 9.2.0 was installed for verification. This removes both scanner entries for the same UNIX temporary-directory advisory.

## Bandit

| Finding | Assessment |
|---|---|
| B105 database password and JWT secret defaults | Intentional development defaults. Production validation rejects the JWT default and rejects the database password default when using the separate database settings. Verify the deployed environment is explicitly marked production and uses separately managed credentials. |
| B105 bearer token type | False positive. This is the HTTP authentication scheme returned by the API. |
| B608 vector search | False positive for the current query. Only a fixed optional predicate is interpolated. Embedding, hash, threshold and limit values are bound separately. |

## Dependency advisories

| Package | Relationship | Advisory and disposition |
|---|---|---|
| pytest 8.4.2 | Direct, test tooling | PYSEC-2026-1845 appeared twice. Uses local temporary paths during tests. Patched in 9.0.3. Updated the declaration and verified with 9.2.0. |
| ecdsa 0.19.2 | Transitive through python-jose | PYSEC-2026-1325 appears twice. No fixed version listed. Default HS256 does not call EC signing or key generation. Check non-default deployments and avoid EC signing with this dependency. |
| python-jose 3.5.0 | Direct, JWT runtime | PYSEC-2026-4298. No fixed version listed. Verification explicitly pins the configured algorithm and the default is HS256 with a symmetric secret. Keep this pinning and verify deployment key configuration. Evaluate a library replacement separately with existing token compatibility tests. |

## Business logic and limits

- Authentication and authorization coverage includes JWT validation and refresh rotation, password reset, approval, role assignment, resource ownership and soft deletion. The production reset response does not disclose the token.
- Ticket transition rules and timestamps are implemented in ticket_service. Reopening clears the resolution and closure timestamps. Attachment authorization and upload validation remain in place. The database health response sanitizes client-facing errors.
- The chatbot validates model tool names, enforces ticket ownership through its tools and requires explicit confirmation to create a ticket. Existing tests cover provider failover and BM25 fallback. Prompt instructions alone cannot prevent prompt injection. Live provider behavior and pgvector-backed retrieval require a separate environment.
- No exploit reproduction or penetration testing was needed for these source findings. PostgreSQL-specific concurrency and transactional guarantees remain unverified.

## Deep cleanup security remediation

PyJWT 2.15.1 replaces python-jose 3.5.0. The latter was the only installed reverse dependency of ecdsa 0.19.2. OSV lists no fixed release for the installed algorithm-confusion and EC timing advisories. Pip-audit originally returned one python-jose entry and two copies of the ecdsa entry. The repeat scan returned zero known findings after both packages were removed from the venv. [python-jose advisory](https://osv.dev/vulnerability/PYSEC-2026-4298) and [ecdsa advisory](https://osv.dev/vulnerability/PYSEC-2026-1325).

Access-token creation retains the configured algorithm, signing secret, lifetime, and claims. Decoding still verifies signatures and expiration and permits only the configured algorithm. The compatibility fixture verifies an HS256 token issued by python-jose, and a second test verifies that the decoder rejects a token using another configured algorithm. The documented deployment uses HS256. Asymmetric or other custom deployment configurations need their own key and token compatibility check. Refresh and password reset tokens remain opaque random values with hashed storage. The 26-test auth run passed before the old dependencies were removed.

The chatbot message route preserves the conversation-not-found 404 via the existing resource exception. Unexpected processing errors return a generic 500 and log only their exception class. Indexing and vector-query errors also log only their exception class. Provider failover and tool authorization are unchanged. PostgreSQL transaction recovery after a vector query failure still needs an integration check with pgvector.

Bandit continues to report the same three B105 findings and one B608 finding. The existing classifications above still apply. The production default checks and bound SQL values were preserved. The scan result is not a claim that live deployments or LLM behavior are vulnerability-free.
