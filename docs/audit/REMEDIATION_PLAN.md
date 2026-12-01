# Remediation plan

> **Execution update (2026-12-01):** The user subsequently authorized implementation. Security fixes, confirmed frontend cleanup, and the Firebase removal requested by the user's confirmation are now reflected in the working tree. See `docs/redteam/REMEDIATION_REPORT.md` and `docs/redteam/TEST_RESULTS.md` for current disposition. Backend tests remain unexecuted because Python is unavailable.

**Audit baseline:** main at cd6d214f58eb6863f5f1e6f2fc66966d0b9078e1; working tree includes user changes in three chatbot provider files and ChatMessage.jsx plus untracked computer.gif. Preserve all of them.

## Approval boundary

This is the proposed plan from the initial source audit. No application source, manifests, migrations, or dependency versions have been changed. The audit prompt requires presenting these reports and waiting for approval before code remediation or dead-code removal. Treat approval as required for each application-code/dependency/dead-code remediation batch.

## Proposed batches

### Batch 1 — Authorization and production secret safety

- Add explicit role/ownership/assignment checks for ticket comments matching the documented behavior; preserve admin access and the intended internal-note policy.
- Make production startup reject missing or development-default JWT/database secrets; keep local development configuration working.
- Add focused tests for cross-user comments, assigned/unassigned technician comments, admin comments, and production configuration validation.

### Batch 2 — Upload controls and public error handling

- Validate actual uploaded file format rather than trusting client MIME metadata; retain supported file types and authorization behavior.
- Enforce upload size during streaming and apply a request-body limit at the appropriate server/proxy layer where configuration is owned.
- Replace public raw database errors with a generic non-success health response and sanitized server logging.
- Add regression tests for spoofed MIME/content, oversized files, valid formats, and health behavior on DB failure.

### Batch 3 — Abuse limits and browser refresh reliability

- Add a password-reset abuse limit/cooldown that preserves generic anti-enumeration responses and works with the deployment’s instance topology.
- Serialize concurrent frontend refresh attempts and make refresh-token consumption atomic so normal concurrent requests do not trigger replay revocation.
- Add tests for repeated reset requests, concurrent 401s, and genuine token replay.

### Batch 4 — Security headers, dependency update, and confirmed lint cleanup

- Decide and verify a CSP compatible with the deployed frontend/integrations, then align middleware and documentation.
- Resolve the locked @grpc/grpc-js advisory through a compatible dependency path. Do not use npm audit fix --force or downgrade Firebase blindly; verify whether Firebase Analytics is still needed first.
- Remove only the confirmed unused frontend imports/catch bindings in DEAD_CODE_REPORT.md. Do not remove public assets, endpoints, scripts, migrations, or Firebase initialization based solely on static search.

## Verification and acceptance

- Preserve the existing uncommitted worktree and review each focused diff before proceeding to the next batch.
- Run the relevant backend tests and full pytest suite in a functioning isolated development environment; currently Python is unavailable, so setup is a prerequisite to claiming backend verification.
- Run frontend lint and production build after each relevant batch. Existing baseline: lint exits 0 with warnings; build exits 0 with a large-chunk warning.
- Re-run npm audit after an approved compatible update and pip-audit after Python environment setup. Record exact tool versions and results.
- Exercise authorization, reset throttling, uploads, health errors, refresh concurrency, chatbot flows, email mock behavior, migrations, and frontend routing. Do not use production services or data.
- Do not commit, push, merge, deploy, alter database records, or rewrite historical migrations.

## Rollback

Keep each remediation batch isolated and inspect the diff. If a regression appears, revert only the responsible batch while preserving all pre-existing user changes. Document any accepted risk or blocked verification in the final audit summary.

