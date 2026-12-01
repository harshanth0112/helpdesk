# Backend Complexity Report

Radon 6.0.1 identified the largest functions in recycle-bin listing (26), hybrid retrieval (23), Gemini generation (22), chatbot message orchestration (21), and Gemini key failover (21). These scores identify review candidates. The production branches implement distinct database filters, ranking fallbacks, provider response handling, tool dispatch, and retry policy. Splitting these functions solely to lower a score would move the branching elsewhere.

## Implemented simplifications

- Removed KnowledgeService.search_knowledge_base. It duplicated the BM25 result conversion and had no method call sites across source, tests or scripts. The identically named tool still uses the separate active path and is covered by retrieval tests.
- Removed the unused VALID_PRIORITIES constant. The request schemas own the active priority validation.
- Removed 21 unused production imports after checking consumers and retained Alembic model registration. Removed an unused Groq clock read while preserving retry behavior and injection hooks.
- Added type-only imports for SQLAlchemy relationships. The classes remain registered through the model package and the runtime relationship configuration is unchanged.
- Converted an unused attachment response ID assignment to an explicit response assertion.

## Remaining candidates

Ruff still reports modernization, ordering, exception handling and unused-symbol issues. FastAPI dependency calls in defaults and SQLAlchemy relationships need framework context during review. Vulture findings include routes, schema fields, ORM attributes, fixture arguments and operational hooks. Check invocation through registrations and deployment before removing these. The scanner output lives under the ignored backend/.venv.

Keep the existing route, schema, service, persistence, provider, and retrieval layers. Their boundaries support request validation, authorization, data ownership and provider interoperability. Follow-up work should focus on smaller behavior-backed changes in complex functions and isolated database coverage before changing transaction boundaries.

## Deep cleanup measurements

| Scope | Files before → after | Physical lines before → after | Functions and methods before → after | Classes before → after |
|---|---:|---:|---:|---:|
| app | 63 → 63 | 8,849 → 8,807 | 254 → 251 | 90 → 88 |
| tests | 20 → 22 | 5,038 → 5,101 | 290 → 295 | 27 → 28 |

Counts include nested definitions and comments and blank lines in physical line totals. There are 18 direct runtime requirements and one test requirement before and after. Coverage and Radon were installed only as local analysis tools.

Ruff dropped from 848 to 247 and Vulture from 210 to 202. The baseline matrices record each tool finding by path and line. Vulture classifications are triage. Entries marked for review or dynamic reference still need individual call-site verification. The three removed production functions were individually checked against repository references and the active callers.

For the remaining Ruff groups, migrate FastAPI dependency defaults only with OpenAPI and authorization checks. Review caught exception types against provider and database recovery contracts. Rename deliberately unused returned values when the binding has no side effects. Keep the Alembic model registration import. Verify runtime type resolution before changing forward references. Handle the blocking attachment I/O as a separate upload change with lifecycle and size-limit checks. Remaining import and style rules can be addressed in narrower batches.

Radon measured 338 production blocks with average complexity 3.58 after the changes. No comparable baseline average was recorded. The observed ticket status score remained 13 even though two roles now use simpler predicates and reopening is correct. Hybrid retrieval remained 23. Its score reflects two search paths and ranked fusion, which require live pgvector coverage before restructuring.
