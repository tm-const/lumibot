# Quantitative analytics and multi-leg proposal engine
European research valuations, terminal payoff analysis and unapproved position proposals.

Last Updated: 2026-12-19
Status: Implemented prototypes; execution disabled
Audience: Quantitative developers and future risk-engine implementers

## Overview

Sprint 3 adds pure calculations under `models/`, `strategies/` and `portfolio/`.
It does not run a LumiBot strategy, call broker order APIs or approve exposure.
The original framework, README, agent runtime and upstream release are unchanged.
The North Star remains reproducible validation with zero unintended orders.
Model and proposal tests complement the existing data and paper-safety tests.

Existing LumiBot `tools/black_scholes.py`, `tools/option_price_estimate.py` and
`components/options_helper.py` were reviewed. They already provide framework
pricing/Greeks and portfolio helpers. The former uses percentage inputs and
legacy bounded-solver conventions, while the price estimator includes synthetic
fallback behavior. The custom research boundary needs continuous-dividend
inputs, typed failure states, explicit observation times and no missing-data
substitutions. These small independent pure calculations preserve those
invariants without changing existing framework behavior. The Sprint 2 scanner,
normalized chain models, registry, SDK adapter and paper factory are reused.

## European pricing and implied volatility

`models/pricing/european.py` implements Black-Scholes-Merton calls and puts,
immediate intrinsic value, signed theoretical extrinsic value, and bounded
SciPy Brent IV inversion. Prices are per underlying unit; cash exposure is
scaled separately by actual multiplier and signed contract quantities.

Required inputs: positive finite spot/strike; call/put; timezone-aware observation
and expiry instants; explicit volatility, continuously compounded annual rate
and continuous dividend yield. Time is actual elapsed seconds divided by
365 calendar days. Volatility is an annual fraction (0.20 means 20%); rates and
yield are decimal fractions. The supported numeric domain caps volatility at
10, annual rate/yield to [-1, 1] and tenor at 100 ACT/365 years. Extreme floating
point inputs can fail finite-result validation rather than produce a usable value.

Expired contracts, missing volatility, NaN, infinity and invalid controls fail
explicitly. At expiry the result is intrinsic; at zero volatility it is the
discounted deterministic payoff. Greeks are omitted for those boundaries;
they are not silently assigned zeros. For European options, value can be below
immediate-exercise intrinsic under dividends/rates: signed extrinsic is retained
with a warning, not clamped to an American intrinsic bound.

IV inversion assumes the target price is co-observed with the supplied inputs.
It enforces discounted European price bounds and a configurable positive
volatility bracket (default 1e-8 to 5). Results distinguish convergence, a
zero-volatility price boundary, impossible price, insufficient bracket and
nonconvergence. The default tolerance is 1e-8 and iteration limit 100; no-root
results have null volatility. No guessed volatility is substituted.

