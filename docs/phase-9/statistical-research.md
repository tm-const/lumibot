# Statistical, factor and temporal research

The bounded statistics adapter uses SciPy and statsmodels 0.15.0: descriptive
moments/quantiles, Pearson/Spearman effect sizes, OLS with explicit HAC lag count,
Huber robust regression, ADF and Engle–Granger tests, Ljung–Box autocorrelation,
and seeded moving-block bootstrap mean confidence intervals. Holm adjustment
covers the tests in one request, not all research conducted by a user. Correlation
coefficients are descriptive; independent-observation p-values are not attached.
Perfectly collinear cointegration problems are omitted explicitly. At least 30
observations are required; paired series must share an aligned clock. Callers
must establish units, corporate-action handling and stationarity assumptions.

Moving-block confidence intervals assume weak stationarity and enough independent
blocks. HAC and cointegration inference have model assumptions and finite-sample
limitations. Neither significance nor a small p-value establishes tradable profit.
Event studies, structural-break tests and comprehensive factor attribution remain
pending rather than inferred from these diagnostics.

Factor research accepts explicitly dated numeric observations and separately
dated retrospective outcomes. It produces ranks, z-scores, Pearson IC and rank
IC per complete cross-section. A missing/delisted or unavailable outcome makes
that period's IC null; removing the asset to improve a result is not automatic.
Value, quality, size and carry need qualified PIT inputs; none are fabricated.
Cross-asset/precious-metals hypotheses can use available ETF histories and these
generic paired diagnostics, with no built-in directional investment beliefs.

Temporal baselines compare a fitted autoregression with training mean, last
return and zero return. Conditional normal forecast intervals and explicit-decay
EWMA volatility are provided; they are forecasts, not measured OOS skill. GARCH,
state-space, HMM and calibrated volatility surfaces are deferred until a measured
gap and sufficient data justify them.

Regime comparison fits scaling and KMeans only on a declared training prefix.
Rolling input features use present/past returns only; later assignments are
filtered OOS and never smoothed backward. Cluster distances are not probabilities.
Empirical transition frequencies use training only. Training-fit assignments
are labeled as such and cannot be represented as contemporaneous historical
signals. The existing Phase 5 deterministic indicator engine is unchanged.

Seven focused research tests passed at this checkpoint: known regression slope,
seeded null correlation, bootstrap reproducibility, multiplicity bounds, missing
factor outcomes, forecast shape and invariance of fitted regimes to changed
future observations, in addition to the 9A checks. An API compatibility test
caught removal of statsmodels' old `AutoReg.old_names` parameter; the adapter now
uses the installed public API. Full regression qualification follows integration.
