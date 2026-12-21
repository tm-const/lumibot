# Phase 10 infrastructure and local qualification report

Phase 10A–F infrastructure is implemented and checkpointed. Phase 10G local
qualification is recorded below, with explicit unresolved deployment gates.
This is a private research/simulation candidate, not a completed external paper
platform or approval to manage real money. The user subsequently requested
Phase 11 validation; earlier phase gaps carry forward unchanged.

## Architecture, inventory and decisions

The [platform audit](platform-audit.md) reviews Phases 1–9 against source and
recorded evidence. One React/FastAPI application, one fixed-task spawned research
worker, SQLite metadata/accounting owners and DuckDB analytical history remain
in place. PostgreSQL, Redis, Kubernetes, GPUs and separate agent/execution services
were not justified. The [architecture figure](architecture.md) shows implemented
components and inactive integrations, with the approved generator prompt recorded.
[Infrastructure decisions](infrastructure-decision.md) preserve modular owners.

| Component / files | Implemented improvement |
|---|---|
| terminal/config.py, __main__.py | Immutable explicit env/file controls, strict origin/modes, no implicit dotenv, bounded HTTP admission/timeouts |
| terminal/api.py, security.py | Correlation, safe errors/validation locations, fail-closed audit loss, existing auth/CSRF/roles |
| terminal/storage.py, migrations.py | Private files, no silent DB replacement, additive transactional schema 2, immutable migration receipt/indexes, retention fixes |
| terminal/jobs.py | Exclusive process ownership, sanitized fixed-task workers, heartbeat, priority, pause, interrupted recovery, inherited source TTL |
| operations/locks.py, scheduling.py | Local POSIX leases, owned timezone/calendar schedules, DST validation, deduplication and no missed-slot catch-up |
| operations/monitoring.py | Private metrics/readiness, bounded structured logs, audit retention and deduplicated local alerts |
| operations/backup.py, __main__.py | Bounded encrypted snapshots, independent keys, live-record analytical clone, isolated paused restore and verification receipts |
| terminal/src/pages/Operations.tsx, Research.tsx | Existing System page extended with administration, metrics, alerts, backups and blocked readiness gates |
| terminal/Dockerfile, compose.yaml, Linux lock | Pinned multi-stage/native ARM64 build, non-root/restricted resource presets, mounted credentials and loopback publication |
| .github/workflows/quant-platform.yml | Prepared pinned offline tests/build/browser/container lane plus blocking advisory job; no deployment or provider secrets |
| scripts/qualify_quant_{container,operations}.py | Disposable crash/restart/restore qualification and bounded offline operational smoke/soak |
| quant_lab/tests/test_operations*.py, browser operations spec | Startup, migrations, ownership, API, scheduling, monitoring, encryption/restore, retention and browser regressions |

Compose keeps the existing `research` core/demo service and an optional
`advanced` observed-research service selected explicitly through research/ml
profiles, with separate volumes/ports. AI/paper services are not fabricated.
Monitoring is built into the existing app. See [local startup](local-development.md),
[configuration](configuration.md), [Apple Silicon](apple-silicon.md) and
[private Linux preparation](server-deployment.md). No external server was created,
no image/source was pushed, and no public release or upstream core change occurred.

## Persistence, jobs and recovery

[Database operations](database.md) document schema 1→2 preservation, startup
compatibility checks and rollback by compatible snapshot rather than downgrade.
Worker contention cannot reset another worker's running state. The persistent
queue is bounded, administrative priorities are controlled, pause survives restart,
interrupted studies require explicit retries, and schedules are daily/weekly
owned research requests with market-calendar/timezone handling. Final holdout
reuse, arbitrary tools/code and execution instructions cannot be scheduled.

[Monitoring](monitoring.md) separates runtime health from qualification. Metrics
are process-local and reset on restart; disabled providers/model/execution do not
get invented usage or healthy connection status. No external alerts are sent.
The app cannot report its own total outage; an operator supervisor is still needed.

[Backup/recovery](backup-recovery.md) uses established Fernet, independent operator
keys, SQLite backup plus vacuumed sanitized snapshots and a logical DuckDB clone.
At most eight archives, explicit TTL/size limits and disk headroom prevent an
unbounded backup API. Snapshot expiry cannot extend retained source rights.
Legacy raw jobs without retention authority block backup rather than acquire a
new assumed license. Sessions are omitted; restored research/schedules/replay
pause, jobs interrupt, and optional ledger unknown reservations/fills persist
with the kill switch engaged. No broker operation occurs during recovery.

Actual local and container exercises verified isolated restore and unchanged
source state. Tests also reject wrong keys, altered ciphertext, path entries,
checksum changes, unsupported schemas, expired archives and existing destinations.
A real snapshot test exposed an open SQLite connection that blocked journal
conversion; explicit close fixed it. Final review also fixed expired HTML report
artifacts remaining accessible/persisted. Host-loss, off-host and actual-paper
recovery are not qualified; RPO depends on successful configured intervals and
TTL, and no RTO SLA is claimed.

## Verification and measured limits

