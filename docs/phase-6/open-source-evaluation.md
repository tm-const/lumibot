# Phase 6A open-source evaluation

Exact inspected commits, source URLs, API-reported maintenance timestamps and
archive flags are in [upstream-evaluation.json](upstream-evaluation.json).
These are evaluation snapshots, not upgrades of the qualified LumiBot checkout.
Commit activity is evidence of maintenance, not a security certification. No
candidate's complete codebase has been independently security-audited here.

| Candidate | License/source and integration | Decision / relative effort |
| --- | --- | --- |
| LumiBot | Local pinned GPL-3.0 framework; lifecycle, providers, Plotly, reports | Reuse; no new engine |
| QuantStats Lumi | Installed 1.1.6, Apache-2.0; Python stats/HTML, upstream fork | Select over parallel QuantStats; small adapter |
| QuantStats | Apache-2.0; overlapping Python reporting | Evaluate only; duplicate metric/report owner |
| VectorBT | Inspected LICENSE.md adds Commons Clause non-selling condition | Reject; not unrestricted open-source reuse and no engine gap |
| OpenBB | Original URL redirects to openbq-org/OpenBB; pinned LICENSE Apache-2.0, Python data platform | Not a ready equivalent of its hosted Workspace frontend; extra providers/services not required |
| Freqtrade UI | Full Vue frontend, GPL-3.0; tightly coupled Freqtrade endpoints/trading lifecycle | Broad API/model rewrite; no options/risk fit without substantial adapters |
| Hummingbot Dashboard | Apache-2.0 Streamlit frontend; Hummingbot API/control coupling | Adopting its exchange/controller architecture adds integration and dependency overhead; options workflows missing |
| React/TypeScript/Vite | MIT/Apache-2.0; actual source, browser components, explicit API boundary | Select small original presentation layer, strict TS and incremental page loading |
| Plotly Dash | MIT, Python interoperability and finance plots | Good prototype alternative; callback application would still require auth/job/workspace integration and custom dense UI |
| Streamlit | Apache-2.0, quick Python prototypes | Rerun/session lifecycle and dense editable tables less suited to independent typed API/persistent jobs |
| Panel | BSD-3-Clause, Python/Bokeh integration | Strong scientific alternative; another visualization/server stack beyond installed Plotly/FastAPI |
| Lightweight Charts | Apache-2.0 plus NOTICE/attribution requirements; good candles | Another chart library needed for surfaces/heatmaps; defer |
| Plotly.js | MIT, candles, heatmaps, distributions, 3D; Python JSON interoperability | Select strict bundle, lazy loaded; preserve notices and measure payload |
| Apache ECharts | Apache-2.0; fast tables/charts, 3D needs extension | Viable but duplicates installed Plotly figure/report contract |
| Grafana | AGPL-3.0 with additional distribution/service obligations | Defer: local health/job polling does not justify another service |
| Prometheus | Apache-2.0 operational metrics | Defer: current single-host monitoring needs do not justify scrape infrastructure |

React requires more initial presentation work than Streamlit, but avoids adapting
a trading-control backend and keeps API ownership/auth separate. We reuse all
financial services and chart rendering. TanStack Query provides deduplication and
polling; TanStack Table provides controlled server pagination. Tailwind provides
styling and semantic reusable components provide keyboard/accessibility behavior.
No proprietary BotSpot assets or hosted frontend are copied.

Only the selected stack is installed. Exact selected package versions and
transitive integrity hashes will be in the frontend lockfile; installed Python
versions are frozen in requirements-quant.lock.txt. Test tooling is development
only. Node engine compatibility and dependency advisories are checked before
qualification. Registry metadata alone does not establish absence of vulnerabilities.

Effort estimates are engineering judgments, not measurements: reusing pricing,
replay/risk, validation and reports avoids reimplementing roughly 4–8 engineer
weeks; adapting a trading-specific dashboard could add 2–4 weeks of API/schema
replacement. Assumes one developer, existing tested services and research scope;
no time-saved claim is based on an executed alternative implementation.
