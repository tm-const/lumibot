# Implementation checkpoint

Phase 7 is partially implemented, not complete. The audit and controlled replay extension are ready for local review. External paper submission remains disabled.

The extension reuses Phase 5 replay, shared capital, schedules, risk, costs and metrics, plus terminal authentication/CSRF/ownership and SQLite. Sessions retain configuration, dataset identity, cursor, state and results. Duplicate cursor requests fail; restart pauses play. Dashboard `/testing` provides play/pause/step/stop and playback delay. Internal forward mode consumes retained events only; continuous feed ingestion and scheduling are not implemented.

Phase 6 prerequisite fixes include the builder loading race, synthetic validation/scanner templates, quote-snapshot retention, benchmark alignment before report metrics, and applied/restored polling preferences. Docker remains an unqualified candidate with Docker build qualification in progress.

Verification: 283 custom tests passed in 29.94 seconds; nine component tests, strict TypeScript/production build, Ruff and pip consistency checks pass. Five browser workflows passed in 44.5 seconds; preference persistence passed separately in 3.1 seconds including runner. Actual subprocess backtests and QuantStats HTML reports were generated. Synthetic tests do not establish broker acceptance.

New API: `/api/v1/testing`, `/api/v1/replay`, `/api/v1/replay/{id}` and its `/control` operation. Implementation: `quant_lab/terminal/testing.py`, `terminal/src/pages/Testing.tsx`. Tests: `quant_lab/tests/test_testing_sessions.py` and terminal browser suite. Use [demo startup](../phase-6/development.md), then **Testing & replay**.

Remaining: equity paper order/risk/lifecycle integration, allowlisted account verification, per-order approvals, nonretrying writes, single-leg reconciliation, continuous forward ingestion, comparison services, execution dashboard and actual acceptance. See [readiness matrix](platform-validation.md). No external order was sent and no broker response/fill/timing was invented. Upstream core, README and agent runtime are unchanged. No remote push/release occurred. Phase 8 is deferred.
