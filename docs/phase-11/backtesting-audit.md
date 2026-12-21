# Historical testing integrity audit

Owners: `backtests/replay.py`, `lumibot_adapter.py`, `validation.py`, `metrics.py`,
`data/processing/history.py`, with Phase 5 policy and the pinned LumiBot atomic
package fill algorithm. The existing engine remains authoritative.

The code/test review confirms explicit event/availability clocks, revision
knowledge, point-in-time membership, no synthetic replacement for missing quotes,
next-event fills, bid/ask/slippage/fees, shared cash and pending reservations,
explicit size, option settlement/exercise policies and retained unfinished positions.
Actual LumiBot lifecycle parity is tested against direct replay on identical
synthetic data/config; that is framework consistency, not independent market truth.

Contaminated fixtures cover future revisions/metadata, today-only membership,
future performance evidence, unavailable labels, missing dated liquidity and
future/undated source handling in the separate manual evidence owner. Phase 11
adds a direct-Python repeated-hour contaminant that exposed a real look-ahead
failure. Absolute instant comparisons and UTC revision keys fix it while preserving
stored observation times and dataset identities. A later fold cannot enter an
earlier view, two distinct folded observations remain distinct, and age checks
use elapsed time. See the financial audit/regression names for reproduction.

Default-deny risk and exact structure checks remain independent from ranking.
Calendars/diagonals require their conservative explicit cover/exercise path;
same-expiry payoff bounds are never reused as a cross-expiry guarantee. Stock
splits/dividends, exact provided settlement marks and physical/cash-equivalent
research policies have deterministic fixtures. Adjusted/index products, partial
assignment allocation, borrow/financing, delayed entitlement restatement and
product-specific exercise cutoffs remain limitations, not hidden defaults.

`test_repeatable_portfolio_costs_shared_capital_and_closed_trades` and
`test_real_lumibot_lifecycle_matches_strict_replay` establish repeatability for the
same code/data/config. Seeded MC/WF cases check resampling identities and disjoint
purge/embargo behavior. Source identities now include shared absolute-clock logic;
changed code must create new evidence rather than reuse old run IDs as proof.

No licensed representative historical-options universe, real broker interval
replay, independently observed fill comparison or genuine forward outcomes were
provided. Fixed-universe results retain survivorship caveats. Unknown economic/
filing vintages cannot be claimed as supported numeric data; the manual evidence
registry is not an operational retrieval agent. Backtest invariants are tested
within stated assumptions; empirical realism remains partially verified.
