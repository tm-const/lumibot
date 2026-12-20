# Controlled replay

`quant_lab/terminal/testing.py` extends the existing `Replay` engine rather than
introducing a backtester. A session binds a retained dataset and the same typed
`Experiment` used by backtests: scheduled orders, explicit policy/costs, seed and
ordered timestamps. Create is owner-scoped and idempotent. Play/pause/step/stop
is available under **Testing & replay** in the existing frontend.

API: `GET /api/v1/testing`, `GET/POST /api/v1/replay`,
`GET /api/v1/replay/{id}`, `POST /api/v1/replay/{id}/control`.
Control JSON requires `action`, `expected_cursor`, and optional `steps` (1–20).
Create requires an `Idempotency-Key`, dataset ID, title and experiment. Requests
use existing session, role, CSRF, rate and ownership protections. A stale cursor
gets 409; duplicate clicks cannot allocate/fill another event. Completed/stopped/
failed sessions cannot resume. Create another explicit experiment to restart.

The server reconstructs the immutable processed prefix, never unpickles an engine.
The strategy receives only the original time-filtered view. Results match an
ordinary backtest at the final cursor. Restart changes running sessions to paused.
Browser play schedules requests at the selected delay; the server does not run an
unattended strategy. Closing the browser stops stepping. No external order is sent.
Long prefixes cost more to reconstruct; this is a bounded local tool, not a
low-latency exchange simulator. Dataset expiry prevents further reads or stepping.
