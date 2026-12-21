# Bounded discovery and anti-overfitting

`research.discovery` accepts a finite list of typed rules: registry family,
explicit package legs, feature/comparison/threshold, holding steps, package count
and entry/exit cash limits. There is no user code or LLM-generated Python. Only
existing draft registry families are accepted; construction qualification remains
the strict replay engine's responsibility. All trials share one immutable replay
risk policy. It is not part of the parameter search.

Grid order or seeded random ordering is capped at 20 candidates/trials. Each
trial runs independent training and selection windows through the existing
`Replay`, with later-event observed bid/ask fills, explicit fees/slippage, shared
cash, native combined-package behavior and deterministic risk restrictions.
Existing lots are closed using real quotes; unresolved lots/pending orders,
missing signals beyond the configured ceiling, insufficient closed trades and
any risk rejection make the trial ineligible. They are retained as rejected
results. A high score cannot reverse a rejection.

Selection uses net return minus drawdown minus an additional explicit fee
penalty. This is a research preference, not an expected-return forecast. The
Pareto set compares selection-period net return, drawdown and fees. Final testing
is optional and performed only after selection on an independent window. Cash
restarts at each window; no hidden cross-window positions are transferred.

The terminal reserves overlapping holdouts transactionally by owner, symbol and
period, across both model and strategy searches and dataset revisions. Retrying
the same idempotency key reuses the reservation. Cancellation/failure does not
erase exposure history. A new overlapping request requires explicit acknowledgement
and is marked previously exposed. This prevents the application from silently
calling a reused interval untouched; it cannot control information seen in an
external notebook, manual statistics request or another user account.

Existing Phase 5 walk-forward folds, purge/embargo and seeded block simulations
remain available. ML selection uses train-only preprocessing and a separate
calibration window. Every result records the number of attempted trials and
failed/rejected configurations. Holm testing is scoped to one statistics request.

## Checkpoint and outstanding diagnostics

The synthetic discovery regression passed through actual package replay with
training/validation/test closed trades. A deliberately impossible risk ceiling
rejects the candidate and leaves no selected strategy. No strategy is approved:
cross-asset/cross-regime robustness, cost-sensitivity qualification, rolling/nested
discovery, parameter-stability certification, deflated Sharpe, PBO, reality-check
and SPA remain pending. No untested formula for these is substituted. The fixed
template legs do not automatically roll into newly listed contracts.
