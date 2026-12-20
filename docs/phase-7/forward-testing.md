# Forward testing status

The terminal now persists owner-scoped retained-event experiments labeled
`internal_forward`, with configuration, cursor, state and backend results.
Pause/stop survive restart; no automatic resume occurs. This qualifies deterministic
event plumbing, not continuous forward market evaluation. See [replay](market-replay.md).

Continuous data ingestion, saved signal/regime/scoring decisions for arriving
snapshots, persistent strategy scheduling and backtest-versus-paper performance
comparison remain missing. Existing Phase 5 metrics can later compare independently
labeled samples; no short positive synthetic result is profitability evidence.
