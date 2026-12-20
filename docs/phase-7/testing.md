# Testing

Use the full custom command in [Phase 6 development](../phase-6/development.md).
The latest 282 passing tests include all prior offline checks and two new replay
tests: final-result parity with the existing backtest, stale-cursor rejection,
durable paused state after an actual application factory restart, and rejection
of a live testing environment. Nine frontend component tests and production
typechecking/build also pass. Expanded browser tests exercise validation, real
HTML report generation, scanner, replay controls and prior research workflows.

External broker tests were not run. Workflow E requires verified paper identity,
implemented equity pipeline and explicit human approval of the exact order.
Workflow F follows successful E. No default CI test may transmit orders. Current
credentials, order permissions and brokerage timings remain unverified.
