# Isolated environments

Offline development needs no broker credentials. Historical backtests retain their
Phase 5 account/knowledge-time boundary. Controlled historical replay persists its
own session/cursor. `internal_forward` sessions are separately labeled and consume
only deliberately supplied retained events; continuous current-data subscription
and event append are not yet implemented. Neither mode produces broker fills.

Alpaca paper remains a separate GET-only account service and disabled submission
boundary. Its balances must come from the broker; simulator capital never replaces
them. No new live environment is accepted. Terminal demo and observed research
state directories cannot be interchanged. Existing execution ledgers bind one
account and environment; unknown outcomes preserve reservations across restart.
