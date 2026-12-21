# Infrastructure decisions

Retain the existing modular Python/FastAPI + React terminal and single-host
SQLite/DuckDB/Parquet owners. Add operational features at those owners rather
than splitting financial modules into network services. Keep one bounded CPU
research worker; the Phase 9 small fixture does not justify high concurrency.

| Component | Decision | Compatibility, cost and recovery |
|---|---|---|
| Docker/Compose | Reuse installed tooling; qualify ARM64 image and profile configuration | No paid provisioning; non-root, private bindings/networks, explicit state volumes and rollback |
| SQLite | Retain transactional metadata/evidence/job owner | Python standard library; tested additive migrations and consistent backups needed |
| DuckDB/Parquet | Retain existing analytical owner | Existing installed dependencies; preserve PIT snapshots, licenses, expiry and immutable identities |
| PostgreSQL | Deferred | No demonstrated multi-host writer need; migration would add service and recovery complexity |
| Redis/Valkey | Deferred | Durable SQLite queue already exists; no measured distributed coordination/cache requirement |
| Prometheus/Grafana/OTel | Deferred as services | First expose bounded authenticated operational snapshots/metrics in existing app; do not add another financial dashboard |
| Reverse proxy | Private access configuration only, using existing operator proxy where possible | HTTPS/Secure cookies for nonlocal origin; no public publishing, certificate bypass or automatic server provisioning |
| Scheduling | Extend local durable job owner for fixed research/maintenance tasks | No arbitrary shell/URL/model calls or paper catch-up execution |
| Backups | Consistent private/encrypted snapshots using established libraries | Restore into a new isolated directory; invalidate sessions, interrupt jobs and pause execution |
| Security scanning | Reuse public-hygiene gate; qualify focused dependency/container scans | Report findings/status separately from pip consistency; no blind major upgrades |

Current dependency/platform versions remain recorded in the existing lock and
UPSTREAM.json. A macOS freeze is not a Linux artifact lock; qualify container
resolution before claiming reproducibility. Python/JS/container advisories and
licenses must be reviewed against actual installed/image artifacts. No scanner
success is inferred from installation, popularity or a clean dependency resolver.

Primary behavior references reviewed: [Compose secrets](https://docs.docker.com/compose/how-tos/use-secrets/),
[Compose profiles](https://docs.docker.com/compose/how-tos/profiles/),
[SQLite backup API](https://docs.python.org/3.12/library/sqlite3.html#sqlite3.Connection.backup),
and [pip-audit](https://pypi.org/project/pip-audit/). Profiles select actual
implemented roles; unavailable AI/paper capabilities must not be simulated by
starting empty workers. Operational diagrams must match the implemented services.
