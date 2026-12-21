# Final release assessment

**Recommendation: NO-GO for Quant Platform v1.0.0 stable.**
**Artifact status: unpublished 1.0.0rc1 review candidate.**

This report preserves the original candidate-preparation assessment. Subsequent
owner-authorized source synchronization and fresh validation are recorded in
[synchronization-review.md](synchronization-review.md). Statements below about
the candidate not yet being pushed describe that earlier checkpoint; stable
publication remains unauthorized and certification remains blocked.

The offline quantitative research/simulation foundation has reproducible evidence.
The requested integrated AI/continuous-forward/authorized-paper product is incomplete,
and security clearance remains blocked. Mandatory acceptance conditions are not
satisfied, so Phase 12 cannot be declared complete or production-certified.
No numerical certification score is invented. No remote change or release was made.

## Audit scope and integration

The [traceability matrix](traceability-matrix.md) maps all twelve phase requirement
families to actual owners, tests, documentation and gaps. It carries forward the
Phase 10 source audit and Phase 11 direct-code independent financial review,
rather than treating previous assignments as completed functionality. The existing
single React/FastAPI application, fixed-task research subprocess, SQLite/DuckDB
owners and distinct simulation/risk/execution boundaries remain intact. No extra
frontend, broker, pricing engine, AI framework or service was added.

The [architecture diagram](../phase-10/architecture.md) describes those actual
components. The custom package/frontend now use RC metadata, and API version
reporting uses installed package metadata. Upstream LumiBot's README, setup.py,
framework and agent runtime/prompts remain unchanged. The final source/image/wheel
identities and test counts are in [qualification-receipt.json](qualification-receipt.json).

## Category assessment

| Category | Status | Supporting evidence / limit |
|---|---|---|
| Explicit configuration/import safety | PASS | test_foundation and operations tests; lazy factories, strict paper modes/origin/secret files |
| European pricing/IV/Greek/payoff contracts | PASS | test_quantitative plus 16 independent payoff quadrature cases, hand metrics, finite differences, multiplier/expiry/invalid bounds |
| Historical/data research integrity | PARTIAL | PIT/revision/correction/retention tests and repaired DST fold leakage; no representative licensed expired-options universe or actual fill parity |
| Financial metrics/statistics | PASS | Hand return/CAGR/Sharpe/Sortino/Calmar/DD/VaR/CVaR/trade/capital examples, QuantStats reference and independent moments/OLS; declared bounded conventions only |
| Portfolio/risk simulation | PASS | Deterministic limits, exact binding, reserves, package cash/fills/fees, kill/unknown/idempotency and UTC risk-deadline regressions; simulation only |
| Strategy qualification | PARTIAL | Draft registry/builders and independent risk-gated scoring exist; no strategy independently approved for continuous paper use |
| Classical models/optimization | PARTIAL | Train-only preprocessing/labels/purging/holdout/JSON/checksum/reproducibility fixtures; nested/market/cross-asset/forward evidence missing |
| Market provider certification | PARTIAL | Mocked normalized IEX/indicative/GET contracts; historical read-only smoke is not current entitlement/account/broker acceptance |
| Genuine shadow/forward evaluation | PENDING | Only controlled retained-event replay exists; no fabricated live observations or completed 7/30/60/90-day program |
| External Alpaca paper acceptance | PENDING | Fixed https://paper-api.alpaca.markets/v2; all submission denied; no actual acceptance order, cancellation or broker fill tested |
| AI authentication/quality | PENDING | Native subscription-only preflight fails login-required; offline evidence/budget tests do not certify agents; no model inference or paid fallback |
| Implemented dashboard workflows | PASS | Existing responsive/theme/navigation/chart/table/loading/empty/accessibility tests and offline browser workflows; no claim that absent paper/order/validation modules exist |
| Migrations/jobs/recovery | PASS | Additive schema 2, competing-owner denial, timeouts/DST schedules, real spawned jobs, isolated encrypted restore/crash/restart fixtures |
| Sustained/private deployment | PARTIAL | Native non-root ARM64 local image, private bindings and short measured soak; hosted CI, other architectures, host-loss/off-host/long soaks pending |
| Security certification | PARTIAL | Auth/CSRF/roles, redaction/HTML isolation/retention, private state and denied execution tested; filelock advisory and incomplete JS/OS clearance block stable release |
| Release publication | PENDING | Local RC wheel/image/notes prepared; no stable tag, push, public release or external deployment |

PASS designations apply only to the behavior and assumptions stated in each row.
They do not confer market accuracy, research approval, strategy profitability,
execution eligibility or legal/data redistribution rights. American pricing,
assignment realism, adjusted products, margin/borrow/financing and full portfolio
attribution are not secretly certified by the European/synthetic fixtures.

## Numerical defects fixed

The independent audit reproduced 47/49 actual-hour tenors computed as 48, repeated-
hour future history/quote/scanner/volatility acceptance or event-key collisions,
CAGR using wall time, and a 30-second risk deadline lasting 3,630 elapsed seconds.
The shared aware-instant helper fixes pricing, metrics, history/freshness,
proposal/scoring and risk-clock boundaries while preserving original stored
event/availability values and local calendars. Four mutation cases ensure the
clock source participates in reproducibility identities. Old artifacts require
source requalification. See [financial audit](../phase-11/financial-calculation-audit.md)
and [defects](../phase-11/defect-register.md) for red/green evidence and assumptions.

## Automated and operational evidence

