# Validation record

The Phase 6D checkpoint passed 279 custom backend tests. The extended workspace
passes 283 including controlled replay and benchmark alignment. These include API
authorization/CSRF/origin, typed inputs, pricing consistency, signed contract
multipliers, independent risk, idempotency, process-isolated backtesting/reporting,
retained ranking snapshots and expiry/export denial, cancellation publication races,
raw-data save guards, and prohibited broker routes. Nine frontend component tests
pass. Production TypeScript/Vite build passes.

The foundation browser suite passed three tests: complete research/save/export,
all routes/themes/responsive screenshots, and axe WCAG checks with server-side
execution denial. New scanner/validation/replay browser coverage must be reported
using its own actual result, not inferred from those foundation tests. The corrected
five-workflow suite passed in 44.5 seconds; saved-preference reload passed
separately in 3.1 seconds including runner startup.

Run commands are in [development](development.md). All default backend tests block
network. Browser tests use isolated synthetic state, ephemeral tokens and a local
server; nonlocal browser requests are aborted. No credentials, broker acceptance
or actual external orders are required. Reports are sandboxed on both HTTP and
iframe boundaries. Artifacts are real browser captures under ignored
`artifacts/phase6/screenshots/`.

`pip check` validates installed dependency consistency, not vulnerabilities. No
completed npm/Python advisory scan or Docker build is claimed. The npm mirror
returned an unsupported-audit error; the official advisory request failed.
pip-audit and Docker qualification are pending. Hosted/public
multi-tenancy and production security acceptance remain outside this local proof.