BSM assumes lognormal diffusion, constant volatility/rate/yield, European
exercise and frictionless pricing. It excludes discrete dividends, early
exercise, borrow constraints and assignment. Theory is never labeled a fill.
References: [OIC BSM overview](https://www.optionseducation.org/advancedconcepts/black-scholes-formula),
[SciPy Brent solver](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.brentq.html).

## Greeks and units

Local model results are tagged `local_model`; original snapshot Greeks and
their provider/synthetic source and analytics timestamps are retained separately.
Unknown provider units are not combined with local exposures.

| Greek | Unscaled local unit |
| --- | --- |
| Delta | price change per $1 spot change |
| Gamma | delta change per $1 spot change |
| Theta | price change per calendar day elapsed, 365-day basis |
| Vega | price change per +1 volatility percentage point |
| Rho | price change per +1 annual-rate percentage point |

For a leg, multiply by direction (+1 long, -1 short), ratio, package quantity
and explicit contract multiplier. Aggregate deltas may exceed [-1, 1], so the
exposure type is separate from normalized provider contract Greeks. Strategy
and position aggregation require every constituent exposure; unavailable/stale
Greeks propagate as null instead of a partial sum presented as complete.
Cross-underlying totals describe simultaneous unit shocks; use per-underlying
groups for hedge interpretation. These are first-order diagnostics, not complete
nonlinear risk, margin or stress limits.

## Volatility diagnostics and time integrity

`models/volatility/analytics.py` computes sample standard deviation of log returns
(ddof=1) and annualizes using an explicitly supplied periods-per-year value.
It requires at least three prices from one ordered instrument/feed/timeframe/
adjustment series. Event and receipt times must be available by as-of. Caller
must choose completed, equally spaced trading observations and appropriate
split/dividend adjustment; the function does not infer sessions, repair gaps,
annualize irregular sampling automatically or clean raw corporate-action jumps.

Timestamped volatility points support IV-minus-realized comparisons, ordered
term structures at fixed underlying/strike/right/source and skew points at fixed
underlying/expiry/right/source. These are descriptive observations, not fitted
arbitrage-free surfaces or forecasts. Compare observation ages and horizons
explicitly; unlike a quote scanner these diagnostics do not infer a market-age
threshold. The volatility-model protocol reserves ARCH/GARCH, SVI, SABR,
stochastic volatility and regime families without implementing them.

Realized results retain instrument/feed, sampling convention, window timestamps
and latest input availability; IV/RV comparisons reject mismatched underlyings.
`skew_summary` reports the high-minus-low-strike IV difference and adjacent
IV slopes per strike unit, preserving the original timestamped curve points.

The analysis service preserves underlying event/receipt times, timestamped
volatility inputs and rate/dividend assumptions. Missing, stale or future model
inputs leave model valuations/combined Greeks unavailable while an otherwise
valid terminal payoff can still be reported. Provider IV is not adopted unless
the caller explicitly supplies a timestamped volatility assumption.

## Builders, selection and registry

Implemented proposal builders: bull call, bear put, bull put credit, bear call
credit, long straddle, long strangle, long call butterfly, short call butterfly,
short-premium iron condor and short-premium iron butterfly. Butterfly ratios are
1:2:1 over three distinct contracts; condors/butterflies do not assume equal wing
widths unless the named call-butterfly construction requires them.

Each builder consumes a normalized chain and `ConstructionParameters`. One
`LegTarget` with validated `ScanFilters` is required per leg; targets optionally
specify signed delta or strike. The builder imposes its leg right, expiry, buy/
sell directions and opening intent; caller filter conflicts raise an error.
Strikes must satisfy the named structure, all legs share underlying/expiry,
known positive matching multipliers and matching known exercise styles, and
displayed two-sided sizes must cover requested ratios and package quantity.
Non-equity-option asset classes and same-day expiries are rejected here pending
intraday-expiry modeling. These checks are construction constraints, not broker
approval or a guarantee of standard deliverables or assignment safety.

Selection reuses the Sprint 2 scanner without weakening its quote filters.
Target delta and delta/IV filters additionally require independently timestamped
analytics within the configured age. Alpaca snapshot analytics currently lack
that timestamp, so such filters can legitimately produce no candidates.
Missing volume/OI/Greeks never becomes a guessed value. Ranking is deterministic:
delta distance, strike distance, strike and symbol. At most eight candidates
per leg are searched by default, configurable up to twelve. This is a bounded
search, not a proof that no valid package exists outside the retained candidates.
Rejection map keys are leg-scoped (`leg_1:<symbol>`) because one contract can
qualify for one role while failing another. No-candidate and unsupported results
are structured and do not relax filters to create a package.

The original 20 strategy definitions remain draft and execution-ineligible.
`StrategyRegistry.implementations()` separately exposes implementation version,
parameter schema, construction rules, required data, pricing method, validation
requirements, limitations and test-status references. Ten entries are proposal
prototypes; the others are deferred. Tests and implementation do not confer
research approval, broker qualification or risk approval. Calendar/diagonal,
collar and LEAPS extension protocols are reserved, not executable builders.

## Terminal payoff and estimated costs

`strategies/payoff.py` evaluates same-expiry terminal intrinsic cash equivalents
for S >= 0. Purchased legs use ask and sold legs use bid. A positive signed entry
amount is a debit, negative is a credit. Per-contract entry/terminal fees and
per-package fees are configurable and scale with quantities. Net cash outlay
includes costs. Quote midpoint is a separate estimate; actual fill is always null.

The piecewise-linear calculator checks zero, all strike knots and the right-tail
slope. It derives bounded maximum loss/profit, finite break-even prices and
zero-P&L intervals. Unbounded sides have null maxima with explicit flags, rather
than JSON Infinity. Reward/risk is null if unbounded or bounded loss is zero.
All-negative outcomes have zero positive-profit potential; supplied scenario
P&L values retain their signs. Cross-expiration packages return unsupported,
not a misleading same-expiry risk bound. Scenario points are terminal estimates,
not a pre-expiry liquidation or volatility-shock simulation.

American exercise, assignment, pin/dividend risk, discrete deliverables, interim
hedging, funding, taxes and additional execution slippage are excluded. Terminal
loss is therefore not authorization to allocate buying power. Native combined
`mleg` capability is recorded as a future requirement; no separate-leg fallback
or broker order payload is generated.

## Position proposals and analysis API

`analyze_strategy` accepts underlying identity, chain, registry definition,
construction parameters including quantity, timestamped assumptions, as-of,
scenario prices and costs. It returns selected proposal legs, entry estimates,
bounds/break-evens, scenarios, local model prices/Greeks, original snapshot
Greeks, model assumptions, market quality, leg rejection reasons and warnings.
The Pydantic result serializes to JSON for future API/dashboard/optimizer use.
Both risk approval and execution eligibility are fixed false.

`PositionLot.from_analysis` converts quantity-scaled analysis Greeks to per-package
exposure. `propose_change` generates additions/reductions, prohibits excess
reductions and represents a fully closed lot as null. `project_portfolio` supports
multiple strategies and expirations as separate lots, group exposure and potential
hedges. It recomputes a sum of standalone terminal losses, propagating unknown/
unbounded values; it does not claim cross-expiry net risk or diversification
offsets. Simulated changes reuse original entry estimates, not new quotes or
actual realized P&L. Refresh analysis and independent risk checks before any
future exposure decision. Closing proposals are not broker closing orders.

## QuantLib investigation

PyPI publishes `quantlib-1.44.1-cp39-abi3-macosx_11_0_arm64.whl`; its tag was
matched against this Python 3.12.16 interpreter's supported wheel tags. This
establishes binary-tag compatibility, not numerical qualification. QuantLib is
not installed and is not required by the current European engine. The
`AmericanPricer` protocol reserves explicit exercise windows and timestamped
cash-dividend schedules. A future isolated QuantLib adapter must restore its
evaluation-date state, verify discrete dividends, test mesh/time-step convergence
and known early-exercise cases, and compare European limits before use.

Candidate engine: `FdBlackScholesVanillaEngine`; the Python reference documents
European and American payoff support. See [PyPI files](https://pypi.org/project/QuantLib/#files)
and [QuantLib-Python engine reference](https://quantlib-python-docs.readthedocs.io/en/latest/pricing_engines/options.html).
No American valuation or performance claim is made in this sprint.

## Commands and examples

Offline synthetic demo (no credentials, network or orders):

```sh
.venv/bin/python -m quant_lab.strategies.demo --output .cache/sprint3/demo.json
.venv/bin/python -m quant_lab.strategies.registry --implementations > .cache/sprint3/implementations.json
```

The demo prices a synthetic chain, constructs a 100/105 bull call spread and
90/95/105/110 iron condor, calculates bid/ask entry, fees, exact terminal scenarios
and local model Greeks, and exports complete JSON. Inputs are illustrative:
spot 100, volatility 25%, rate 4%, yield 0, ACT/365 expiry 2027-01-15 21:00 UTC,
observation 2026-12-19 15:00 UTC, multiplier 100 and entry fee $0.65/contract.
No synthetic values are presented as market observations or backtest results.

Optional read-only Alpaca demo (choose your own contract strikes/assumptions):

```sh
.venv/bin/python -m quant_lab.strategies.demo --alpaca --env-file .env --symbol SPY --expiration 2027-01-15 --vertical-strikes 600 605 --condor-strikes 580 585 615 620 --risk-free-rate 0.04 --dividend-yield 0.01 --volatility 0.20 --output .cache/sprint3/alpaca.json
```

These values are CLI syntax examples, not recommendations or verified present
contracts. Rates/yield/volatility must be supplied deliberately in Alpaca mode;
omit volatility to leave local model prices/Greeks unknown. The CLI chooses a
16:00 New York expiry instant for this demonstration only; holidays, early closes,
product settlement and AM expiry require explicit product calendars in production.
Stocks use IEX and options use the indicative feed; the trading client remains
`https://paper-api.alpaca.markets/v2`. Closed/stale markets return no-candidate
diagnostics without increasing quote-age limits. Real data exports belong in
ignored cache/data directories, not tracked documentation.

```sh
PYTHON_DOTENV_DISABLED=1 LUMIBOT_DISABLE_DOTENV=1 LUMIBOT_CACHE_FOLDER=.cache/lumibot .venv/bin/python -m pytest -c quant_lab/pyproject.toml quant_lab/tests
.venv/bin/ruff check --config quant_lab/pyproject.toml quant_lab
.venv/bin/ruff format --check --config quant_lab/pyproject.toml quant_lab
.venv/bin/python -m pip check
```

## Updated structure and Sprint 4

```text
quant_lab/
  models/pricing/european.py       BSM, IV and local Greek exposure
  models/pricing/american.py       optional future engine protocol
  models/volatility/analytics.py   realized vol, term/skew and extension protocol
  strategies/construction.py      selection and ten proposal builders
  strategies/payoff.py            estimated entry and terminal payoff bounds
  strategies/analysis.py          structured analysis and implementation metadata
  strategies/demo.py              synthetic/read-only demonstration
  portfolio/proposals.py          simulated quantity changes and exposure projection
  tests/test_quantitative.py      numerical, temporal, construction and safety checks
```

Sprint 4 should implement immutable portfolio/account snapshots, per-trade and
portfolio exposure limits, buying-power checks, daily loss/drawdown limits,
idempotency, reconciliation, stale-data rules, shutdown state and rejection
monitoring. Bind approvals to exact proposal/input snapshots. Then qualify
native Alpaca multi-leg request construction and order lifecycle with mocks.
Only a separate explicit approval may enable narrowly scoped paper execution;
research eligibility and risk approval must remain distinct from unit-test success.
