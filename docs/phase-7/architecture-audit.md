# Phase 7A — existing platform audit

Branch: `quant-platform`. No upstream core, release, agent prompt or runtime change
is authorized by this implementation. Phase 7 supersedes the earlier blanket
deferral of paper-execution development, but actual external orders still require
verified paper identity, successful equity acceptance and explicit order approval.

## Verified source inventory

| Area | Existing owner | Finding |
|---|---|---|
| Configuration | `quant_lab/config/settings.py` | Immutable paper-only settings; default dry-run; no implicit dotenv |
| Broker core | `lumibot/brokers/broker.py`, `brokers/__init__.py` | Existing common lifecycle and broker exports; preserve upstream |
| Alpaca | `lumibot/brokers/alpaca.py` | SDK authentication, injected client, reads, native mleg, cancel/modify, polling/stream; defaults must be constrained by an extension |
| Data | `lumibot/data_sources/alpaca_data.py`, `quant_lab/data/providers/alpaca.py` | Reuse qualified IEX and indicative reads; never assume OPRA entitlement |
| Historical clock/fills | `quant_lab/backtests/lumibot_adapter.py`, `replay.py` | Real pinned LumiBot lifecycle and atomic package fill adapter; shared cash, event/availability cutoffs |
| Portfolio | `quant_lab/portfolio/broker.py`, `management.py` | Broker balances authoritative; unmatched holdings/orders block readiness |
| Risk | `quant_lab/risk/engine.py`, `market.py` | Default deny, explicit limits, freshness, contract validation, reservations; existing engine focuses on option proposals |
| Order journal | `quant_lab/execution/ledger.py`, `lifecycle.py` | Durable IDs, cumulative ratio-balanced fills, kill switch, unknown recovery; broker reconciliation currently mleg-only |
| Internal simulator | `quant_lab/execution/simulation.py` | Synthetic-only fills, partial whole packages, costs, no midpoint fill assumption |
| Broker transport | `quant_lab/execution/paper.py`, `readonly.py` | GET-only facade; submission unconditionally disabled |
| Terminal | `quant_lab/terminal/`, `terminal/src/` | One authenticated research terminal with 15 routes; no execution controls |
| Persistence | `quant_lab/data/storage/local.py`, terminal SQLite | Existing DuckDB market history and SQLite ownership/jobs; reuse |

## Phase 1–6 readiness and blockers

Phases 1–5 have committed offline regression coverage. Phase 6A–C are checkpointed;
options/scanner, retention, validation, deployment and final qualification work
was still in progress at interruption. Phase 6 is **not yet fully accepted**.
Do not represent the dashboard as a verified paper broker monitor.

Critical prerequisites for external execution: a broker-independent equity order
contract and matching risk/ledger adapter; single-leg reconciliation; verified
paper-account allowlist; manual approval tied to exact intent and fresh state;
unknown-outcome reconciliation; protected nonretrying submission transport;
restart and cancel-race qualification. Options execution follows successful equity
acceptance. Existing option payload tests are not broker acceptance evidence.

No broker credential values were inspected or printed. No broker call, order,
paid data request, additional brokerage integration or live endpoint was added
during this audit. AI provider qualification and macro vintage data remain absent.
Docker Desktop was found outside PATH; daemon 29.9.3 and Compose 5.7.0 were verified.

## Upstream documentation reviewed

The installed source, rather than current web documentation, determines callable
contracts. [LumiBot Alpaca broker](https://lumibot.lumiwealth.com/brokers.alpaca.html)
and [Alpaca backtesting](https://lumibot.lumiwealth.com/backtesting.alpaca.html)
were reviewed alongside the pinned adapter. [Alpaca paper trading](https://docs.alpaca.markets/us/docs/paper-trading)
documents its separate paper environment and simulation limitations, including
missing queue priority, market impact and latency slippage. The fixed trading
root is `https://paper-api.alpaca.markets/v2`; market-data hosts are separate.

Next implementation uses existing replay and simulator services first. External
paper verification stays pending until prerequisites and explicit acceptance
authorization are satisfied. Phase 8 and Interactive Brokers remain deferred.
