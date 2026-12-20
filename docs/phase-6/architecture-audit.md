# Phase 6A architecture audit

Audit baseline: `a9ffdb7a8`, branch `quant-platform`, 2026-12-19. The user's
Phase 6 request authorizes the dashboard extension while preserving paper-only,
no-submission boundaries. Root/scoped AGENTS.md, CLAUDE.md, FOUNDATION.md,
SPRINT_2/3/4.md, PHASE_5.md and BACKTESTING_ARCHITECTURE.md were inspected.

| Capability | Exact source owner | Phase 6 disposition |
| --- | --- | --- |
| Immutable paper settings, no implicit dotenv | `quant_lab/config/settings.py` | Reuse; terminal config separate |
| Basic stock/options/account reads, GET guard | `quant_lab/data/providers/alpaca.py`, `execution/readonly.py`, `providers/transport.py` | Reuse only for explicit provider reads; no paid fallback |
| Revision/TTL market storage | `quant_lab/data/storage/local.py` | Reuse connection/schema owner |
| Historical snapshots/as-of chains | `quant_lab/data/processing/history.py` | Reuse; import local licensed datasets |
| Chain scanner | `quant_lab/data/scanner.py` | Reuse filters/rejections |
| Pricing and units | `quant_lab/models/pricing/european.py` | Reuse BSM; European research estimate |
| Volatility diagnostics | `quant_lab/models/volatility/analytics.py` | Reuse; no fitted surface interpolation |
| Twenty draft strategy definitions | `quant_lab/strategies/catalog.json`, `registry.py` | Reuse; no execution eligibility |
| Ten proposal builders/analysis | `quant_lab/strategies/construction.py`, `analysis.py`, `payoff.py` | Reuse actual supported builders; distinguish 19 replay structures |
| Deterministic ranking/regimes | `quant_lab/strategies/selection.py`, `models/regime_detection/rules.py` | Reuse backend calculation |
| Portfolio/risk/default deny | `quant_lab/portfolio/management.py`, `broker.py`, `risk/engine.py` | Reuse; UI has no override |
| Synthetic persistent local accounting | `quant_lab/execution/simulation.py`, `ledger.py` | Keep separate from historical replay and broker state |
| Native package payload and disabled submit | `quant_lab/execution/native.py`, `paper.py` | No order endpoints |
| Replay/LumiBot lifecycle bridge | `quant_lab/backtests/replay.py`, `lumibot_adapter.py` | Reuse, never replace engine |
| Metrics/walk-forward/Monte Carlo | `quant_lab/backtests/metrics.py`, `validation.py` | Reuse authoritative research conventions |
| Results and export policy | `quant_lab/backtests/storage.py` | Reuse with owner-aware terminal metadata |
| Research provenance | `quant_lab/research/records.py` | Reuse metadata; notes are untrusted text |
| Framework plots, trade/indicator charts | `lumibot/tools/indicators.py:768`, `:1210` | Structured Plotly/report adapters, no core edits |
| Framework HTML/JSON metrics | `lumibot/tools/indicators.py:1885`, `lumibot/strategies/_strategy.py:3335` | Integrate QuantStats Lumi; isolate HTML |
| QuantStats Lumi | installed `quantstats-lumi==1.1.6`, declared `setup.py:85` | Reuse Apache-2.0 package, explicit periods/rf/sample policy |
| Framework broker/account lifecycle | `lumibot/brokers/`, `lumibot/data_sources/` | Existing providers are not automatically terminal-qualified |
| Agent framework | `lumibot/components/agents/`, `example_strategies/ai_*` | Present upstream; no custom research-only credential/tool policy or evidence adapter qualified |
| Existing frontend/API | `integrations/metamask/web/`, `src/server.ts` | Wallet/broker-specific TS app, unsuitable as general research terminal |
| Existing workers | `workers/lumibot-star-history/` | Cloudflare star-history worker, not a local research job queue |
| Existing server utility | `scripts/agent_eval_research_server.py` | Eval fixture service, not a production authenticated API |
| Docker/service stack | No root Dockerfile/Compose for quant_lab | Add isolated optional terminal container; no DB/cache server |
| Tests | `quant_lab/tests/` | 265 passing baseline; socket-blocked custom suite |

## Gaps and architectural conflicts

No general REST API, quantitative frontend, local research job processor, user
sessions, workspace ownership or safe artifact gateway exists. FastAPI 0.168.3,
Uvicorn 0.58.0, Plotly 7.2.0, pandas 2.3.3 and QuantStats Lumi 1.1.6 are already
installed through upstream dependencies. No Dash/Streamlit/Panel is installed.
Node 22.19.0 and npm 10.9.3 are available; no system installation is needed.

Macro release/vintage data and a custom research-only AI workflow are missing.
No live broker submission is implemented; Sprint 4 readiness is dry-run only.
American pricing, adjusted contracts, index products, real point-in-time expired
option coverage and realistic assignment remain unqualified. Phase 5 synthetic
fixtures establish invariants, not empirical profitability. Display these gaps
instead of inventing values or silently exposing all upstream providers/agents.

## Security and compatibility

Do not wrap arbitrary framework strategies, Python strings, filesystem paths or
URLs in API inputs. A durable bounded job API must dispatch a fixed set of typed
research operations. SQLite is appropriate for terminal ownership/jobs/audit,
with DuckDB retaining licensed market/research records. Each connection needs a
single owner; do not share a writable DuckDB across worker processes.

Credentials stay server-side. Authentication, CSRF, same-origin access, RBAC,
resource limits, redacted errors and isolated report serving are new boundaries.
The frontend must render existing nulls, timestamps, provenance and Greek units.
Do not label indicative data NBBO or combine demo/replay/paper accounts.

Upstream private package-fill methods and QuantStats signature changes need
qualification at the pinned SHA. The dashboard is an extension under `quant_lab/`
and an isolated frontend folder, preserving LumiBot core, README and releases.
