# Research boundaries

Reuse terminal sessions, roles, ownership, strict Origin/CSRF, bounded bodies, API
rate limits, private storage and audit metadata. DELETE without a JSON body now
still carries CSRF in the typed client. Search text is parameterized and quoted.
User summaries render as escaped text; markup is never inserted as trusted HTML.
Source URLs are data, not SSRF fetch inputs. No execution tool endpoint is added.

All planned role contracts disable trading and arbitrary tool names. Native
allow_trading=False alone is insufficient: model activation also needs fixed
service handlers, actor ownership, actual provider budgets and explicit MCP
exposure review. Hosted MCP auto-configuration in the existing manager is an audit
item for the future isolated adapter; shared runtime is unchanged.

The current evidence/ledger tests do not establish real-model prompt-injection
resistance. Real prompt/runtime evaluations are required by AGENTS.md and
agent_eval_cases/HOW_TO_WRITE_EVALS.md before specialist prompt changes. The
subscription-only preflight failed at Login with ChatGPT setup, without inference.
No API-funded fallback, broker request, private reasoning display or remote publish
was used. Do not treat draft hypotheses, manual source labels or schemas as risk
approval. External paper submission is still disabled under Phase 7.
