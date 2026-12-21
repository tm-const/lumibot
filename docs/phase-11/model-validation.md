# Machine-learning and optimization validation review

The authoritative owners are `research/datasets.py`, `ml.py`, `discovery.py`,
`statistics.py`, `allocation.py` and `models/forecasting/classical.py`. No extra
framework or model family was added during the feature freeze.

Review and existing adversarial tests cover event/availability-aware feature
construction, corporate-action/gap refusal, unavailable labels, chronological
train/validation/calibration/test windows, purged overlapping labels and embargo,
training-only scaling, bounded seeded grid/random search, independent calibration,
explicit final-test access and durable overlapping holdout reservations. Missing
outcomes cannot silently remove losses. A reused final holdout is explicitly
acknowledged as exposed, not relabeled untouched. Trial failures/rejected models
remain visible. JSON artifacts/checksums/shapes and numerical parity with the
fitted sklearn model are tested; pickle/custom-code upload is absent.

The clock audit corrected a common direct-Python historical cutoff/fold weakness.
Feature/ML source identities now explicitly include that clock implementation;
changing it invalidates compatible-source claims. Old artifacts may still be
inspected as old research, but monitoring/promotion must require requalification
under the current source identity. Four source-mutation tests enforce that link.

The current ML experiment is one chronological split with calibration, not full
nested rolling/cross-asset certification. The generic Phase 5 walk-forward service
does not prove that every Phase 9 ML plan has nested tuning. Within-request Holm
adjustment does not correct all historical searches. Small synthetic benchmark
improvements and residual intervals do not establish predictive skill or calibrated
market coverage. Portfolio allocation is a small long-only constrained numerical
workflow, not account-qualified orders or complete risk attribution.

Saved-model monitoring checks feature missingness/standardized mean shift and
training age, verifies the feature/source contract and cannot consume an untouched
test accidentally. It is explicitly retrospective. Concept drift, newly arriving
prediction/outcome error, calibrated forward degradation and automatic retraining
are not implemented or qualified. Models remain draft; promotion requires a new
experiment, independent robustness/risk evidence and explicit review. No monitoring
alert can approve or submit an order.

Release review must retain these limits, compare against simple baselines and
predeclare sample/uncertainty/cost/regime requirements. No universal Sharpe/return
cutoff or aggregate score can replace required data, independent validation,
financial risk review or actual forward evidence.
