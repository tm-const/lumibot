# Phase 9 research foundation implementation report

## Outcome and completion status

Phase 9 now has a tested offline quantitative research foundation in the existing
platform and dashboard. **Full Phase 9 is not complete.** Genuine forward model
testing, independent strategy/risk qualification and operational AI specialists
are absent; advanced data/method/product gaps are listed explicitly below.
No live or paper orders were submitted or enabled, no Interactive Brokers work
was added, no paid model/data fallback was used, and Phase 10 was not started.
All changes/checkpoints remain local to `quant-platform`.

## Audit, reuse and libraries

The audit read earlier phase reports, Phase 7's validation matrix and Phase 8's
offline readiness/eval status. It found substantial existing pricing, indicators,
history/revision views, replay, purged walk-forward, Monte Carlo, risk, scanner,
reporting and terminal ownership, but no fitted ML or allocation solver.
[Audit](architecture-audit.md) and [library evaluation](quantitative-library-evaluation.md)
record the evidence and gaps. Existing NumPy/pandas/SciPy/QuantStats Lumi are
retained; sklearn 1.10.0 and statsmodels 0.15.0 were added and version-recorded.
Boosting/deep learning, arch, Optuna, CVXPY/PyPortfolioOpt and MLflow were deferred.
No additional backtester, queue, database service or arbitrary model loader exists.

## Implemented foundation

| Area | Current implementation | Qualification limit |
|---|---|---|
| Data/features/labels | Immutable dataset IDs, per-decision PIT views, versioned feature registry, separate delayed/costed labels, calendar/corporate-action/missing checks | Initial USD XNYS equity/ETF/option inputs; no fabricated broader data |
| Statistics/factors | HAC/robust regression, ADF/cointegration/Ljung–Box, block intervals, Holm adjustment, ranks/IC | Assumptions and missing outcomes explicit; no profit/causal claim |
| Temporal/regimes | AR/mean/last/zero benchmarks, EWMA, train-only clustering/volatility states | Training-fit versus filtered historical evaluation labeled; no future smoothing |
| Models | Mean/prior, linear, ridge, lasso, elastic-net and logistic; saved scaling/calibration/coefficients | Small safe JSON format; no automatic approval |
| Validation | Four chronological periods, availability/horizon purge, embargo, dedicated calibration, optional final test | New ML plan is a single split; existing Phase 5 folds remain separate |
| Optimization | Bounded grid/random model trials, typed registry rule candidates on native replay, return/drawdown/fee Pareto comparison | Independent robustness remains false; no risk-policy search |
| Portfolio/options | Constrained long-only allocation/CVaR, existing scanner/builder/payoff comparison, full European scenario repricing and block Monte Carlo reuse | Estimates/proposals only; account/exercise/distribution limits remain |
| Registry/monitoring | Owned job artifacts, checksum/contract checks, append-only review events, expiry, overlap ledger, historical shift/missing/age diagnostics | No approved deployment or genuine forward evidence |
| API/UI | Existing auth/CSRF/roles/audit/jobs, seven laboratory tabs, model/feature results and comparisons | Advanced typed JSON forms and backend-only studies remain in parts |
| AI | Existing evidence/hypothesis foundation unchanged; controlled quantitative request schemas ready | Operational specialist integration and required real-model evals still pending |

See [data](dataset-management.md), [features](feature-engineering.md),
[labels](datasets-features-labels.md), [statistics](statistical-research.md),
[models](machine-learning.md), [validation](model-validation.md),
[discovery/anti-overfitting](strategy-optimization.md),
[allocation/options](portfolio-optimization.md), [registry](model-registry.md),
and [monitoring](model-monitoring.md).

## API inventory and research budgets

The existing `/api/v1/jobs` accepts fixed typed research operations. Added groups:
GET/POST `/features`, GET `/features/templates/{dataset_id}`, GET/POST `/models`,
GET `/models/{id}`, POST `/models/{id}/review`, POST `/models/temporal`,
GET `/experiments`, POST `/statistics`, `/factors`, `/optimization`,
`/portfolio-optimization`, `/options/research`, `/stress-tests` and
`/model-monitoring`. Existing risk, scenario, Monte Carlo and validation groups
remain authoritative. All use the same private session/origin/CSRF/role boundary.

