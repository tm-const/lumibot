# Sprint 3 completion and validation
Numerical models, multi-leg proposal construction and simulated position analysis.

Last Updated: 2026-12-19
Status: Validated prototypes; all execution disabled
Audience: Developers and reviewers

## Overview

Sprint 3 adds European BSM calls/puts, intrinsic/extrinsic values, bounded IV
inversion, local Greeks, descriptive volatility diagnostics, ten proposal builders,
terminal payoff analysis, and simulated position changes/portfolio exposures.
Full architecture, limitations, updated tree and terminal commands are in
[SPRINT_3.md](SPRINT_3.md). The original twenty strategy definitions remain draft;
implementation status is a separate metadata view, with no research or risk approval.

## Implemented strategies

Bull call spread, bear put spread, bull put credit spread, bear call credit spread,
long straddle, long strangle, long call butterfly, short call butterfly, iron
condor and iron butterfly. The latter two are short-premium structures with
protective wings. Builder leg rights/directions/ratios were compared against
the existing knowledge-base definitions and match all ten entries.
Calendar/diagonal/collar/LEAPS and American-pricer protocols are extension
boundaries only. Cross-expiration payoff calculations remain unsupported.

## Files and directory inventory

New files:

- `quant_lab/models/pricing/european.py`: input validation, BSM, IV and Greek units.
- `quant_lab/models/pricing/american.py`: optional future American-engine protocol.
- `quant_lab/models/volatility/analytics.py`: realized/annualized volatility,
  timestamped IV/RV comparison, term/skew diagnostics and advanced-model protocol.
- `quant_lab/strategies/construction.py`: scanner-backed selection and ten builders.
- `quant_lab/strategies/payoff.py`: terminal payoff extrema, roots, costs and scenarios.
- `quant_lab/strategies/analysis.py`: standardized analysis and implementation metadata.
- `quant_lab/strategies/demo.py`: synthetic and optional read-only Alpaca commands.
- `quant_lab/portfolio/proposals.py`: lots, quantity changes and projected exposures.
- `quant_lab/tests/test_quantitative.py`: numerical, construction, temporal and safety tests.
- `docs/quant_platform/SPRINT_3.md`, `SPRINT_3_EXAMPLE.json` and this report.

Modified files: root/scoped `AGENTS.md`, `FOUNDATION.md`, the Sprint 2 handoff
reference, custom Sphinx page, custom package metadata, registry metadata/CLI
and initial requirement intent. Existing dependency versions and upstream
provenance remain pinned. No LumiBot framework, original README, upstream setup,
agent prompt/runtime, provider adapter or risk/execution behavior was changed.

## Installed environment

| Component | Version |
| --- | --- |
| Python | 3.12.16, macOS arm64 |
| quant-platform-lab, editable | 0.3.0 |
| LumiBot, editable | 4.6.132 |
| NumPy | 2.4.6 |
| SciPy | 1.18.1 |
| Pydantic | 2.14.4 |
| alpaca-py | 0.45.0 |
| DuckDB / PyArrow | 2.0.1 / 26.0.1 |
| pytest / Ruff | 9.2.0 / 0.17.8 |
| QuantLib | Not installed; optional interface/investigation only |

NumPy/SciPy were already present. The custom package was rebuilt/reinstalled
offline with explicit numerical dependency declarations; no additional runtime
library or system software was installed. The frozen distribution-version
record was regenerated and existing dependency versions did not change.
QuantLib 1.44.1 publishes a cp39-abi3/macOS 11 arm64 wheel; its tag matched
`packaging.tags.sys_tags()` locally. That compatibility check does not establish
American-pricing correctness. QuantLib installation and engine qualification
are deferred to avoid an unused dependency; see the runbook's investigation.

## Automated verification

- **133 custom tests passed**, including the previously passing 81; no warnings.
  Network connections remain blocked throughout automated tests.
- Tests cover European call/put benchmarks, dividend put-call parity, IV inversion
  and bounds/bracket/convergence failures, zero/missing volatility, invalid/expired
  inputs and finite-difference checks for all five Greeks.
