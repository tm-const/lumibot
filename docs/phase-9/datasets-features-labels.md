# Point-in-time datasets, features and labels

`quant_lab.research.datasets` extends the existing immutable historical dataset;
it does not download new data. Every decision reconstructs the historical view
using both event and availability timestamps, including revisions, instrument
metadata and membership. The frame records dataset ID, configuration, source
implementation hash and numerical dependency versions.

Initial scope is explicitly USD, regular XNYS, raw equity/ETF bars at one-minute
or daily completed intervals. Annualization, staleness and option selection are
explicit. Missing sessions, stale bars, ineligible membership and corporate
actions in a calculation window produce null features with reasons. No general
total-return adjustment, currency conversion, futures history, numeric macro
vintages or fundamentals are claimed. Fixed universes can be survivorship biased.

The versioned registry describes returns, close/volume, existing regime-rule
trend/momentum/RSI/ATR/RV/drawdown/volume/IV diagnostics, fresh spreads, explicitly
selected contract Greeks, dated OI and DTE. Regime-rule features retain that
engine's 41-bar warmup; absent IV/Greeks remain null. More feature categories in
the Phase 9 request remain pending rather than synthesized from unavailable data.

Labels are generated separately: net simple return, net direction, future sample
log-return volatility, or maximum drawdown. Entry uses the explicitly delayed
next completed close, with a configurable subsequent bar horizon. This is a
retrospective proxy, never an executable fill. Round-trip costs/slippage are
deducted once for return/direction; volatility and drawdown are price-path
statistics. Outcome availability includes revisions. Missing/gapped outcomes
remain null; there is no zero-return substitution or silent survivor deletion.
Benchmark, barrier and regime-transition labels remain pending.

## Milestone 9A checkpoint

Audit and library evaluation recorded. Four focused offline tests passed,
covering revision isolation, availability/shape validation, missing input,
corporate actions, membership, session gaps, delayed/costed labels and reuse of
existing indicators. Full regression qualification follows integration.
This checkpoint does not establish financial predictability or execution approval.