The final application code is at the Phase 10 recovery/F checkpoint. The exact
baseline/source/image and bounded results are preserved in
[qualification-receipt.json](qualification-receipt.json). Ignored local artifacts
hold raw logs; they are not private-state exports or external-account evidence.

| Check | Evidence / result |
|---|---|
| macOS ARM64 Python | 340 passed, 108.29 s; one existing physical-core detection warning, no assertion bypass |
| Linux ARM64 Python | Final network-disabled, non-root, read-only container suite; result recorded in receipt |
| Frontend | Nine component tests; TypeScript/production build passed |
| Browser | Ten offline workflows passed, including empty research setup, persistent pause and encrypted restore verification |
| Ruff / format / dependency consistency | Passed; no incompatible major dependency override |
| Native image | Final build, health, real spawned research, normal persistence, forced KILL recovery, pause persistence, isolated restore and submission denial passed |
| Privacy hygiene | 192 custom/current files considered, zero findings under existing metadata rules; not a comprehensive secret-absence proof |
| Repository compatibility | No diff from pinned base in LumiBot core, root README or setup.py |
| Short operational soak | 60.005 s, 59 successful status requests, zero network attempts; integrity ok |
| Long soaks | One-hour/eight-hour/24-hour not run |
| Hosted CI | Prepared/local checks only; not pushed/dispatched and no hosted green receipt |

[Performance](performance.md) records the small synthetic fixtures and timing
methodology. Final container startup was 9.598 s, encrypted backup 0.0493 s and
isolated restore verification 0.0283 s. Small model work used about 217.5 MiB peak
worker RSS and 7.30 s including imports; a 485-byte JSON artifact is not market
predictive evidence. The default tested container envelope is 2 CPU/2 GiB, one
research worker/numerical thread and bounded queue. A two-core/4 GiB private host
allowance is provisional headroom, not sustained multi-user capacity. Large
licensed data, simultaneous strategy load, GPU/AI and real account workloads were
not benchmarked. Chart bundle size remains a known optimization opportunity.

Actual synthetic browser captures were visually inspected:
[desktop](screenshots/operations-desktop.png),
[mobile dark](screenshots/operations-mobile.png),
[mobile light](screenshots/operations-mobile-light.png).
The diagram and screenshots contain no actual account/credential/model results.

## Security findings and gate decisions

[Security audit](security-audit.md) records startup, validation, audit/database,
worker, retention and secret-file fixes. Review did not target unrelated systems.
The isolated exact-pin pip-audit reported 40 filelock advisory entries. A trial
4.x update conflicted with pinned LiteLLM's `<4` contract and was reverted;
`pip check` passed after restoration. Reachability/range review remains open;
no blanket fixed/false-positive assertion is made. npm audit service failed.
Docker Scout required login before scanning and no container OS clearance exists.
Historical repository metadata findings remain owner triage, without printing
values, rewriting history or rotating external credentials.

| Gate | Status | Required remaining evidence |
|---|---|---|
| 1 Local development | Passed for the documented offline ARM64 scope | Hosted/other-architecture support is separate |
| 2 Quantitative research | Partially verified | Licensed representative data, independent robustness/forward and qualified AI |
| 3 Private deployment | Blocked | Advisory resolution/triage, JS/container scans, hosted CI and sustained host recovery/security qualification |
| 4 Continuous paper testing | Blocked | Actual verified paper account, authorized lifecycle/risk/reconciliation/forward acceptance; submission stays disabled |

## Carry-forward qualification and scope

| Earlier phase | Verification boundary |
|---|---|
| 1–2 | Offline configuration/provider/registry contracts; historical read-only smoke is not current account acceptance |
| 3 | European pricing, proposal/payoff/Greek fixtures; registry remains draft |
| 4 | Deterministic risk, portfolio and synthetic package lifecycle; no broker submit transport |
| 5 | PIT replay/cost/capital/MC/WF fixtures; representative licensed and broker-fill parity remain missing |
| 6 | Functioning single research terminal; public/enterprise production deployment not certified |
| 7 | Controlled retained-event replay; genuine continuous forward and external paper acceptance incomplete |
| 8 | Offline evidence/budget/role contracts; specialist runtime/real-model quality evals blocked |
| 9 | Classical CPU research/models/allocation foundation; nested/market/outcome evidence incomplete |
| 10 | Local infrastructure/recovery qualification with security/hosted/sustained blockers above |

Remaining technical debt includes genuine shadow/forward data programs, independent
financial/model review, real-model specialist evaluation, representative PIT inputs,
legacy retention cleanup, complete supply-chain scans, off-host recovery and long
soaks. Do not replace these with synthetic profitability, invented broker fills
or enabled execution. [Upstream review](upstream-compatibility.md) preserves the
pinned framework, GPL corresponding source/frontend notices and separate data
license obligations. No new service or dependency family was installed in the
application; existing cryptography/psutil requirements were made explicit.

Checkpoint history: A `42c7cf81d`, B `973a42a21`, C `b6dc3ffea`,
D `8bd51dd4f`, E `561583cba`, recovery review `7b80ef6b4`,
F `3d281601d`; the final evidence checkpoint follows these. Phase 11 is now
explicitly requested; no Phase 12 or external release is authorized.
