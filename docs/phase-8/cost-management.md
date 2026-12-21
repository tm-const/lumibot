# Reservation ledger

ResearchBudgetLedger is a deterministic append-only reservation/event foundation;
it is not yet wired to live native provider calls. Atomic SQLite transactions
reserve run/day tokens, estimated USD, model calls and distinct agent count.
Concurrent requests cannot allocate the same remaining envelope. Durable idempotency
prevents reusing a call identity for different input. No quota/history reset occurs.

CallEnvelope requires the actual possible provider output envelope and capability
reference, not merely a requested output limit. A future qualified adapter must
verify those inputs against the provider catalog before reserving. Unknown usage
keeps the whole reservation, including after interruption. A later exact usage
receipt may resolve it; existing receipts cannot be relabeled or overwritten.

Normalized input includes cached input; normalized output includes reasoning.
These subcounts are retained without double counting. Estimated USD remains
conservative; reported charges and unknown subscription-credit debits are separate.
Synthetic usage fixtures are not actual model billing measurements. Model inference
and paid fallback remain disabled. Per-agent/tool/round/time enforcement in the
native orchestration adapter and provider-specific price/capability validation
remain pending. GET /api/v1/ai-research/budget exposes only the caller's ledger.
