# Retrospective model diagnostics

The monitoring job accepts an owned retained model ID and a new retained dataset
with the exact saved feature contract. Artifact dimensions/checksum and model
implementation identity are checked before inference. Historical features are
rebuilt at each supplied decision time. An untouched test interval cannot be read
through monitoring as an alternative to explicit final evaluation.

For each feature, the descriptive mean shift is the absolute difference between
the available monitoring-sample mean and training mean, divided by the saved
training scale. Missing values are counted separately. Completely missing columns
have null mean shift, not an invented zero. Threshold exceedance, missing-rate
exceedance and old training data produce separate alerts.

Predictions carry decision and feature-availability timestamps. Their evaluation
is explicitly `retrospective_retained_history_diagnostic`. Distribution shifts
do not prove concept drift, and model confidence does not equal trade expected
value. The current service does not automatically join subsequent realized
labels, produce a genuine forward report, retrain or deploy a replacement model.

The UI's diagnostic request excludes the untouched final test by default. These
historical recalculations cannot satisfy Phase 7 genuine forward acceptance.
Deployment, outcome-error/calibration monitoring and operator-reviewed replacement
remain follow-up work after independent replay/risk qualification.
