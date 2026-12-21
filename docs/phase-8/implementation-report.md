# Phase 8 offline foundation checkpoint

Phase 8A audit is complete. Phase 8B has a tested **offline foundation**, not a
completed multi-agent research system. The user is connecting the required
LumiBot Login with ChatGPT profile; the latest no-inference preflight still
requests that setup. No new specialist prompts, provider calls or shared native
runtime edits were made. Model execution remains disabled.

## Delivered and reused

| Layer | Implementation | Status |
|---|---|---|
| Agent contracts | quant_lab/agents/research_models.py | Sixteen inactive role contracts; typed outputs/claims and independent risk-review contract |
| Evidence/knowledge | quant_lab/research/evidence.py | Owned versioned summaries, FTS5, historical/current cutoffs, explicit estimates, licensing/retention, nonrenewable identities |
| Hypotheses | Same evidence service | Revisions, preserved unsuccessful records, reference validation and dynamic source invalidation; no self-declared validation |
| Budget foundation | quant_lab/agents/research_budget.py | Atomic append-only run/day reservations, durable idempotency, unknown usage retention, normalized cached/reasoning counts |
| API | quant_lab/terminal/research_ai.py | Existing authenticated/authorized FastAPI and SQLite reused; no arbitrary tool/model endpoint |
| Workspace | terminal/src/pages/AIResearch.tsx | Existing AI Research route extended for manual evidence/hypotheses, provenance, licensing, cutoff and expiry |
| Native inference | Existing LumiBot AgentManager/runtime | Audited and selected; adapter, models, prompts and real eval qualification pending |
| Quantitative authority | Existing Phase 3–5 services | Remain authoritative; no replacement pricing/backtesting/risk engine |
| Execution | Existing denied submission boundary | AI cannot approve/submit orders; Phase 7 paper integration is incomplete |

Evidence summaries are provided/untrusted, not independently verified facts.
Known future documents and unavailable versions cannot enter historical research.
Undated historical sources may carry an explicit justified availability estimate,
which remains visibly labeled. Current documents do not inherit backtest
publication restrictions. No automatic economic/news provider or semantic source
verification is claimed. Source removal/expiry invalidates hypothesis references
without rewriting unsuccessful history.

Budget receipts in tests are synthetic bookkeeping fixtures. No actual provider
usage, billing, token credits, model quality improvement or live inference timing
was measured. The reservation ledger is not yet wired into native model requests;
per-agent/tool/round/time controls require the qualified orchestration adapter.

## API inventory

All endpoints use existing session/role/ownership protections; unsafe methods need
Origin and CSRF. Viewer cannot write; admin's wider local evidence access is explicit.

- GET /api/v1/ai-research/status
- GET /api/v1/ai-research/budget
- GET/POST /api/v1/evidence
- GET/DELETE /api/v1/evidence/{id}
- GET /api/v1/evidence/{id}/export — explicit licensed_summary only
- GET/POST /api/v1/hypotheses

There is no agent-enable, arbitrary-tool, broker or model-execution endpoint.

## Validation and artifacts

The full custom suite passed 291 tests. Nine frontend component tests, production
TypeScript/Vite build, Ruff lint/format and pip consistency checks pass. All seven
browser workflows passed with seven expected, zero unexpected, zero skipped and
zero flaky results in 96.49 seconds. Each workflow now uses an independent server
and private synthetic database at the unchanged production request limit, avoiding
cross-workflow rate-window/preference contamination.

Browser coverage includes a complete evidence/hypothesis workflow, source markup
escaping, changing historical cutoff, licensed export, DELETE/CSRF and expiry of
selected source text, plus all prior research/scanner/report/replay/accessibility
workflows. The production API limit was not weakened. A subsequent screenshot
recapture reran the evidence workflow successfully.

The real browser image was visually inspected at local ignored
artifacts/phase8/screenshots/research-workspace.png. The combined receipt is
artifacts/phase8/playwright-combined.json. These are deterministic synthetic
plumbing artifacts, not AI research results. Local app startup remains in
../phase-6/development.md; choose AI Research. Model/broker credentials are
unnecessary for the delivered manual workspace.

## Remaining work and authority

See known-limitations.md. Native specialist prompts, supervisor/DAG orchestration,
provider model/privacy/capability validation, real evals, research scheduling,
retrieval providers, candidate hydration, native cache binding and
single-agent/team quality comparisons are not implemented or qualified.
Phase 9 is not started. Native agent tools/prompts/skills/runtime and upstream
README/core are unchanged. No real broker order, paid inference, remote push or
release occurred. The paper trading root remains https://paper-api.alpaca.markets/v2.

The repository's AGENTS.md and agent_eval_cases/HOW_TO_WRITE_EVALS.md require real
model evaluations for prompts. Once the profile is connected, run the existing
subscription-only preflight and bounded scoped evals before introducing specialist
prompts. This checkpoint does not claim to satisfy the full Phase 8 completion
criteria.
