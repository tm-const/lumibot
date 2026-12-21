# Chronological validation and anti-overfitting

An observation is usable for a partition ending at E only when its decision,
label-end and label-availability times precede E minus the explicit purge.
Subsequent partitions start after the explicit embargo. Expected session-based
outcome times distinguish boundary censoring from absent observations inside a
sample. Missing required features/outcomes fail research instead of deleting
potential losses. Calendars, annualization, label delay and round-trip costs are
explicit. No random train/test split is used.

Scaling and fitting see training only. The finite grid/random candidate list is
selected on validation only. Dedicated calibration then fits Platt probabilities
or an absolute-residual interval; calibration fit is not calibration performance.
Final-test rows/labels are not constructed unless explicitly requested. Selection
is frozen before final testing. Final-test requests reserve an overlap ledger
transactionally; repeated acknowledged access is labeled previously exposed.
Monitoring cannot read the model's untouched final-test interval.

MAE = mean absolute forecast error; RMSE = square root of mean squared error.
Brier = mean squared probability error; log loss uses both explicit binary class
labels. Reliability bins show empirical frequency separately from forecast
probability. Interval coverage is measured, never guaranteed by its nominal name.
Probability of a proxy target is not probability of a profitable broker trade.

The existing Phase 5 fold engine remains the rolling/expanding/purged
walk-forward owner. The new terminal model plan currently performs one four-way
chronological experiment; it is not a nested rolling ML study. Disjoint strategy
replay windows restart capital and require resolved positions. Minimum trades,
sample counts, missingness and hard risk failures cannot be offset by a high
objective. Robustness remains false without independent strategy/risk evidence.

Holm correction applies within one statistics request only. Block-bootstrap
confidence intervals assume weak stationarity and appropriate dependence blocks.
Cross-process/manual research multiplicity, nested ML selection, parameter/cost
sensitivity, DSR, PBO, SPA and reality-check qualification remain outstanding.
No result is called statistically defensible solely because a synthetic fixture
has low forecast error. See [strategy optimization](strategy-optimization.md).
