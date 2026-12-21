# Constrained allocation, volatility and options research

`research.allocation` uses the installed SciPy solvers for equal-weight,
minimum-variance, mean-variance and historical-scenario CVaR research. At most 20
assets and 500 aligned return vectors are accepted. Every observation has an
availability timestamp at/before the declared training cutoff. Currency and
sampling conventions must be homogeneous; estimates are reported per period,
not annualized with an implicit frequency.

Sample covariance is explicitly shrunk toward its diagonal by the configured
fraction. Mean-variance maximizes sample expected return less risk-aversion times
variance and the configured turnover cost; minimum variance minimizes variance
plus that cost. CVaR uses the Rockafellar–Uryasev historical-scenario linear
formulation with explicit confidence and turnover auxiliaries. All methods
enforce invested capital, cash, asset minima/maxima, sector caps, supplied
liquidity caps and turnover. Shorts and leverage are unavailable.

An explicit existing RiskLimits object is required; absence denies allocation.
Full long-equity notional loss reserves conservatively respect per-trade,
underlying, strategy-allocation and total portfolio-risk ceilings, available
cash and the open-position limit. This hypothetical allocation does not prove
the account's current buying power, Greeks, permissions or a deterministic broker
approval. Account/risk/execution remain independent. No optimizer changes limits.

A linear feasibility solve precedes nonlinear optimization. Nonconvergence or
failure of an independent constraint recheck rejects the output; no fallback
silently relaxes constraints. Results include cash, turnover/costs, sample means,
covariance, variance contributions, empirical VaR/tail mean and assumptions.
Risk parity, HRP, maximum diversification and robust uncertainty sets remain
deferred; sample moment optimization alone is not allocation qualification.

The known diagonal covariance 1:4 case returns the analytical 80%/20% minimum
variance solution within tolerance. Tests also cover binding asset caps, CVaR
turnover, impossible turnover, absent risk policy and future-contaminated input.

Options comparisons reuse the existing historical chain, scanner, registry
builder, bid/ask payoff and European BSM services. Missing/stale quotes, absent
current-session OI/volume, spread/quantity violations and unbounded/excessive loss
reject a candidate. A comparison is never described as executable. POP/EV are
unavailable without a qualified outcome distribution. Cross-expiry path modeling,
American exercise/assignment and incomplete chain history remain explicit limits.
The retained stress job reuses existing full European repricing for configured
spot/IV/time scenarios. Material model assumptions remain visible.

Existing seeded block-bootstrap Monte Carlo is retained as the simulation owner;
no second engine is introduced. EWMA and autoregressive forecasts supplement
observed volatility diagnostics. GARCH, heavy-tailed/jump/correlated multi-asset
simulation, SVI/SABR calibration and historical macro/FX stress require further
data and qualification. No new advanced distribution is claimed operational.
