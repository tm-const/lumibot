# Risk qualification

Keep `risk/engine.py` authoritative for its existing option-proposal contract;
absence of limits defaults to deny. Every intent binds immutable snapshots and
expires quickly. Reservations serialize across strategies. Stale/missing data,
unreconciled positions, unverified contract metadata, daily loss/drawdown or
liquidity failures deny readiness. UI or AI output cannot override these checks.

Phase 5 replay preserves its independent explicit research policy. Neither a
replay success nor simulated risk approval authorizes an external broker write.
Equity paper intents and manual approval still need a qualified integration.
