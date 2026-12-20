# Agent framework decision

Select the installed LumiBot AgentManager/AgentHandle and native provider runtime.
The installed public API already supports named roles, parallel runs, custom
tools, structured output, replay, trace events and usage. Use ordinary bounded
Python task dependencies around those interfaces. No new agent framework is needed.

LangGraph, OpenAI Agents SDK, Microsoft agent frameworks, PydanticAI and CrewAI
are optional alternatives, not selected integrations. They would add another
state/tool/provider lifecycle without resolving a demonstrated native capability
gap. Some exist as upstream transitive dependencies; their presence does not
authorize using them or claim a product/license/security evaluation. No additional
framework was installed or copied.

Extend existing application persistence for evidence/version ownership, explicit
retention, hypotheses, scoped cache manifests and budget reservations. Keep model
inference inside the native runtime; deterministic financial calculations stay in
their current owners. Native trading defaults and hosted MCP auto-configuration
require deliberate isolation in the application adapter.

No new prompt/runtime or agent-tool description is changed before required real
evals. The initial delivered foundation is deterministic and model execution is
disabled until profile, model capabilities, privacy, budget, tool permissions and
qualification are explicitly established. Phase 7's missing execution pipeline
remains missing, so research handoff can only create draft evaluation candidates.

No framework effort-saved or model quality/cost claim is inferred from mocks.
