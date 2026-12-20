# Phase 5 completion and qualification

Validated locally on 2026-12-19, on branch `quant-platform`.
Custom distribution: `quant-platform-lab` 0.5.0; upstream LumiBot 4.6.132 and
its recorded SHA remain unchanged. Python 3.12.16, macOS arm64. No additional
runtime library was installed; LumiBot is now an explicit pinned dependency.

## Implementation and files

Provider-neutral history, licensed immutable caching, an as-of chain bridge,
strict next-event portfolio replay using the existing LumiBot atomic package
algorithm, an actual LumiBot strategy lifecycle driver, overlapping regime rules,
component-scored research recommendations, performance analytics, walk-forward
validation, seeded Monte Carlo, DuckDB persistence and JSON/CSV interfaces are
implemented. Full architecture, file inventory, formulas, assumptions, CLI
commands and technical debt are in [PHASE_5.md](PHASE_5.md).

Research supports the 19 static registry definitions plus equity-only long
positions. Dynamic delta hedging remains an extension policy. Calendars/diagonals
require their explicit conservative early-cover exercise policy; they are not
qualified for broker execution. Every registry definition remains draft and
execution-ineligible. Selection calls the existing independent risk engine;
unsupported broker-ready structures remain denied even when research replay works.

## Verification evidence

- **265 custom tests passed**, including all 212 prior tests and 53 Phase 5 cases.
  Network sockets remain blocked by the existing autouse fixture.
- New tests cover normalized data, revision knowledge times, retention expiry,
  point-in-time membership/delisting, all 19 static registry structures, signed
  atomic package cash, missing next-event quotes, transaction fees, shared capital,
  exact repeatability, cash/physical expiry, explicit assignment/cover exercise,
  dividends/splits, halt-and-close behavior, cancellation reservations, undated
  liquidity rejection, historical-chain reuse and model-price fallback prevention.
- Independent arithmetic checks cover metrics, undefined samples/denominators,
  correlations, all initial regime families, optional IV term structure,
  explainable scores, future performance rejection, risk denials, purged labels,
  out-of-sample isolation and seeded block/trade resampling with adverse shocks.
- The actual LumiBot lifecycle integration test passes without mocking the
  framework runner. It matches the direct replay's run ID, equity and trades.
- All CLI commands passed: demo, backtest, portfolio with the LumiBot driver,
  compare, regime, rank, walk-forward, Monte Carlo and report export. Complete
  direct/LumiBot CLI JSON outputs are identical on the fixture.
- Ruff lint and format pass; pip check reports no broken requirements.
- A 0.5.0 wheel built offline, excludes test/build directories, imports from the
  actual wheel under isolated Python, and reproduces the entire synthetic demo
  exactly, including implementation and dataset/run identities.
- Sphinx HTML build exits 0; the existing unrelated orphan-page warning for
  `ibkr_equity_cache_accuracy.rst` remains. Diff whitespace checks pass.
- Local datasets, databases, exports, build products and framework logs were
  verified ignored. A focused source/document scan found no embedded credentials
  or personal filesystem paths. Original LumiBot source, README, upstream release
  metadata and agent prompts/runtime are unchanged.

## Reproducible synthetic example

[PHASE_5_EXAMPLE.json](PHASE_5_EXAMPLE.json) is explicitly synthetic. Two assets,
four research orders and two completed positions use one shared $100,000 account.
The four-minute fixture loses approximately $12.27 after $2.80 of transaction
fees. It produces a sideways classification, one research ranking and three
walk-forward folds. Sharpe, CAGR and other annualized/tail metrics remain null
because the sample fails the explicit minimum requirements. The Monte Carlo
output is conditional resampling of fixture returns, not a calibrated forecast.
No strategy efficacy, realistic execution or historical profitability is claimed.

```sh
PYTHON_DOTENV_DISABLED=1 LUMIBOT_DISABLE_DOTENV=1 LUMIBOT_CACHE_FOLDER=.cache/lumibot .venv/bin/python -m quant_lab.backtests.cli demo --directory .cache/phase5/demo
PYTHON_DOTENV_DISABLED=1 LUMIBOT_DISABLE_DOTENV=1 LUMIBOT_CACHE_FOLDER=.cache/lumibot .venv/bin/python -m pytest -c quant_lab/pyproject.toml quant_lab/tests
.venv/bin/ruff check --config quant_lab/pyproject.toml quant_lab
.venv/bin/ruff format --check --config quant_lab/pyproject.toml quant_lab
.venv/bin/python -m pip check
```

## Limitations, debt and next review

No licensed historical-options download or real-market backtest was run.
A complete point-in-time universe, expired contracts, executable quotes,
availability/correction evidence and retention/derived-export rights must be
provided before empirical research qualification. Synthetic data proves invariant
handling, not return expectations. Calendar cover exercise, cash-equivalent
settlement and disabled/provided-only early assignment are explicit assumptions.
Partial assignment, adjusted/index products, borrow/funding, delayed entitlement
restatement and realistic queue/partial-fill behavior remain unqualified.
Missing marks fail the run rather than inventing values or dropping positions.

The CLI's fitted mean/threshold model demonstrates chronological qualification;
strategy-specific fitting and statistical confidence/multiple-testing controls
remain research work. The framework private package-fill boundary requires
requalification when upstream changes. No API, dashboard or deployment was added.

Recommended next step: review this phase, then qualify a small explicitly licensed
historical sample and broker-replay tolerances. **Phase 6 has not started.**
No real paper/live order, paid data request, remote push, merge or release occurred.
All broker submission paths remain disabled, and the paper endpoint remains
`https://paper-api.alpaca.markets/v2`.
