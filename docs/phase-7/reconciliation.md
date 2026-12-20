# Reconciliation

Existing broker portfolio reads detect mismatched holdings, unexpected orders,
unknown attribution and potentially truncated order lists. Existing lifecycle
reconciles client IDs with verified mleg parent/child quantities and fill prices.
Unknown state blocks readiness and retains reserves. Broker balances remain the
external paper source of truth. No unmanaged position is closed automatically.

Equity and single-leg observations, continuous reconnect synchronization, external
cash/fee reconciliation and accepted external cancellation still require extension
and qualification. They are not inferred from the internal replay receipt.
