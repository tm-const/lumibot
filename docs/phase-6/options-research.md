# Phase 6D — options research checkpoint

The chain uses retained as-of data, server filtering/sorting and bounded pages.
Filters cover calls/puts, strike/expiry ranges, dated OI/volume, IV, spread,
delta, moneyness and midpoint premium. Extended columns preserve missing last
trades/analytics. Volatility charts show observed points, never an invented fitted
surface. Ten existing proposal builders supply backend payoff and signed,
multiplier-scaled Greeks. Same-expiry scenario grids use explicit European model
assumptions; cross-expiry terminal payoff shortcuts remain prohibited.

Contract comparison supplies explicit rate, dividend yield and optional volatility
override to the existing BSM model. Residuals are per-share research estimates;
they are not arbitrage evidence, American valuations or executable prices.
Missing/stale volatility remains unavailable unless the user supplies an assumption.

The existing scanner retains its filters. Ranking jobs reuse independent Phase 5
risk gating and disclose no-trade outcomes. Quote-bearing ranking requests require
explicit licensed retention (positive, at most 168 hours), cannot export, and lose
request/result/workspace content on expiry. Access expires immediately; logical
purging runs at startup and within 30 seconds while the worker runs. Forensic
erasure, encrypted storage and expired backups are operator responsibilities.
Cancellation wins over late result publication. Monte Carlo workloads are bounded
to two million path steps, rather than allowing model limits to multiply unchecked.

Validation: 279 custom backend tests passed, including real child-process ranking,
expiry/export enforcement, comparison against the pricing source, cancellation
at publication and resource limits. Frontend strict typechecking passed. Broader
browser qualification is tracked separately; the prior foundation has three
passing browser tests. No external broker or paid data call was made.
