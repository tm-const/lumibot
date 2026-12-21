# Independent financial and options calculation audit

Phase 11B. Fixtures are synthetic correctness checks, not investment results.
Authoritative engines remain the existing modules; no production pricing,
backtesting or statistics engine was duplicated. New independent calculations
exist only in `quant_lab/tests/test_financial_audit.py`.

## Reference methods and supported conventions

The hand calculation uses equity 100→110→88→110 over exactly one ACT/365.25
year, three declared observation periods and closed trade P&L 20, -10, 0, 5, -5.
It yields total return/CAGR 10%, arithmetic annualized return 15%, drawdown 20%,
Calmar 0.5, profit factor 5/3, win rate 40%, average win 12.5, average loss -7.5,
expected trade P&L 2, capital utilization 50% and exposure-adjusted return 5%.
These numbers are fixture arithmetic, not observed strategy performance.

Sample volatility is `sqrt(0.0525) * sqrt(3)`; with zero risk-free rate, Sharpe
is approximately 0.377964 and Sortino 0.75. Empirical loss VaR at a 25% tail is
0.05 and CVaR 0.20 under the declared linear-quantile/tail-mean convention.
Nonzero annual risk-free input is converted geometrically to each observation
period. Undefined denominators and inadequate samples remain null with reasons.
The fixture deliberately lowers sample/elapsed guards for analytical testing;
production defaults are unchanged and it does not establish statistical adequacy.

Independent expected values use Python `statistics`/arithmetic rather than the
implementation's NumPy calculation. Applicable return, Sharpe, Sortino and
signed drawdown results are also checked against installed QuantStats Lumi 1.1.6.
Research drawdown is positive loss magnitude; QuantStats returns negative drawdown.
The terminal's separately named daily QuantStats CAGR uses its 252-period
convention, while research CAGR uses elapsed ACT/365.25. These are disclosed
conventions, not interchangeable values to combine silently.

Log-return sample volatility is independently checked with `math.log` and
`statistics.stdev`. Statistical mean, sample standard deviation and paired OLS
slope/intercept are checked against independent sample covariance/variance and
means on fixed seeded data. HAC changes uncertainty estimation, not that OLS
point estimate. This checks numerical services; it does not qualify a portfolio
beta/return-attribution workflow that the product does not implement.

## Options verification

Sixteen call/put cases compare BSM with independent numerical integration of
discounted terminal payoff under the stated risk-neutral lognormal distribution.
That reference uses SciPy quadrature, not the pricing engine's normal-CDF formula.
Cases cover ATM, ITM/OTM, deep tails, very low volatility, short and ten-year
maturities, negative rates and continuous yield. The ±12-standard-deviation
integration truncation is bounded far below the stated absolute price tolerance
for these fixtures; no general American pricing accuracy is inferred.

Existing dedicated tests retain put-call parity, IV inversion/bounds/bracket/
nonconvergence, expiry/zero-volatility null Greeks, finite-difference delta/gamma/
theta/vega/rho, signed Greek scaling, nonstandard explicit multipliers, bid/ask
entry, fees, debit/credit/payoff/breakeven bounds, unbounded tails and separate
cross-expiry refusal. Theta remains per calendar day, vega/rho per +1 percentage
point; signed ratios × packages × actual multiplier scale cash/Greek exposure.
Adjusted deliverables, discrete dividends, American early exercise, stochastic
assignment and exact broker fills remain unqualified. Theory is never a quote.

## Reproduced timing defects and repair

Direct aware Python values using the same ZoneInfo object can use wall-clock
comparison/subtraction during DST transitions, despite representing different
instants. The [Python datetime contract](https://docs.python.org/3/library/datetime.html)
and [ZoneInfo fold behavior](https://docs.python.org/3/library/zoneinfo.html)
explain that distinction. API JSON fixed offsets often avoid the same-object
case, so tests must also exercise the supported direct Python interfaces.

The red fixtures reproduced:

- New York March two-day option tenor: 48 hours calculated vs 47 elapsed.
- Autumn option tenor: 48 calculated vs 49 elapsed.
- A later repeated-hour quote entering an earlier historical cutoff, with distinct
  folded events also at risk of being collapsed as duplicate datetime keys.
- A one-hour-old quote appearing fresh, and a future chain escaping its initial
  availability refusal.
- CAGR using 30 wall-clock minutes instead of 90 elapsed minutes.
- A configured 30-second risk deadline lasting 3,630 elapsed seconds across the fold.
- Properly ordered volatility observations rejected by wall-clock order and
  future volatility points accepted during the repeated hour.

`utils/time.py` now supplies aware UTC instants and elapsed seconds. Pricing,
metrics, quote/scanner availability, historical validation/revision keys/views,
volatility diagnostics, proposal assumptions/analytics, scoring evidence and risk
assessment clocks use those absolute comparisons. Original stored event and
availability values, local date/calendar rules and dataset identity serialization
are preserved; no price/volatility or missing observation is inferred. Risk
assessment deadlines are created on a UTC clock. This changes incorrect direct
Python edge behavior, not execution eligibility or market-session policy.

Backtest/feature/ML/worker implementation identities now include the shared clock
source. Four mutation regressions verify that changing that implementation changes
the corresponding identity. Older model results therefore require their normal
source requalification; do not relabel prior artifacts as newly validated.

The focused pricing/history/risk/backtesting run passed 212 tests before the final
provenance regressions. The complete current suite passed 372 tests in 110.16 seconds, including 32 new independent audit/provenance cases. Ruff/format and pip consistency passed; the inherited physical-core detection warning remains disclosed. Two initial test setup errors were corrected
(missing quote symbol and incorrect fixture import); the previous scanner function
was separately replayed with the corrected fixture to establish red-before-green.
No failing assertion was weakened. No new package, model inference or account
request was needed.
