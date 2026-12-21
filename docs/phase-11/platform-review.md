# Phase 11 independent platform review

Status: Phase 11A initial source/report review complete; feature freeze applies. Detailed financial, strategy and operational qualification follow in their own milestones. This work was
explicitly requested after Phase 10 infrastructure preparation. Earlier phases
are not assumed complete, and implementation is not approval to execute.

The source audit follows `docs/quant_platform/FOUNDATION.md`, Sprints 2–4,
Phase 5 historical/validation conventions and implementation/limitation reports
for Phases 6–10. The recorded LumiBot base remains 4.6.132 at
`2b85b6a5df062ff3ed220540a1dd16a69562a533`. Custom code stays in `quant_lab`,
the existing React terminal and supporting configuration/docs/scripts. No core
broker/runtime/prompt or upstream release change is authorized by this review.

## Code and operational findings

| Area inspected | Actual owner / behavior | Independent review finding |
|---|---|---|
| Pricing | models/pricing/european.py | Explicit BSM/continuous yield, ACT/365, typed IV failure and local Greek units; no American engine |
| Payoff/builders | strategies/payoff.py, construction.py | Ten draft proposal builders; same-expiry piecewise bounds; no calendar/diagonal shortcut or real fill |
| Market data | data/providers/alpaca.py, processing/history.py | Explicit IEX/indicative, lazy reads and PIT revisions; incomplete qualified broad/expired-option universe |
| Financial metrics | backtests/metrics.py, terminal/reporting.py | Declared sample/annualization conventions; QuantStats daily convention is intentionally separate; independent audit pending |
| Replay | backtests/replay.py, lumibot_adapter.py | Shared capital and explicit costs/delay/settlement; synthetic/framework parity cannot establish broker fill realism |
| ML/statistics | research/ml.py, datasets.py, statistics.py | Chronological split/purging/scaler and JSON artifacts; one-split experiments are not nested/cross-asset certification |
| Risk/lifecycle | risk/engine.py, execution/ledger.py, lifecycle.py | Bound expiring deterministic decisions, durable reserves/kill/unknown handling; simulation/dry-run only |
| External paper | execution/paper.py, readonly.py | Fixed paper endpoint and GET-only facade; submit always rejects; no external order/account acceptance receipt |
| AI research | agents/research_models.py, research_budget.py, research/evidence.py | Inactive specialist contracts and manual evidence/budget foundation; no operational specialist or real-model eval proof |
| Persistence/worker | terminal/storage.py, migrations.py, jobs.py | Schema 2 receipts, one process owner, bounded fixed tasks, heartbeat, priority, no catch-up schedules |
| Operations | operations/monitoring.py, backup.py | Private metrics/alerts, bounded logs, encrypted live-record snapshots and isolated paused restore; no host-loss SLA |
| Dashboard | terminal/src, terminal/api.py | One application; server-enforced auth/CSRF/roles, contained reports; no enterprise multi-user identity |
| CI/security | .github/workflows/quant-platform.yml | Prepared pinned offline lane, not hosted CI proof; open advisory/service/login blockers |

The Phase 10 final review reproduced an HTML-report retention defect: expired
jobs did not necessarily delete their stored HTML. Reads now enforce the report's
expiry and cleanup deletes it before backup. Legacy raw job records without
retention authority now block backups, and DuckDB snapshots logically clone live
records rather than copying deleted pages. These fixes have dedicated regressions;
Phase 11 carries them forward rather than treating an earlier green run as proof.

## Feature freeze and scope

Permitted changes are reproduced defects, financial/data correctness, security,
recovery, regression evidence and the minimum validation workspace/qualification
prerequisites required by this request. Do not add brokers, a second research or
pricing engine, AI frameworks, major UI frameworks, speculative services or
unrelated model families. Deferred work is recorded separately. No remote push,
public release, external deployment or Phase 12 start is implicit.

The canonical branch is `quant-platform`. Preserve other changes and account/
experiment ownership. All failure injections use disposable synthetic state;
actual market/account/model evidence must be labeled separately and never
fabricated. Source identity, configuration, data ID, seed, assumptions and dependency
versions are required when promoting a test claim into the matrix.

The fixed paper root remains `https://paper-api.alpaca.markets/v2`. No model score,
AI answer, qualifying test or release gate can enable live or paper submission.
