# Phase 10 platform audit

Baseline: Phase 9G checkpoint on `quant-platform`; LumiBot 4.6.132 at the pinned
upstream SHA. The new Phase 10 request authorizes infrastructure work while
earlier qualification gaps remain open. Source and reports from foundation,
Sprints 2–4 and Phases 5–9 were reviewed; assigned phases are not treated as
completed features. No upstream core/README/setup divergence was found.

| Owner | Operational functionality | Gap / action |
|---|---|---|
| Python extension | Pure typed financial/data/risk services in quant_lab | Preserve upstream boundaries and source identity |
| React terminal/FastAPI | Existing responsive app, auth/roles/CSRF/ownership, typed bounded APIs | Add operational workspace to this app; no second frontend |
| SQLite/DuckDB/Parquet | Private metadata/jobs/evidence, retained historical snapshots, analytical exports | Versioned migrations, indexes, integrity/retention metrics and tested restore missing |
| Research jobs | Durable queue, one spawned CPU-bounded network-denied worker, cancellation/idempotency | No process ownership lease, heartbeat, schedule owner or verified backup pause |
| Quantitative research | Pricing/proposals, replay, MC/WF, statistical/ML/allocation foundation | Phase 9 full data/robustness/forward qualification incomplete |
| Paper execution | Fixed Alpaca paper GET facade, deterministic simulation risk and ledger | External order transport/approval/equity lifecycle/account acceptance absent; submission stays disabled |
| AI | Offline evidence/hypothesis/usage-ledger contracts | Operational specialist prompts/supervision and subscription evals not qualified |
| Containers | Non-root pinned base images, loopback port, bounded resources, state volume | Application dependencies are not yet container-locked; image/runtime not qualified |
| Security/operations | Safe errors, private sessions, ownership, isolated report rendering | Complete advisory/secret scans, secret-file loading, operational logging/alerts/readiness missing |
| Automation | Upstream release/docs/agent CI workflows | No dedicated credential-free custom-platform CI/recovery lane |

## Reproduced startup defects and stabilization

The origin validator accepted userinfo/query/fragment URLs and trailing-origin
forms that do not match browser Origin headers. CLI boolean parsing silently
treated typos as false, and most resource controls were not loadable from the
environment. The terminal startup also executed schema initialization before
rejecting unsupported schema versions, potentially modifying an incompatible
database. Existing directory permissions were not tightened and symbolic state
files were not rejected.

Initial fixes canonicalize/restrict origins, hide configuration input in errors,
validate typed environment controls and reject external-submission switches,
check schema compatibility before DDL, and restrict state directory/database
permissions. Focused regressions cover these cases. Further migration/backup and
worker ownership changes follow only after this stabilization checkpoint passes.

## Priorities and evidence limits

Keep the current single-host architecture: one API/UI application, one bounded
research process, SQLite for application metadata and DuckDB for history. The
execution ledger is a separate account/environment-bound financial owner, not
a duplicate research database. No critical execution or reconciliation service
is currently running; do not claim research isolation proves paper readiness.

No PostgreSQL/Redis/Kubernetes/GPU requirement is justified by the small measured
workloads. Phase 9 measured a small spawned model job near 6.6 seconds/~228 MB;
this is not a capacity SLA. PIT view hashing/copying remains a known cost; avoid
changing financial algorithms as infrastructure optimization.

Local Docker was initially stopped; starting the installed daemon and testing
an isolated candidate are authorized local validation, not remote deployment.
Do not disturb unrelated containers or operator data. All failure/recovery
exercises must use disposable synthetic state. Public/external deployment,
paid services, real order acceptance, long soak qualification and agent evals
remain separate evidence requirements.
