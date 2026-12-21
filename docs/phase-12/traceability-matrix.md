# Phase 1–12 requirement traceability

PASS means the named bounded contract has reproducible evidence. PARTIAL means
implemented subsets with material missing qualification. PENDING means absent
or unexecuted prerequisites. No phase assignment supplies completion proof.

| Phase / requirement family | Implementation | Tests / evidence | Documentation | Status / gap |
|---|---|---|---|---|
| 1 explicit foundation | quant_lab/config, execution/paper.py | test_foundation; strict modes, lazy imports, disabled submit | quant_platform/FOUNDATION.md, VALIDATION.md | PASS for offline contract; no current external connectivity claim |
| 2 data/registry | data/providers, models, scanner, storage; strategies/registry.py | test_market_data, test_registry | quant_platform/SPRINT_2.md, validation | PARTIAL; explicit IEX/indicative and nulls verified, broad paid/history/permissions not certified |
| 3 quantitative options | models/pricing, volatility; strategies/construction/payoff/analysis | test_quantitative; Phase 11 independent quadrature/Greek/multiplier cases | quant_platform/SPRINT_3.md; phase-11/financial-calculation-audit.md | PASS for European research and stated same-expiry prototypes; American/adjusted/real fills excluded |
| 4 portfolio/risk | risk, execution/{ledger,lifecycle,simulation,native}, portfolio | test_risk_execution incl reserves/unknown/kill/payloads | quant_platform/SPRINT_4.md | PARTIAL; synthetic/dry-run verified, no external submission qualification |
| 5 history/replay/selection | backtests, data/processing/history, regime rules, selection | test_backtests; contaminated clocks, actual LumiBot fixture parity, MC/WF seeds | quant_platform/PHASE_5.md; phase-11/backtesting-audit.md | PARTIAL; licensed representative universe and observed broker fill parity absent |
| 6 terminal/UI | terminal API and existing React app | test_terminal; component/browser workflows; responsive/theme/accessibility | phase-6 reports; phase-10 runbooks | PASS for implemented offline workflows, not every requested dashboard/product |
| 7 forward/paper | terminal/testing.py; GET-only account facade; denied submission | test_testing_sessions, risk/lifecycle fixtures; execution 403 | phase-7/implementation-report.md | PARTIAL; retained replay exists, genuine continuous forward and external paper lifecycle missing |
| 8 native AI research | inactive role contracts, evidence/hypotheses, reservation ledger | test_research_foundation; manual browser workflow; preflight blocked | phase-8/implementation-report.md | PARTIAL; real specialists/supervision/inference quality not implemented or evaluated |
| 9 classical ML/stats/allocation | research modules, forecasting/classical | test_research_quantitative/discovery/quantitative_terminal | phase-9 reports; phase-11/model-validation.md | PARTIAL; one-split synthetic foundation, no nested/market/forward certification |
| 10 operations/deployment | migrations/jobs; operations; Docker/Compose; scoped CI | 340-test Mac/Linux baseline; crash/restore/short-soak receipts | phase-10/implementation-report.md and qualification receipt | PARTIAL; source-bound local evidence, advisory/hosted/long-soak/host-loss gaps |
| 11 independent validation | financial audit regressions and absolute-clock repair | 372-test Phase 11B run; 32 new numerical/DST/source cases | phase-11 review/matrix/audits/register | PARTIAL; A/B complete, C–F strategy/shadow/forward/paper/release prerequisites not completed |
| 12 integration/release | separate 1.0.0rc1 metadata, wheel/image preparation, final review | Candidate-specific reruns recorded in certification receipt | phase-12 documentation; custom CHANGELOG | PARTIAL; stable certification blocked; no publication |

The full category matrix remains in `phase-11/platform-verification-matrix.md`.
Financial PASS rows describe formula/contract correctness within declared
assumptions, never statistical adequacy, profitable strategies, research approval
or execution eligibility. All external acceptance remains separately identified.