- All ten builders have direction/ratio/intent tests; scanner filters, stale/missing
  analytics, liquidity, multipliers and invalid strike configurations are checked.
- Analytic vertical, put-spread, butterfly, straddle/strangle and condor examples
  verify debit/credit, bounded/unbounded payoff, break-evens, costs and quantity
  scaling. Non-100 explicit multipliers scale cash values as expected.
- Position tests cover multiple packages, additions, partial/full reductions,
  rejection of excessive reductions, multiple strategies and distinct expiry lots,
  per-package Greek normalization, aggregate exposures and stale/unknown Greeks.
- Registry implementation metadata remains separate from draft definitions.
  Existing default-deny risk and disabled paper execution tests remain green.
- Ruff lint and format checks passed; `pip check` found no broken requirements.
- A 0.3.0 wheel built offline; actual wheel imports, packaged registry metadata
  and synthetic strategy analyses were verified outside the editable source path.
- Synthetic demo ran at quantities one and two, preserving proportional costs,
  terminal bounds and Greeks. Full JSON is in [SPRINT_3_EXAMPLE.json](SPRINT_3_EXAMPLE.json).
- Sphinx build completed with exit 0 and the existing unrelated orphan-page
  warning for `ibkr_equity_cache_accuracy.rst`. Diff whitespace checks passed.

## Synthetic numerical examples

Illustrative spot 100, volatility 25%, annual rate 4%, continuous yield 0,
2026-12-19 observation, 2027-01-15 expiry, multiplier 100, one package and
$0.65 entry fee per option contract:

| Structure | Entry estimate before fees | Fees | Max terminal profit | Max terminal loss |
| --- | --- | --- | --- | --- |
| 100/105 bull call spread | $192.319343 debit | $1.30 | $306.380657 | $193.619343 |
| 90/95/105/110 iron condor | $120.872974 credit | $2.60 | $118.272974 | $381.727026 |

The vertical's local delta is about 26.8773 share-equivalent units and vega
about $1.9652 per volatility percentage point. The condor's local delta is
about -1.7381 and vega about -$9.1242 per volatility percentage point. All
values are deterministic fixture calculations, not market fills or measured
strategy profitability. The exported JSON also includes terminal scenario P&L,
break-evens, model input timestamps, quality flags and explicit warnings.

## Optional real read-only demonstration

The Alpaca demo was exercised with the documented explicit SPY expiry/strike
parameters, free IEX/indicative feeds, and paper credentials. Both analyses
returned `no_candidate`, with null debit/credit, risk bounds and Greeks, rather
than manufacturing a package. The rejection map includes stale/missing quotes,
zero price/size and normal strike/right exclusions. Rejection keys are per-leg:
the same universe is checked separately for each strategy role.

Actual data stays in ignored `.cache/sprint3/alpaca.json`. The CLI now prints
rejection-reason counts as well as status. No quote-age limit was increased,
no paid feed or subscription was used, and no paper/live order was submitted.
The trading client still uses `https://paper-api.alpaca.markets/v2`.

## Limitations and Sprint 4

BSM is European with constant continuous yield/rate/volatility. It is not an
exact American valuation and does not model discrete dividends, early exercise,
assignment, borrow or funding. Local Greeks and snapshot/provider Greeks have
separate provenance/units. Missing volatility and stale inputs do not become
assumed values. Same-expiry terminal cash-equivalent loss is not buying-power
validation or an interim-loss guarantee. Scenario evaluation is at expiry, not
a pre-expiry liquidation stress model. Corporate actions, product expiry calendars,
standard deliverables, surface fitting and advanced volatility forecasts remain
future qualification work. Bounded candidate search may omit valid combinations
outside the configured retained candidates.

Sprint 4 plan: deterministic account/portfolio snapshots and limits; per-trade
loss/exposure, buying power, daily loss/drawdown, freshness and reconciliation;
duplicate/idempotency protection; emergency shutdown and rejection monitoring;
approvals bound to exact proposal/input snapshots. Then mock-test native Alpaca
`mleg` payloads and order lifecycle. Keep submission disabled until separately
approved and risk-qualified. No frontend or AI agent is needed for those gates.
