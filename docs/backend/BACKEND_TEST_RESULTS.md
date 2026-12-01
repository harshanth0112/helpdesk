# Backend Test Results

**Date:** 2026-12-01

## Original Python environment (before recovery)

- `py -0p` found a Python 3.13 launcher registration pointing to a Windows Store `python3.13.exe`.
- `where.exe python` found no executable; `Get-Command python -All` also found no command.
- `where.exe py` and `Get-Command py -All` resolve to `C:\Windows\py.exe`.
- `py --version` failed because Windows could not create a process for the registered Windows Store interpreter path.
- `backend/render.yaml` specifies Python 3.11. No project virtual environment was found. The conventional per-user install directory could not be inspected because access was denied.
- Import checks for FastAPI, SQLAlchemy, and pytest could not run for the same reason.
- No global settings were changed and no software or dependencies were installed. A working Python 3.11 installation or approval to install one is required.

## Verification before recovery

| Check | Result |
|---|---|
| `git diff --check` | Passed; no whitespace errors (Git emitted only line-ending conversion warnings). |
| Python syntax compilation | Blocked: Python executable cannot start. |
| Ruff lint / Vulture scan | Blocked: Python executable cannot start; tools were not installed. |
| Pytest, including new signed-content regression test | Blocked: Python executable cannot start. Test is added but unexecuted. |
| Pip dependency consistency / `pip-audit` | Blocked: Python/pip cannot start. No backend vulnerability-free claim is made. |
| FastAPI startup | Blocked: Python executable cannot start. |
| Database connectivity / migrations | Not run: Python unavailable; no database service was contacted. |
| API, authentication, authorization, upload, and chatbot integration tests | Blocked: Python executable cannot start. Existing regression tests remain unverified. |
| Type checking | No backend type-check configuration was found in the inspected manifests. Not run. |

No backend tests or integrations are reported as passed. The frontend and npm audit results are documented in the repository's existing `docs/redteam/TEST_RESULTS.md` and are outside this backend verification run.

## Continuation after Python recovery

| Check | Observed result |
|---|---|
| Python and pip | Python 3.11.9 from the project venv. Pip and setuptools were updated to 26.3 and 84.2.1. |
| Dependency consistency | pip check passed after installation of Groq 0.37.1 and the tooling updates. |
| Compilation | compileall passed for app, tests, scripts, and Alembic. |
| Provider and auth regression | 35 passed before adapter removal. After removal, 41 passed across the provider and password reset tests. The standalone Gemini key manager suite also passed all 16 tests. |
| FastAPI startup | TestClient started the application and returned HTTP 200 for OpenAPI with a loopback-only database URL. |
| Migrations | Offline PostgreSQL SQL generated through all seven revisions. Live migration remains unverified. The local PostgreSQL 18 extension directory lacked vector.control. |
| Ruff | Ran. Removed 14 unused imports in a focused batch. The final backend scan reported 915 findings. |
| Vulture | Ran at 90 percent confidence. Flagged an unused ticket-service import since removed, fixture callback parameters, and test-only symbols. |
| Bandit | Ran on app. Three low and one medium findings. The medium vector query interpolates a fixed SQL clause selected by a boolean condition. Data values use bound parameters. |
| pip-audit | Initially reported 26 findings across five packages. After pip and setuptools upgrades, reported five findings across ecdsa, pytest, and python-jose. The JSON includes repeated advisory IDs. The pytest fix is outside the current declared major-version range. The scanner listed no fixed release for the other two packages. |

The first complete-suite attempts exposed local configuration dependencies and a database connection during a ticket-draft unit test. The ticket-draft test now stubs knowledge initialization while retaining its no-write assertions. The final full run used a loopback-only database URL and disabled external provider and email credentials. All 168 tests passed in 88.22 seconds, with three deprecation warnings and no failures or skips. This run does not validate live PostgreSQL, pgvector, or provider credentials.

## Final optimization verification

- Python 3.11.9 and pytest 9.2.0. Full suite passed with 169 tests, zero failures or skips, and three deprecation warnings in 48.33 seconds. This includes the new knowledge initialization log regression.
- Compilation, FastAPI startup and OpenAPI response, pip check and Git diff check passed.
- Ruff decreased from 918 to 848 findings. The 24 undefined names and all unused imports under app were resolved. Vulture reported 210 candidates across the full backend. Neither scan is clean.
- Bandit reported three low and one medium finding. Pip-audit reported three entries across two packages. See the security report for classification and residual risks.
- Radon completed. See the complexity report for high-scoring functions and review decisions.
- Alembic generated offline SQL through all seven existing revisions. Local PostgreSQL reports 18.4 and lacks vector.control. Docker was unavailable. Fresh live migration, extension and index creation, live connectivity, and hybrid vector retrieval remain unverified. An isolated pgvector-capable database is required.

## Deep cleanup verification

The full suite ran under Python 3.11.9 and pytest 9.2.0 with external credentials disabled and a loopback-only database URL. Baseline was 169 passed in 50.08 seconds. Final was 173 passed in 58.52 seconds, with zero failures, zero skips, and one Starlette deprecation warning. Production statement coverage rose from 78% (752 of 3,493 statements missed) to 79% (713 of 3,440 missed).

Compilation, pip check, FastAPI startup, chatbot route registration in OpenAPI and Git diff check passed. Pip-audit found zero known vulnerabilities in the resulting venv. Ruff and Vulture produced 247 findings and 202 candidates. Bandit retained its four classified findings. Radon ran on production code.

Alembic generated offline SQL through all seven revisions. Docker was unavailable and the PostgreSQL 18 installation lacked pgvector. No live migration, extension creation, vector insertion, semantic query, or hybrid retrieval against PostgreSQL was executed.