Candidate-specific results and exact identities are in the qualification receipt.
The mandated custom suite has **372 tests**, including 32 new independent audit/
source cases; local macOS ARM64 run passed in **121.80 s**, with zero failures or
skips and one disclosed existing physical-core discovery warning. This is the
complete custom suite required by AGENTS.md, not every upstream broker/paid
integration test. No upstream unrelated failure is relabeled as a pass. Test
coverage percentage was not measured and no percentage is fabricated.

Frontend component tests, strict TypeScript/build, native container full-suite,
browser acceptance and crash/restore evidence are recorded only after their
candidate runs complete. Public test artifacts contain sanitized summaries;
raw logs, private synthetic state and built binaries remain ignored locally.
The source does not include actual provider/account results or credentials.

The local wheel was built without new dependency installation and checked to
include the shared clock utility while excluding test/build namespaces. Native
ARM64 image construction uses pinned base digests/exact version locks; this is
not a cross-platform/hash-verified wheel qualification. A fresh Linux container
installation and network-disabled test suite provide stronger evidence than
merely importing the host checkout. This release candidate has not been pushed or hosted-qualified; no hosted green
certification is claimed for it. A separate concurrent authorized Phase 11B
synchronization checkpoint records its own hosted run, described below.

Performance is a small-fixture baseline: Phase 10 measured about 9.60 s container
startup, 21.9 ms p95 in-process status latency over a 60-second smoke/soak,
about 255 MiB sampled main RSS, 217.5 MiB small model worker peak and 7.30 s model
spawn/import work. Candidate-specific startup/restore/soak values are in the
receipt. These are not sustained multi-user capacity or independent peak combined
memory measurements. Default image limits remain 2 CPU/2 GiB, one bounded worker
and numerical thread, queue/task/output/time bounds. The chart split remains a
known cost. No speculative financial-algorithm optimization was introduced.

## Security and release blockers

The preceding exact-pin audit reported 40 filelock advisory entries, not 40 proven
reachable exploits. A suggested 4.x update conflicted with pinned LiteLLM's <4
requirement and was reverted. No compatibility metadata was patched and no
advisory hidden. Review source/ranges/exposure or qualify an upstream solution.
The candidate repeats public Python/npm advisory requests; their actual outcomes
are recorded in the receipt. Docker Scout refused before scanning without login,
so OS clearance is absent. A build/pip check is not a vulnerability scan.

Current custom-source hygiene has no findings under the existing metadata rules;
786 historical metadata findings outside the extension remain owner triage.
That scan is not comprehensive secret absence proof or confirmation of 786 leaked
credentials. Values were not printed, Git history was not rewritten and external
credentials were not rotated. No risk/security gate can be bypassed by AI or a
high historical score. No model/agent prompt/runtime change was made without evals.

## End-to-end boundary and required next actions

Offline acceptance covers startup/config, retained synthetic data normalization,
research/proposals, backtesting/statistics, simulated portfolio/risk, persistence,
reporting, dashboard, denied execution, pause and isolated recovery. It does not
cover genuine new market ingestion, independent strategy promotion, authenticated
specialist evaluation, operator-approved broker writes or observed reconciliation.
Retained-event replay/hypothetical fills never become Alpaca paper fills by labeling.

Use the [operator guide](operator-guide.md) for exact installation/startup, required
variables, loopback URL, native login, testing, private access and recovery. Review
[release notes](release-notes.md), [custom changelog](../quant_platform/CHANGELOG.md)
and [maintenance/blocker backlog](backlog.md). These local documents/assets and
source modifications form the reviewable deliverable; wheels/images stay local.
No stable tag exists. Required next actions are advisory clearance, qualified
subscription profile/evals, genuine forward data/eligible strategy evidence and
separately authorized actual paper acceptance after missing lifecycle controls.
Until then the release recommendation remains **NO-GO for stable v1.0.0**.

Final candidate runs completed: **372/372 Linux ARM64 tests in 125.52 s**,
**9 frontend tests**, **10 browser workflows**, TypeScript/build, Ruff/format and
pip check passed. Isolated wheel imports/reference pricing passed with sockets
blocked. The container started in 9.221 s, created a backup in 0.0546 s and
verified isolated restore in 0.0281 s; crash recovery/pause persistence passed.
The refreshed 60.002-second local soak had 59 successful status requests,
22.34 ms p95, about 235.7 MiB sampled peak RSS and zero network attempts.
The repeated advisory scan still reports 40 filelock entries; npm returned an
error response without usable advisory clearance. These findings do not clear
the security or external acceptance gates.

Current candidate captures were opened and inspected:
[desktop](screenshots/operations-desktop.png),
[mobile dark](screenshots/operations-mobile.png),
[mobile light](screenshots/operations-mobile-light.png). Historical Phase 10
captures were preserved separately. The candidate file inventory is
[files-changed.txt](files-changed.txt); built wheels/images are ignored local
artifacts whose exact identities are in the receipt, not published releases.

Final screenshot review found a stale v0.6.0 sidebar label. The label now reads
frontend package metadata, matching the RC build's SemVer. Browser/image evidence
was refreshed after that fix; no theme token or layout was changed.

A concurrent, separately authorized [Phase 11B GitHub checkpoint](../phase-11/github-qualification.md)
was preserved during this work. It reports a push through 98dc765e1, hosted Python
advisory failure, a passing npm audit with zero findings and an offline job still
pending when recorded. That is earlier-source evidence, not an RC hosted pass.
The candidate local npm request failed despite that earlier hosted success.
These facts do not clear filelock/container or external acceptance blockers. No
Phase 12 candidate push/tag/release/deployment was performed by this task.
