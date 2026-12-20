# Portfolio, deterministic risk and local simulation

Sprint 4 adds immutable account/portfolio/market snapshots, grouped exposures,
independent default-deny risk, a SQLite order journal and a synthetic simulator.
LumiBot core, releases, README and agent runtime remain unchanged.

## Boundaries and configuration

The trading endpoint is fixed to `https://paper-api.alpaca.markets/v2`.
Narrow account/data facades expose reads; their SDK transport rejects non-GET.
`OPERATING_MODE` accepts `offline_simulation`, `paper_dry_run` (default), and
`paper_execution`. Defaults are `ENABLE_PAPER_ORDER_SUBMISSION=false` and
`DRY_RUN=true`. Offline mode blocks provider clients. Execution mode requires
explicit opposite switches, but **submission still always raises** in this
release: no POST-capable execution transport or operator authorization ships.
Readiness approvals authorize only offline simulation/dry-run analysis.
No real paper or live order has been submitted during development.

## Portfolio and risk

Broker balances/positions/open orders are read-only source-of-truth inputs.
Unattributed positions/orders, truncation or mismatches block readiness. Strategy
attribution requires verified local intent plus consistent parent/leg fills.
Unknown broker fees, strategy realized P&L and normalized Greeks remain null.
External cash flows are required for daily-loss calculations; high-water equity
must come from an explicit trusted baseline, never a manufactured estimate.

Every financial risk limit is explicit in `RiskLimits`; absent policy denies.
Checks cover loss per trade, strategy/portfolio capital, buying power, notional,
expiry concentration, position/contract limits, daily loss, drawdown, grouped
Greeks, liquidity, freshness, sessions and reconciliation. Approvals bind exact
intent, account, portfolio, market, policy and timestamps, expire within 60s,
and are rechecked immediately before local fills. Invalid input raises validation
errors; it cannot produce approval. AI and hedges have no exception.

Raw delta/gamma are grouped by underlying. Dollar delta is delta times spot;
dollar gamma is 0.5 times gamma times (1% of spot)^2. Theta is dollars/day;
vega/rho dollars per percentage point. Signed ratios, packages and actual
multipliers scale all exposures. Pending orders reserve full risk/capital.

## Qualification and lifecycle

Eight same-expiry defined-risk option package structures have native Alpaca
`mleg` DAY limit payloads. Whole package quantities, signed debit/credit prices,
leg ratios and open/close intents are SDK-validated. No individual-leg fallback.
This is payload qualification, not evidence of broker acceptance.

Order-data checks require active/tradable standard American equity deliverables,
verified OCC identity, multiplier 100, explicit fresh Greek/IV provenance,
dated volume/OI, two-sided quotes/depth, session clock and expiry cutoff.
Missing metadata denies. Indicative data requires explicit plumbing opt-in;
it never becomes exchange NBBO or realistic fills. NYSE calendars include
holidays/early closes, conservatively use the equity close, and exclude index
options and product-specific late closes.

SQLite binds a file to one environment and opaque account identity. Immediate
transactions serialize preparation and reserve capital before subsequent orders.
Deterministic IDs, economic duplicate checks, explicit lot targets, immutable
intent hashes and cumulative package fills prevent blind replays. A new ledger
starts killed. Submitted/working/partial/cancel-pending orders recover as unknown;
unknown reservations remain until read-only reconciliation, with no resend.
Parent and all legs must agree in IDs, quantity, ratio, side, intent and price.
Broker cancellation/rejection/expiry observations release only unfilled reserves.
Broker submit/cancel/replace writes are deliberately not implemented.

## Synthetic simulation and hedging

Only `synthetic_offline` permits local cash/fills. Explicit slippage and fees,
ask buys/bid sells, depth and signed limits govern atomic whole packages;
partial fills remain ratio-balanced. Open/add/reduce/close update cash, basis,
realized/unrealized P&L, fees, reserved capital and equity in one transaction.
Marks require fresh liquidation quotes. A day roll requires a verified previous
session closing mark and resolved pending/expired instruments. Assignment,
exercise, automatic settlement, financing and corporate actions remain outside
this simulator; Phase 5 research must state its own assumptions.

Hedge interfaces cover protective puts, collars, delta, offsets and volatility;
a concrete identified-lot reduction plus before/after Greek scenarios is provided.
Scenarios use local approximations and costs, never imply exact American prices.

## Commands

```sh
.venv/bin/python -m quant_lab.execution.demo --db .cache/sprint4/demo.sqlite3 --output .cache/sprint4/demo.json
PYTHON_DOTENV_DISABLED=1 LUMIBOT_DISABLE_DOTENV=1 LUMIBOT_CACHE_FOLDER=.cache/lumibot .venv/bin/python -m pytest -c quant_lab/pyproject.toml quant_lab/tests
.venv/bin/ruff check --config quant_lab/pyproject.toml quant_lab
.venv/bin/python -m pip check
```

The demo initializes only a new file, explicitly clears the synthetic kill
switch, prepares/fills one package locally and rejects an excessive addition.
Re-running preserves state. Optional `--alpaca-dry-run --env-file .env` uses
free IEX/indicative reads and a separate ledger; missing baselines/analytics deny
readiness. It does not transmit orders. Market databases and exports stay ignored
and require retention rights under the Sprint 2 runbook.

## Code inventory and next phase

New modules: `execution/domain.py`, `readonly.py`, `native.py`, `ledger.py`,
`lifecycle.py`, `simulation.py`, `demo.py`; `risk/engine.py`, `market.py`;
`portfolio/management.py`, `broker.py`, `hedging.py`; `tests/test_risk_execution.py`.
Existing settings, client factories, scanner and proposal aggregation were
extended. `pandas-market-calendars` is now an explicit existing dependency.

Phase 5 adds point-in-time historical research and reproducible backtesting,
regimes, rankings and validation without enabling broker execution.
