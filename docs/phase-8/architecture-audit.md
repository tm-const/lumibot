# Phase 8A — native research infrastructure audit

The two supplied Phase 8 prompts are identical. Development stays on quant-platform.
Phase 7 is partial: offline research/replay is qualified, external paper submission
is disabled, equity order/risk/lifecycle and actual account acceptance are missing.
No Phase 8 component may invent an existing approved paper handoff.

## Existing sources and reuse

| Capability | Existing owner | Audit finding |
|---|---|---|
| Registration | lumibot/components/agents/manager.py: AgentManager.create | Native named handles, custom tools/runtime, typed output schemas |
| Independent/parallel runs | AgentManager.run_together/run_batch | Existing concurrency and shared-state tool locking; reuse rather than add an orchestration framework |
| Providers | runtime.py, model configuration modules | Existing provider integrations; native model/capability discovery needed before selection |
| Structured output | structured_output.py, schemas.py | Native parsed/parse_error and AgentRunResult metadata; no free-text-only financial authority |
| Trace/usage | AgentRunResult, manager observability | Tool events, model, timings, usage/cache metadata; persistent per-run/day reservation is an extension requirement |
| Replay/cache | replay_cache.py, manager tool cache | Existing native cache identity and recorded replay; application scope/evidence/permissions must also bind research records |
| Permission controls | AgentHandle._filter_tools_for_permissions | Defaults allow trading; extensions must explicitly set allow_trading=False and enforce service permissions |
| MCP | schemas.MCPServer, manager remote bindings | Explicit exposure lists, but manager can add hosted research MCP from environment; audit/disable automatic additions in the isolated application boundary before provider activation |
| Example | ai_researcher_trader.py | Native researcher/trader handoff; its trading-enabled agent and paid-provider example are not a research-terminal default |
| Calculation/data | quant_lab models/data/backtests/risk/portfolio | Deterministic source of truth; draft registry and no-execution rules remain |
| Knowledge | quant_lab/research/records.py, research.schema.json | Phase 2 provenance/evidence conventions; extend with aware availability/version and ownership/retention |
| API/persistence/UI | quant_lab/terminal, terminal/src | Reuse authenticated FastAPI, private SQLite, bounded jobs and existing AI route |

Agent handles alone do not establish safe arbitrary tools: metadata is insufficient
if a custom callable or remote MCP endpoint performs hidden mutations. Application
tools must resolve to fixed authorized service operations, with actor ownership,
typed inputs, temporal cutoffs and no broker writes or unrestricted execution.

## Mandatory qualification gate

AGENTS.md requires real evaluations for agent prompt/runtime changes.
agent_eval_cases/HOW_TO_WRITE_EVALS.md says: "No Unverified Skill, Prompt, or Runtime Edits".
Its subscription-only preflight was invoked without inference. It failed with
an authentication/setup issue requesting Login with ChatGPT. No provider API
fallback, inference spend or new prompt text was introduced. Existing native
runtime, prompts, tool descriptions and skills remain unchanged.

New specialist prompts/model execution remain pending a connected approved profile
and scoped real evals. Deterministic schemas, evidence ownership/availability,
retention and read-only service foundations can be developed independently.
Mocks never substitute for factual-quality or prompt-injection real-model proof.

## Boundaries and limitations

No validated macro release/vintage source, configured research model/cost policy,
full provider-catalog qualification or external paper acceptance currently exists.
Do not turn a navigation route into a claim that those capabilities work.
Historical undated sources may use explicitly justified availability estimates
before the cutoff; known future publication is still excluded. Current research
must not inherit backtest-only publication-date restrictions.

The native [team documentation](https://lumibot.lumiwealth.com/agents_flows.html)
was reviewed alongside installed source. No live trading, additional brokerage,
agent self-approval, shared upstream prompt edit, paid inference or Phase 9 work
is enabled. Docker Linux dependency installation succeeded but final image
qualification is pending after a directory-initialization fix and daemon interruption.
