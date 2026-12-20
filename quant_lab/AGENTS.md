Phase 5 runbook: `docs/quant_platform/PHASE_5.md`. Preserve event/availability
times, dated liquidity, explicit costs/settlement, licensed retention/export and
shared capital. No Phase 6 before review; no automatic submission.

Sprint 4 portfolio/risk/local simulation is documented in `docs/quant_platform/SPRINT_4.md`.
Risk readiness is simulation/dry-run only; broker submission remains disabled.

# Quant Lab conventions

Custom platform instructions are in the opening section of root `AGENTS.md`.
Architecture and runbook: `docs/quant_platform/FOUNDATION.md`.
Sprint 2 data runbook: `docs/quant_platform/SPRINT_2.md`; Sprint 3 analytics and
proposal runbook: `docs/quant_platform/SPRINT_3.md`. No orders, live trading,
paid data calls or agent implementation. Builders create unapproved proposals only.
Use the scoped pytest/Ruff configuration in this directory. Keep framework
behavior changes out of this package; model and strategy work begins only after
the foundation passes its documented validation gates.
