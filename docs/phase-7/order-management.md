# Order management readiness

Reuse `execution/ledger.py`, `lifecycle.py` and `native.py`. They provide durable
intent/client/broker IDs, reservations, ratio-balanced cumulative fills and
unknown recovery. `cancel_pending` is not confirmed cancellation. No blind resend
or independent-leg fallback is permitted. Local synthetic fills are separately
labeled and do not prove broker acceptance.

The existing reconciliation contract validates mleg parent and child identities.
Equity and single-leg broker reconciliation, durable manual approvals and external
submit/cancel/modify are outstanding. No dashboard control can send an order.
