# Classical machine learning research

The initial model inventory is a mean/prior baseline plus linear, ridge, lasso,
elastic-net and binary logistic models, using scikit-learn 1.10.0. A fixed finite
candidate list supports bounded grid or seeded random ordering, at most 20
trials. Numeric hyperparameters are typed; user Python, formulas, model modules
and pickle/joblib checkpoints are not accepted. Trees/ensembles, boosting and
deep learning remain deferred pending demonstrated improvement and data volume.

Every experiment records hypothesis, source dataset/frame, feature/label/split
configurations, source/dependency identity, random seed, every evaluated/rejected
trial, durations, baseline comparison and diagnostics. StandardScaler is fitted
only on training observations. The persisted JSON contains the exact means,
positive scales, coefficients, intercept, feature contract and calibration. Safe
JSON inference is tested against the installed sklearn estimator numerically.

Training, candidate selection, calibration and optional final test use distinct
chronological windows. Feature/label missingness fails the required partition;
overlapping label horizons, unavailable labels and explicit embargo/purge periods
are excluded with counts. Expected session-based label end times distinguish
right censoring at a boundary from a missing outcome inside the sample. Final
test features/labels are not constructed when testing is not explicitly requested.

Candidate selection minimizes validation MAE or Brier loss. Regression reports
MAE/RMSE/residual mean and, after calibration, coverage of an absolute-residual
90% interval. Binary classification uses a dedicated Platt calibration period
with both classes, then Brier/log loss/reliability bins/ECE/accuracy. Calibration
fit is not described as OOS calibration performance. Exchangeability behind
residual intervals can fail in financial series; no nominal coverage guarantee
is made. Uncalibrated scores do not mean probability of profitable execution.

Explainability includes standardized coefficients and seeded validation-period
permutation loss changes, computed before the later calibration fit. Selection
data diagnostics are not independent final-test evidence. Correlated inputs can
make importance unstable; neither coefficients nor importance establish causality.

Every output remains execution-ineligible. Mandatory robustness reasons include
missing independent strategy replay/risk review, absent final test, configured
minimum validation improvement failure and final-test baseline degradation where
applicable. Model MAE or delayed-close target returns are never represented as
realistic strategy P&L. No model is automatically approved.

## Phase 9C checkpoint

The three added ML tests passed: train-only scaling and horizon purge, invariance
to contaminated/removed final-test data when not requested, explicit final-test
evaluation, dedicated probability calibration, denial of missing selected inputs,
safe artifact shape/finite checks and inference parity with sklearn. Seven earlier
research tests passed before this milestone. API/job/registry integration and
durable final-test exposure controls are subsequent integration work.
