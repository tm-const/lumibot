# Research terminal checkpoint

Phase 6 has a functioning authenticated research terminal, not full production
qualification. Audits, pinned OSS evaluation/licensing, the FastAPI API and React
terminal are checkpointed. Existing LumiBot/Phase 3–5 pricing, replay, scanner,
risk and reporting are reused; no replacement financial engine was introduced.

Implemented: 15 original routes, dark/light responsive layout, retained-data market
charts, filtered option chains, explicit-assumption comparisons, ten proposal
builders, backend payoff/Greeks/scenarios, risk-gated ranking, job controls,
backtesting, walk-forward/Monte Carlo visualization, QuantStats HTML isolation,
portfolio/risk views, research persistence/exports and restored polling preferences.
Phase 7 extends the same app with controlled replay. Macro vintage data and AI
provider/tool/cost qualification remain absent and are disclosed in the interface.

Latest custom suite: 283 passed; nine frontend component tests; five expanded
browser workflows passed, plus preference persistence separately. Strict build,
Ruff and pip consistency checks pass. Browser screenshots were captured and
visually inspected under ignored artifacts/phase6/screenshots: overview-dark.png,
overview-light.png, overview-tablet.png and overview-mobile.png. Regenerate using
the documented browser runner; these local artifacts are not bundled market data.

Architecture, source inventory, dependency selection and licenses: see
architecture-audit.md, open-source-evaluation.md, architecture-decision.md,
third-party-licenses.md and dashboard-architecture.md. API and workflow commands:
api-reference.md, api-additions.md and development.md. Deployment/testing/security/
performance limitations are recorded in their corresponding documents and
known-limitations.md. Docker is a candidate only; Compose validation passed and
the attempted image build exposed a state-directory setup issue. That fix still
needs image/startup qualification after the daemon becomes available again.
Advisory scans did not complete: the mirror lacks audit support and the official
request failed; pip-audit is absent. Do not interpret pip check as a security scan.

Reuse avoided implementing a pricing model, backtester, risk engine, chart renderer,
table/query framework and report renderer. No time-tracking evidence exists for
an hours-saved estimate. Source/attribution obligations and licensed data retention
remain separate. No real order, paid data request, remote push, upstream release,
core README or agent-runtime change was made.
