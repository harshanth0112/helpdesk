# Dependency audit report

**Audit date:** 2026-12-01  
**Status:** initial frontend advisory scan completed; Firebase and duplicate declarations subsequently removed; backend advisory scan blocked

> **Final remediation update (2026-12-01):** The user confirmed Firebase is not used. The unused Firebase Analytics initializer and `firebase` dependency were removed. `npm.cmd audit --package-lock-only --offline` then reported **0 vulnerabilities** in the updated lockfile. The historical scan below records the pre-remediation dependency tree. Backend Python dependency scanning is still blocked.

## Inventory and findings

| Ecosystem | Manifest / lock | Result |
|---|---|---|
| Frontend npm | frontend/package.json and package-lock.json | npm audit reported four high-severity findings in the transitive @grpc/grpc-js dependency path through @firebase/firestore / Firebase. The lockfile pins @grpc/grpc-js 1.9.16 and Firebase 13.4.0. |
| Backend Python | backend/requirements.txt; no Python lockfile found | Static manifest reviewed. pip-audit could not run because Python is not launchable in the environment. Vulnerability status is unverified, not clean. |

## npm advisory details

The registry scan identified these advisories for locked @grpc/grpc-js 1.9.16:

- GHSA-m9gg-hp2v-232j / CVE-2026-101916: GitHub Advisory Database rates this High and reports affected versions below 1.13.6 (and 1.14.0 through 1.14.4); patched releases include 1.13.6 and 1.14.5. Its impact depends on affected gRPC server certificate authorization behavior being used.
- GHSA-f596-whhp-79r4 / CVE-2026-101915: GitHub Advisory Database rates this Low for sensitive handler errors returned in gRPC status messages; patched releases include 1.13.6 and 1.14.5.

The npm audit text summarized four high-severity findings for this dependency tree. That count is the scanner’s package/path count, not four distinct CVEs. The project imports Firebase Analytics at startup and no Firestore API use was found in frontend source. The vulnerable package is present transitively in the lockfile; static source review did not establish that the vulnerable gRPC server behavior is reachable in this browser app. Treat as a dependency supply-chain remediation item and confirm production bundling/use before assigning application exploitability.

The suggested npm audit fix --force would downgrade Firebase to 9.14.0 and is explicitly breaking. No force fix was run. Remediation should first determine whether Firebase is still needed, then choose a compatible patched transitive dependency or supported Firebase upgrade/removal, followed by build and application checks.

## Tool results and limits

- npm.cmd audit --package-lock-only: completed once after network access approval. A repeat attempt later could not reach the npm registry. No package files were changed by these audit commands.
- Backend dependency audit: not run; Python launcher failed to start its configured interpreter. Requirements use broad version ranges and are not locked, which limits reproducible vulnerability assessment.
- npm outdated, Python package metadata, license checks, and software bill of materials were not generated.
- No new scanning tools or production dependencies were installed.

## Recommended next steps

1. Establish a usable Python environment and run pip-audit against a resolved, isolated environment.
2. Confirm the frontend’s actual Firebase feature requirement; current source initializes Analytics, while no Firestore calls were found.
3. Resolve the gRPC advisory through a compatible dependency update or remove unused Firebase features only after confirming intended product behavior.
4. Add reproducible backend dependency locking or a generated deployment lock as a separate approved change.

