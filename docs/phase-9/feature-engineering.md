# Feature registry and calculations

The authoritative initial registry is `research.datasets.feature_registry()`;
authenticated `GET /api/v1/features` exposes the same definitions. Each has ID,
version, methodology, required inputs, minimum observations, normalization and
missing policy. Generated frames add the immutable dataset, decision clock,
per-row latest availability, quality flags and implementation/dependency identity.

Simple return is the latest completed close divided by the preceding completed
close minus one. Log return is the logarithm of that ratio. Close and volume are
raw completed-bar values, never fills or trade-size substitutions. The existing
Phase 5 regime engine owns trend, momentum, RSI, ATR, realized volatility,
drawdown, relative volume and IV diagnostics; its global 41-bar warmup remains.
Calendar gaps and raw corporate-action windows invalidate affected calculations.

Fresh underlying bid/ask supplies spread. Explicitly selected dated option
metadata supplies DTE; fresh normalized analytics supply Greeks. Missing IV or
Greeks remain null. Theta is per day, vega/rho per percentage point. Dated OI
requires a fresh quote and current-session measurement. No quote is labeled NBBO
or upgraded to a paid source.

Descriptive summaries report available-value counts, missing counts, mean,
sample standard deviation and extrema. They do not impute model inputs. Pairwise
correlation research is a separate statistics job; a comprehensive interactive
feature correlation matrix and full requested feature categories remain pending.
Scaling belongs exclusively to the training-fitted saved model pipeline.

See [dataset/label contract](datasets-features-labels.md),
[validation](model-validation.md), and [remaining work](known-limitations.md).