Feature clocks are bounded to 500 decisions/20 selected columns and 30,000 source
events. Candidate searches are capped at 20; allocation at 20 assets/500 vectors.
The existing queue has one isolated process, bounded backlog, cancellation,
wall/CPU limits and network denial. Input/output size limits and source expiry
apply. New quantitative results record actual worker CPU and resident peaks.
Portable per-worker memory enforcement/priorities and sustained mixed-load
qualification remain outstanding; no broker reconciliation isolation claim is made.

## Validation, benchmarks and research findings

[Testing](testing.md): 308 Python tests, nine frontend tests, eight browser
workflows, build/Ruff/format/pip checks passed. Added contaminated datasets verify
that future revisions/holdouts cannot affect earlier fits. The analytical
minimum-variance case returns approximately 80%/20%; impossible constraints and
risk ceilings reject candidates rather than relax policy.

[Measured performance](performance.md): a 155-event synthetic case used 74 × 3
feature rows. The spawned model job took 6.625 s, worker peak memory about 228 MB,
and safe artifact 485 bytes. This is not large-universe or live capacity evidence.

Synthetic benchmark MAE comparison (simple-return units; not P&L):

| Model | Selection-period MAE | Final-test MAE |
|---|---:|---:|
| Training mean baseline | 0.00541027 | 0.00511835 |
| Ridge | 0.00070277 | Not selected |
| Linear | 0.00015513 | 0.00034250 |

The final test had only 12 synthetic observations; nominal 90% residual-interval
coverage was 83.33%. The fixture is intentionally structured and these values
establish functional correctness only. No market alpha is claimed. No model or
strategy was approved: mandatory independent strategy replay/risk evidence is
absent. Rejected trial, missing-data, tamper, future-input and infeasible-policy
cases are preserved/tested rather than hidden by selection.

## Dashboard captures

Actual synthetic browser captures, opened and visually inspected:

- [Feature explorer](screenshots/features-dark.png)
- [Model results, dark](screenshots/models-dark.png)
- [Model results, light](screenshots/models-light.png)
- [Model results, mobile](screenshots/models-mobile.png)

![Synthetic feature explorer](screenshots/features-dark.png)

## Files and checkpoints

New quantitative owners: `research/{datasets,statistics,factors,regimes,ml,
discovery,allocation,monitoring,provenance}.py` and
`models/forecasting/classical.py`. Terminal integration changes are confined to
`terminal/{api,jobs,schemas,storage,quantitative}.py`, the existing React terminal,
its browser tests and Docker research extra. New regression files are
`test_research_quantitative.py`, `test_research_discovery.py` and
`test_quantitative_terminal.py`. Dependency intent/lock and scoped pyproject were
updated; `scripts/benchmark_quant_research.py` and this documentation preserve
reproduction/evidence. LumiBot core, README and agent prompts/runtime are unchanged.

Local checkpoints: 9A `2a4f4b11e`, 9B `70c167cfc`, 9C `e88b17f2d`,
9D `bb49f8471`, 9E `e32c745ed`, 9F `e83371bb9`; this dashboard/validation
checkpoint follows them. They record incremental foundation work, not certification
that every requirement of those milestones has been fulfilled.

## Outstanding qualification

[Known limitations](known-limitations.md) is the remaining-work inventory.
Priority is qualified PIT inputs, independent replay/risk and stronger temporal/
cross-asset/cost validation, followed by real forward evidence and qualified
Login with ChatGPT specialist integration. More complex models need measured
benefit first. Paper execution remains blocked by Phase 7; AI cannot authorize
execution or bypass limits. Phase 9 remains incomplete. The user subsequently authorized Phase 10 infrastructure work while preserving these blockers; Phase 10 does not retroactively qualify Phase 9.
