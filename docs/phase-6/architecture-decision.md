# ADR: a small presentation layer over the existing research platform

Status: selected for Phase 6 after the repository and licensing audit.

Choose Option C: React, strict TypeScript, Vite, Tailwind, accessible semantic
components, TanStack Query/Table and Plotly's strict browser bundle. Add a modular
FastAPI API because no general research API exists; its runtime is already
installed. Keep the frontend under `terminal/` and API/adapters under
`quant_lab/terminal/`. The server serves the built frontend from the same origin.

Option A has no applicable dashboard: the existing wallet setup app belongs to a
different broker integration. Option B would couple research to Freqtrade or
Hummingbot models and execution controls and still need substantial options/API
work. OpenBB's data-platform source is not evidence that its complete hosted
terminal frontend is reusable. Python UI frameworks remain viable alternatives,
but another callback/session server is unnecessary for the selected typed API.

Reuse QuantStats Lumi and Phase 5 metrics with separate named conventions. Reuse
LumiBot lifecycle/replay, provider models, scanners, construction, pricing and risk.
A bounded local process worker dispatches typed operations; SQLite owns sessions,
workspace metadata, jobs and audit records. MarketStore/ResearchStore remain the
DuckDB owners for licensed data and research results. No Redis/Celery/Postgres,
monitoring server, AI orchestration or replacement backtester is introduced.

Research mode and isolated demo mode are explicit server choices. Same-origin
HttpOnly sessions, CSRF, roles and ownership protect API operations. No generic
shell/Python execution, arbitrary download URL, broker order route or risk override
is exposed. Missing macro/AI prerequisites are disclosed rather than simulated
as production capabilities. Real demo data is synthetic and clearly labeled.

Financial calculations remain on the backend. Charts consume normalized values
and do not recalculate authoritative prices, risk limits or score components.
Phase 6 milestone tests/checkpoint commits follow A through G. Phase 7 is outside
this authorization and requires review after Phase 6.
