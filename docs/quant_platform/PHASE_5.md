# Historical replay, regimes and deterministic strategy research

Phase 5 extends the paper-only platform on `quant-platform`. All 20 registry
entries remain draft/research and execution-ineligible. No automatic submission,
live trading, new broker integration, paid data download, dashboard or AI agent
is introduced. Phase 6 requires review of this phase first.

## Architecture and ownership

The existing normalized models, scanner, registry, BSM/Greek engine, risk engine,
DuckDB storage owner and immutable configuration are retained. LumiBot core,
README, upstream version and agent runtime are unchanged.

The pinned framework's `BacktestingBroker._fill_package_at_net_limit` supplies
its atomic all-leg fill algorithm through a small cash-unit adapter. The adapter
collects fills before updating the research account. It does not call framework
order submission, theoretical pricing, OHLC fallback or broker transports.
This private method is a pinned compatibility boundary, covered by actual-code
tests; requalify before updating the upstream SHA.

`run_with_lumibot` runs a real LumiBot `Strategy.run_backtest` with an explicitly
provided Pandas clock source. `on_trading_iteration` drives the same strict
research replay policies as the direct event driver. Framework scheduling is
reused; research balances/results are deliberately kept separate from the
framework's otherwise empty broker account and performance outputs. Tests require
identical cash, equity, trades and run identity across both drivers. The bridge
uses minute-aligned timestamps and processes all configured events or fails.
See the [LumiBot Pandas interface](https://lumibot.lumiwealth.com/backtesting.pandas.html).

Both dotenv-disabling flags are required before importing framework fill code
or running its lifecycle. They prevent upstream credential discovery; the custom
package itself never searches for a dotenv file. No flag changes execution defaults.

## Historical data contract

`data/processing/history.py` defines provider-independent `HistoricalProvider`,
`LocalHistoricalProvider`, `HistoricalDataset`, instruments, events and views.
A dataset can hold raw equity/ETF OHLCV, historical option quotes/definitions,
observed IV and normalized Greeks, annual decimal rates, dated volume/OI,
point-in-time membership, dividends, splits, exact settlement spots and explicit
exercise/assignment events. Option history is supplied only when available.
No provider history, IV, rate, liquidity or expired-chain gaps are fabricated.

Each record has source, observed/synthetic/model nature, aware event time and
availability time. Completed bars require an explicit interval in seconds and
are timestamped at their **end**. Providers must convert interval-start timestamps
before ingestion and must not mark an unfinished daily bar as completed. Regime
rules select one interval (default daily); they never mix daily and minute bars.
IV is fractional; theta/day, vega and rho per percentage point. Option definitions
reuse the existing standard-deliverable model and explicit expiry instant.

A view at time T excludes future events, future metadata and unavailable
corrections. It resolves revisions by latest availability at T. Current receipt
of downloaded historical data is not proof those values were available in the
past. Preserve the vendor's true publication/availability evidence; absent that,
retrospective data cannot establish a point-in-time backtest. `option_chain()`
converts an as-of view to existing scanner/builder records without filling missing
analytics. Undated OI/volume cannot pass a required liquidity check.

NYSE sessions/holidays/early closes reuse Sprint 4's calendar. Point-in-time
membership preserves delisted names rather than screening against today's
survivors. A fixed research universe remains explicitly labeled as potentially
survivorship-biased. Missing delisted prices cause a failed replay, not removal
of the loss. Full historical universe coverage still depends on supplied data.

`HistoricalCache` uses the existing `MarketStore` DuckDB connection, immutable
content IDs and explicit positive retention. Duplicate writes do not extend TTL;
expired snapshots cannot be read and `purge_expired` removes them. Retention is
permission under a data license, not an inferred entitlement. The cache performs
no downloads. `local_only` is the default export policy; synthetic fixtures and
explicitly licensed derived reports have separate permissions. Raw provider
history is not exported through research reports. JSON datasets are local inputs,
not a permission to redistribute provider data.

## Orders, fills, sizing and shared risk

`ReplayPolicy` requires financial limits, starting capital, costs, quote age,
liquidity/spread limits, concentration, cash, settlement/exercise choices and seed.
No policy means deny. Research orders are separate typed objects with explicit
contracts, signed ratios, package quantity, cash limit, rationale and timestamp.
Callbacks receive only the as-of view and current immutable lots; scheduled CLI
orders are a deterministic alternative for reproducing a saved experiment.
Signal callbacks are trusted code, not an adversarial sandbox against closures.

An order generated at T can fill only at a later event using every leg's quote
with an event time after T. Buys pay ask plus explicit slippage; sells receive bid
minus slippage. Displayed depth must cover every whole package. Net cash must
satisfy the signed limit. All legs fill together or none fill; there is no queue,
hidden liquidity, latency or stochastic partial-fill claim. Marks use conservative
liquidation bid/ask. Missing/stale marks fail the run, preventing a deceptively
complete result. Failed replays cannot emit a completed report or resume silently.

Package maximum loss is computed from strike knots plus tail slope for same-expiry
packages, including configured entry/exit fees. Short equity and uncovered unlimited
risk are rejected. A single shared account reserves pending and held capital
before another strategy can allocate it. Limits cover per-trade/portfolio risk,
position count, risk-capital concentration by underlying/sector, minimum cash and
drawdown. Unknown sector identity denies entry. No diversification offsets are
assumed. Current marks/drawdown are checked before further fills. A halt prevents
new exposure while permitting exact identified closes. Cancelling a pending
research order releases its reserve with an audit reason. Duplicate IDs and
identical package exposures cannot allocate twice.

Optional stop-loss/profit-take thresholds compare current liquidation P&L against
reserved risk. They generate a closing order for the next available quote event;
they do not guarantee an exit at the trigger level. Position sizing is explicit
package/share quantity; there is no implicit optimizer or independent per-strategy
cash balance. Open positions and pending orders remain in reports at an unfinished
window instead of receiving invented terminal fills.

## Registry strategy coverage and expiration

All 19 static definitions are structurally validated against the authoritative
registry: long calls/puts, four verticals, condor/iron butterfly, long/short call
butterflies, straddle/strangle, covered call, cash-secured put, protective put,
collar, calendar/diagonal and LEAPS. Equity-only long positions also work.
Dynamic delta hedging remains a policy extension, not a static package entry.
All short option positions require bounded same-expiry protection, cash-secured
put collateral or the separately stated cross-expiry policy. LEAPS requires at
least 365 calendar days of remaining tenor. Standard American equity contracts,
exact ratios/rights, valid strike ordering and active/tradable metadata are
required. Adjusted/index/nonstandard deliverables remain unsupported.

Calendars and diagonals default to deny. Opt-in
`exercise_cover_at_short_expiry` requires a later-expiring long call and assumes
mandatory exercise of that protective long when the short expires or receives
an explicit assignment. The long is consumed and its remaining time value is
forgone. A separate path bound reserves debit plus adverse strike difference
and costs. This is an intentionally conservative research policy, **not** a
same-expiry payoff applied to a cross-expiry package, an American valuation or a
broker buying-power guarantee. Realistic calendar liquidation needs actual
contemporaneous quotes and a separately qualified assignment policy.

Expiry requires an explicitly supplied underlying settlement observation at the
exact expiry instant, available by the replay clock. `cash_equivalent_research`
settles intrinsic as a labeled assumption. `physical` delivers signed stock and
strike cash flows, merges offsetting shares and retains residual positions.
Cash/delivery breaches halt new entries; there is no hidden broker financing.
Early assignment is either explicitly disabled as an assumption or driven by
provided, full-held-leg exercise/assignment events. Partial allocation, pin risk,
borrow, stochastic early assignment, automatic liquidation, stock loan fees,
interest accrual, cash-in-lieu and exercise cutoffs are not inferred.

Raw stock splits update share quantities; dividends credit held shares. Option
corporate actions fail pending qualification of adjusted deliverables. Later
corrections require explicit restatement. Supply timely effective events; delayed
entitlement reconstruction after a position has closed is not implemented.

## Regime rules

`models/regime_detection/rules.py` returns overlapping bullish/bearish/sideways,
high/low volatility, expansion/contraction, liquidity stress or unknown states.
It records timestamp, source dataset, input availability, ruleset version,
indicators, quality, deterministic strengths and explanations. Strength is not
a calibrated forecast probability.

Inputs: fast/slow SMA relative spread; sample log-return volatility; trailing
volatility midrank percentile; simple 14-period ATR and RSI; momentum; drawdown;
current volume divided by prior average; IV rank/percentile; optional fixed-strike,
fixed-right near/far IV difference when both observations are fresh and known.
Thresholds, windows, annualization and staleness are configurable. Insufficient
or stale bars produce unknown. Missing IV does not become a guessed estimate.
Apply a documented point-in-time adjustment before classifying series with
corporate-action discontinuities. No fitted machine-learning or profitability
claim is made by these transparent initial rules.

## Scoring and recommendation

`strategies/selection.py` accepts prepared proposals and timestamped historical
performance evidence. `evidence_from_backtest` converts completed prior replay
results without allowing a future window. Current market liquidity, capital,
DTE, fees, quality, reward/risk and IV conditions are derived from the candidate
and risk context; historical Sharpe/drawdown/EV/win-rate are explicit evidence.
The registry supplies directional/volatility compatibility.

Each configured component clips `(x-low)/(high-low)` to [0,1], reverses it for a
lower-is-better rule, and contributes `100 * normalized * weight/sum(weights)`.
The output includes raw values, normalized values, weights and contributions.
Missing required components, too few historical trades, stale/future evidence,
unknown regime or failed independent `RiskEngine.assess` reject the candidate.
High scores never override risk. No surviving candidate returns `no_trade`.
Weights/bounds/thresholds are explicit; no tuned profitable defaults are claimed.

Ranked results contain underlying, registry name, exact proposed contracts,
research entry/invalidation conditions, estimated profit/loss/breakevens, scaled
Greeks, capital, historical evidence, component scores, fresh risk assessment and
explanation. All remain research-only, execution-ineligible. Broker readiness
stays limited to Sprint 4's eight qualified package structures even though the
research replay supports more. Estimated probabilities and historical win rates
are not guaranteed future outcomes.

## Metrics

Let r be simple equity returns, P the supplied periods/year, e the period excess
return over `(1+annual_rf)^(1/P)-1`, and D peak-to-trough fractional drawdown.

| Metric | Convention |
| --- | --- |
| Total return | final equity / initial equity - 1 |
| Annualized return | mean(r) * P, arithmetic |
| CAGR | (final / initial)^(365.25 / elapsed calendar days) - 1 |
| Sharpe | mean(e) / sample std(r) * sqrt(P) |
| Sortino | mean(e) / sqrt(mean(min(e,0)^2)) * sqrt(P) |
| Calmar | CAGR / maximum drawdown |
| Portfolio volatility | sample std(r), ddof=1, times sqrt(P) |
| VaR | linear empirical (1-alpha) quantile of loss = -r |
| CVaR | average empirical losses at or above VaR |
| Profit factor | sum positive closed-trade P&L / abs(sum negative P&L) |
| Win rate | positive-P&L closed trades / all closed trades, including flat |
| Average win/loss; EV | arithmetic means of winning/losing/all closed-trade P&L |
| Exposure-adjusted return | total return / average prior-period gross mark / equity |
| Capital utilization | average prior-period reserved capital / equity |
| Trade frequency | closed trades / elapsed ACT/365.25 years |
| Win/loss streaks | longest strictly positive/negative closed-trade sequence |

At least two strictly ordered positive equity observations are required.
Annualized metrics and empirical tails default to at least 30 returns and 30
calendar days; both controls are explicit. Undefined denominators, missing
wins/losses, insufficient samples or numeric overflow produce null plus a reason.
The tiny fixture therefore does not report a meaningful Sharpe or CAGR. These
sample guards do not establish statistical significance. Use regular observation
clocks consistent with P. Correlations require common-timestamp aligned return
series and at least three varying observations; constant/insufficient series
produce null. Raw Greeks are grouped by underlying, not unsafely added across
assets; sector/notional/capital/drawdown exposure history is also retained.

## Walk-forward and Monte Carlo

`validation.py` builds rolling/expanding chronological train/validation/test folds
and explicit parameter grids. Purging excludes feature/label intervals or label
availability crossing a split cutoff; embargo creates a configurable gap. Fit
receives only training samples; parameter selection uses validation, then evaluates
the frozen selected model once on a disjoint test window. In-sample trials and
out-of-sample outcomes are stored separately. Parameter changes, degradation and
large trial counts are diagnostic flags, not a proof against overfitting. The CLI
includes an explicitly illustrative fitted mean/threshold model; real strategy
fit/evaluate callbacks use the same service and must not capture future data.

Seeded resampling supports trade-P&L sequences and noncircular contiguous block
bootstrap portfolio returns. It reports P5/P25/P50/P75/P95 terminal capital and
maximum drawdown, capital-floor breach frequency and an explicit adverse initial
return shock. Insolvency is absorbing for P&L paths. Configuration and input IDs
are retained. Historical resampling cannot generate unseen tail events, regime
changes, correlations or assignment paths; breach frequencies are conditional
simulation outputs, not calibrated future probabilities.

## Persistence and provenance

`ResearchStore` adds immutable results to the existing DuckDB owner. Configs,
dataset IDs, orders, simulated trades, metrics, exposures, regime/ranking outputs,
walk-forward splits, Monte Carlo outputs and rejection reasons are retained.
Results include installed Python/dependency versions and a content identity of
research modules plus the actual pinned framework broker source. Run IDs bind
that identity, dataset, policy, order inputs and replay clock. No secrets or
absolute machine paths are recorded. Canonical hashes identify content; they
are not signatures or a security approval system.

Exports are JSON or CSV leaf-path/value rows, preserving nulls. Credential-like
fields and raw dataset payloads are rejected. `local_only` results cannot export;
synthetic or explicitly licensed derived export permission must be supplied.
No permission grants redistribution of restricted raw provider data. Keep all
actual datasets/databases/exports in ignored local directories. No database
server or background service is necessary.

## CLI

All commands are offline and use explicit local files. Generate synthetic inputs:

```sh
PYTHON_DOTENV_DISABLED=1 LUMIBOT_DISABLE_DOTENV=1 LUMIBOT_CACHE_FOLDER=.cache/lumibot .venv/bin/python -m quant_lab.backtests.cli demo --directory .cache/phase5/demo
```

Use the same environment prefix for subsequent framework/replay commands:

```sh
export PYTHON_DOTENV_DISABLED=1 LUMIBOT_DISABLE_DOTENV=1 LUMIBOT_CACHE_FOLDER=.cache/lumibot
.venv/bin/python -m quant_lab.backtests.cli backtest --dataset .cache/phase5/demo/dataset.json --spec .cache/phase5/demo/experiment.json --output .cache/phase5/run.json
.venv/bin/python -m quant_lab.backtests.cli portfolio --dataset .cache/phase5/demo/dataset.json --spec .cache/phase5/demo/experiment.json --driver lumibot --output .cache/phase5/framework.json
.venv/bin/python -m quant_lab.backtests.cli compare --dataset .cache/phase5/demo/dataset.json --spec .cache/phase5/demo/experiment.json .cache/phase5/demo/experiment.json --output .cache/phase5/comparison.json
.venv/bin/python -m quant_lab.backtests.cli regime --dataset .cache/phase5/demo/dataset.json --symbol DEMO --as-of 2026-12-18T15:04:00+00:00 --output .cache/phase5/regime.json
.venv/bin/python -m quant_lab.backtests.cli rank --request .cache/phase5/demo/ranking-request.json --output .cache/phase5/ranking.json
.venv/bin/python -m quant_lab.backtests.cli walk-forward --request .cache/phase5/demo/walk-forward-request.json --output .cache/phase5/walk.json
.venv/bin/python -m quant_lab.backtests.cli monte-carlo --request .cache/phase5/demo/monte-carlo-request.json --output .cache/phase5/monte.json
.venv/bin/python -m quant_lab.backtests.cli export --db .cache/phase5/demo/research.duckdb --report-id <report-id> --output .cache/phase5/report.csv
```

Python service entry points: `run_backtest`, `run_with_lumibot`, `classify`,
`recommend`, `performance`, `walk_forward`, `monte_carlo`, `HistoricalCache` and
`ResearchStore`. The JSON models exported by these modules define request shapes.
The demo persists/exports all research categories and writes runnable request
files. Individual experiments can supply one strategy; portfolio experiments
schedule multiple strategies against the same cash/reservation owner.

## Inventory, technical debt and review gate

Created: `data/processing/history.py`; `models/regime_detection/rules.py`;
`strategies/selection.py`; `backtests/replay.py`, `lumibot_adapter.py`, `metrics.py`,
`validation.py`, `storage.py`, `provenance.py`, `examples.py`, `cli.py`;
`tests/test_backtests.py`; this runbook, validation report and synthetic example.
Modified: custom package version/dependency metadata, custom conventions and
foundation/Sphinx links. No additional numerical library is required.

Remaining qualification: a licensed point-in-time expired-options dataset and
universe, empirical fill comparisons, partial assignment allocation and timely
corporate-action entitlement restatement, adjusted/index products, stock borrow
and financing, realistic calendar management, confidence intervals/multiple-testing
controls and more strategy-specific fit/evaluate models. Synthetic checks prove
plumbing and invariants, not profitability or broker realism. No American pricing
engine was added and no paid entitlement was exercised.

Recommended next work is human review followed by qualification against a small,
explicitly licensed historical sample and documented broker replay tolerances.
Do not start Phase 6 until Phase 5 has been reviewed. Execution remains disabled.
