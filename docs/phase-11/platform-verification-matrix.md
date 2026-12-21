# Master verification matrix

Phase 11A baseline, 2026-12-21. Statuses describe the scoped evidence, not blanket
production qualification. `Verified` will require the listed behavior and a
reproducible test/receipt. Individual cells may pass while overall status remains
partial/blocked. Source paths are relative to `quant_lab` unless stated otherwise.

| ID / feature | Source | Unit / integration evidence | E2E | Financial / security / operations | Overall / remediation |
|---|---|---|---|---|---|
| CORE-01 startup/config | terminal/config.py, api.py, __main__.py | test_foundation, test_operations, test_operations_security | Empty research setup / sign-in | Strict origin/modes/files, safe errors, bounded requests; independent identity is role-scoped | Partially verified; hosted deployment pending |
| DATA-01 provider contracts | data/providers, data/models.py | test_market_data; mocked SDK/transport | Retained market/option views | Explicit IEX/indicative; null analytics; no paid fallback | Partially verified; real entitlement/completeness not established |
| DATA-02 historical/PIT | data/processing/history.py | test_backtests; contaminated revisions/membership | Replay and features | Event/available clocks, corporate-action checks, immutable TTL | Partially verified; licensed broad/expired-options corpus absent |
| OPT-01 BSM/IV/Greeks | models/pricing/european.py | test_quantitative; benchmark/parity/finite difference | Pricing/scenario workbench | European only, theta/day, vega/rho per percentage point | Verified for the European fixture scope; independent quadrature, clock and Greek evidence; American accuracy excluded |
| OPT-02 payoff/proposals | strategies/construction.py, payoff.py | test_quantitative; multiplier/fees/cross-expiry refusal | Builder/scanner workflow | Quotes are estimates; all registry definitions draft | Partially verified; no American assignment/adjusted execution qualification |
| METRIC-01 performance | backtests/metrics.py, terminal/reporting.py | test_backtests, test_terminal | Daily reports / sandbox | Explicit annualization, null guards, aligned benchmark | Verified for declared metric conventions; hand/QuantStats references pass; no profitability inference |
| REPLAY-01 backtesting | backtests/replay.py, lumibot_adapter.py | test_backtests incl lifecycle parity and contaminated inputs | Backtest/replay controls | Cost/delay/capital/settlement assumptions explicit | Partially verified; real broker interval parity absent |
| VALID-01 MC/WF | backtests/validation.py | test_backtests seed/purge/embargo cases | Bounded job forms | Simulation probabilities conditional; final-test reuse caveat | Partially verified; robustness/search-wide qualification absent |
| ML-01 features/models | research/datasets.py, ml.py; models/forecasting/classical.py | test_research_quantitative, test_quantitative_terminal | Feature/model registry workflow | Train-only scaler, safe JSON/checksum, holdout reservations | Partially verified; nested/rolling/cross-asset evidence absent |
| STAT-01 statistics/allocation | research/statistics.py, factors.py, allocation.py | Known slope and analytical weights/constraints | Typed workbenches | Numerical methods/descriptive limits; no allocation orders | Partially verified; independent descriptive/OLS references pass, full portfolio attribution absent |
| RISK-01 risk/simulation | risk/engine.py, execution/{ledger,lifecycle,simulation}.py | test_risk_execution; limits, cash/fill/restart/idempotency | Research risk and replay | Synthetic atomic packages; account/intent/policy bound | Partially verified; external paper semantics not tested |
| STRAT-01 qualification | strategies/registry.py, selection.py | test_registry, scoring gate tests | Proposal/ranking views | Registry draft; aggregate scores never override risk | Blocked for promotion; formal independent evidence/risk stage review needed |
| FORWARD-01 retained replay | terminal/testing.py | test_testing_sessions | Play/pause/step/persist | Retained immutable events, restart pause | Partially verified; genuine newly-arriving shadow/forward evaluation absent |
| PAPER-01 external acceptance | execution/paper.py, readonly.py, native.py | Payload/GET/denial/unknown-order fixtures | Server execution denial | Submission disabled; endpoint fixed | Blocked; identity/approvals/transport/reconciliation acceptance missing |
| AI-01 specialist quality | agents/research_models.py, terminal/research_ai.py | test_research_foundation deterministic contracts | Manual evidence/hypothesis workspace | No model inference or prompt-quality proof | Blocked; connected subscription profile and real evals needed |
| OPS-01 migrations/workers | terminal/migrations.py, jobs.py; operations/locks.py, scheduling.py | test_operations, test_operations_jobs | Job controls | Single owner, heartbeat, timeout, priority, DST/no catch-up | Partially verified; sustained mixed workloads pending |
| OPS-02 monitoring/recovery | operations/monitoring.py, backup.py | test_operations_recovery/security | Pause + encrypted restore receipt | Private metrics, dedup alerts, authenticated restore into new paused state | Partially verified; host-loss/off-host/real-paper drills pending |
| SEC-01 app boundary | terminal/security.py, api.py | Ownership/CSRF/session/origin/body/retention tests | Accessibility/denial and source markup escaping | No arbitrary shell/path/model/code API; logs omit raw data | Partially verified; independent adversarial review/eval scope limited |
| SEC-02 supply chain | requirements locks, terminal/Dockerfile | pip check passes; hosted Python audit reports 40 advisories in one package | Not applicable | filelock/LiteLLM conflict remains; hosted npm audit passes with zero findings; Scout login blocker | Blocked; Python advisory triage/remediation and container scan required |
| BUILD-01 native container | terminal/Dockerfile, compose.yaml | Native ARM64 startup/research/restart/restore receipts | Local browser workflows | UID10001, 2 GiB/2 CPU, private loopback, read-only root | Partially verified; current final rerun/hosted/AMD64 evidence tracked separately |
| RELEASE-01 automation | .github/workflows/quant-platform.yml | First hosted run 50907453973 on 98dc765e1; local equivalent steps pass | Hosted offline qualification in progress at receipt time | Read-only permissions; Python advisory job failed, JavaScript scan passed | Hosted attempted; blocked; see github-qualification.md; no release published |

The inherited baseline has 340 macOS Python tests, nine frontend tests and ten
browser workflows. The final Linux ARM64 network-disabled container also passed 340 tests in 115.80 seconds after the retention fix. See the Phase 10 qualification receipt for the exact baseline; future Phase 11 results must retain their own source/run identity. Detailed Phase 11 audit and release decisions will update this matrix only
when their own supporting evidence exists.

Phase 11B current macOS evidence: **372 passed in 110.16 seconds**, including
32 new independent arithmetic/quadrature/DST/source-identity cases. Existing
Phase 10 Linux/browser receipts remain their own baseline; final Phase 11 native
container/browser qualification follows after remaining stabilization.

The authorized GitHub synchronization and first hosted Phase 11 check are recorded
in [github-qualification.md](github-qualification.md). That receipt separates the
successful push/local checks from the failed hosted Python advisory gate and
unfinished hosted offline qualification.
