# Prompt and replay boundaries

No new specialist prompts or prompt cache are installed before real evaluation.
Reuse native AgentReplayCache and provider-reported prefix caching when qualified;
application evidence/permission/owner scopes must bind the relevant native payload.
Research-only replay must never replay trading side effects.

Keep provider prefix reuse, retained market data, tool results, full research
outputs and exact recorded replay distinct. A future cache manifest must include
owner, agent/prompt/model versions, tool permissions, input, as-of cutoff, source
versions and dataset identity. Source expiry/removal and permissions invalidate
reuse. New model execution is never promised to be bit-identical to recorded replay.
Only the evidence query cache's cutoff/retention behavior is implemented here.
