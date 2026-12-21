# Implemented architecture

![Private research architecture](architecture.png)

The frontend is static content served by the same FastAPI process. Research,
pricing, deterministic risk, portfolio views and monitoring remain separate
modules in one application, with one bounded research subprocess and one
SQLite-backed queue. No extra network worker, PostgreSQL, Redis or monitoring
service is implied. The process owns private SQLite and DuckDB state; analytical
and metadata operations coordinate snapshots through the shared operation lock.

Alpaca adapters are operator-managed and explicitly paper-only; the terminal
does not connect automatically or submit orders. The fixed endpoint remains
`https://paper-api.alpaca.markets/v2`. Native AI inference awaits real-model
qualification. These are prerequisites, not healthy running services. A separate
financial ledger is operator-owned and must be explicitly included in stopped
backups; the diagram's ordinary state volume describes terminal-owned state.

The inspected diagram was generated with the approved built-in Image Generator
using the imagegen skill. No local drawing/post-processing fallback was used.
Its exact final prompt is recorded in [architecture-prompt.txt](architecture-prompt.txt).
It documents topology and state ownership; it is not a network-egress guarantee
or deployment security qualification receipt.
