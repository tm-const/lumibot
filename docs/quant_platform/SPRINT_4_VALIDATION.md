# Sprint 4 validation checkpoint

Validated locally on 2026-12-19: 212 custom tests pass with external network
blocked; Ruff lint/format pass and pip check reports no broken requirements.
The 0.4.0 wheel builds offline, excludes generated build/test trees, and its
isolated imports and complete synthetic simulation pass. The package-discovery
configuration now excludes build namespaces and uses an ignored artifact folder.

New tests cover exact risk binding/expiry, limits, missing data, standard
contracts, calendar cutoffs, native debit/credit/ratio payloads, duplicate IDs
and economic exposure, shared capital reservations, kill switches, partial
packages, open/add/reduce/close, cash/basis/realized P&L/fees, restart recovery,
timeout ambiguity, broker parent/leg reconciliation, unknown ownership,
read-only SDK transport and before/after hedge analysis. Prior tests pass.

[SPRINT_4_EXAMPLE.json](SPRINT_4_EXAMPLE.json) is synthetic only: one bull call
spread reserves $196.30 risk; its local fill leaves equity $99,974.70 and
cash $99,806.858873. An oversized addition is rejected by seven limits.
These are fixture economics, not broker fills or historical performance.

Architecture, inventory, commands and limitations: [SPRINT_4.md](SPRINT_4.md).
No actual broker paper/live order, paid request, remote push or release occurred.
The optional real read-only Sprint 4 demo was not rerun. Unknown broker fees,
strategy realized P&L and trusted high-water baseline remain explicit gaps.
All broker writes remain disabled; submission authorization is a future gate.
