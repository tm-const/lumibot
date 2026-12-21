# Defect and release-prerequisite register

Phase 11A initial register. Severity is impact/prioritization within the intended
scope, not an invented CVSS score or evidence of external exploitability.
Statuses distinguish fixed defects, missing prerequisites and untested behavior.
No test is disabled or assertion weakened to clear a row.

| ID / severity | Description / reproduction | Expected vs actual | Remediation / regression evidence | Status |
|---|---|---|---|---|
| SEC-001 High | Run isolated pip-audit on exact Linux/Python lock; filelock 3.32.7 returns advisory entries | Consistent dependency set with reviewed advisories vs unresolved ranges/exposure; v4 trial conflicts with LiteLLM <4 | Qualified upstream constraint solution or source/range/exposure triage; pip check alone is insufficient | Open; private release blocker |
| SEC-002 High | Run npm lock audit and installed Docker Scout | Initial npm service failure / Scout login refusal; hosted npm lock audit now reports zero vulnerabilities | Hosted run 50907453973 passed the JavaScript scan; container scan still needs qualified evidence; no automatic login or image push | Partially verified; container scan blocked |
| RET-001 High | Expire a generated report and read its HTML artifact | Source expiry must deny/remove HTML; artifact previously survived job cleanup | test_expired_report_html_is_denied_then_physically_removed_before_backup | Fixed Phase 10 recovery checkpoint |
| RET-002 High | Snapshot legacy raw jobs with no job_retention row | No inferred license renewal; previously snapshot could include unaudited raw research | test_backup_refuses_legacy_job_payload_without_retention_authority; operator legacy cleanup required | Fixed fail-closed policy; existing state review pending |
| API-001 Medium | Configure a one-second deadline; use controlled slow handler | Correlated deadline vs configured timeout previously unused | test_request_deadline_returns_correlated_safe_error | Fixed |
| API-002 Medium | Invalid JSON extra property contains a sensitive marker | No raw marker in error vs validation location echo | test_validation_does_not_echo_untrusted_field_names | Fixed |
| DB-001 High | Start with unsupported schema or remove initialized DB | No mutation/replacement state vs old initialization-before-validation | test_unknown_schema_is_not_modified_on_startup; test_audit_storage_loss_fails_closed_without_recreating_database | Fixed |
| OPS-001 High | Competing worker opens same state | One owner; prior implementation could interrupt active work | test_exclusive_worker_start_cannot_interrupt_active_owner | Fixed |
| PAPER-001 High | Attempt actual paper workflow through terminal | Verified identity/approved lifecycle/reconciliation expected; current transport intentionally rejects all writes | Preserve denial; implement/qualify missing approval/account/lifecycle under existing controls before accepting any external testing | Blocked prerequisite; no paper acceptance claimed |
| FORWARD-001 High | Request a genuinely newly arriving-data shadow/forward program | Frozen configuration, observed receipt clocks, hypothetical fill model and independent risk expected; only retained-event replay currently exists | Qualify data ingestion and eligible strategy first; no retrospective replay relabeled forward | Blocked prerequisite |
| AI-001 High | Request specialist/team quality evaluation | Subscription-only real-model transcripts expected; inactive contracts/manual evidence are insufficient | Connected approved profile, preflight, real scoped/full eval receipts; no paid fallback or prompt edits before gate | Blocked prerequisite |
| DATA-001 High | Qualify broad expired-options/PIT empirical strategy | Licensed representative universe/availability/fills expected; synthetic corpus is insufficient | Operator-approved licensed inputs and independent empirical protocol | Blocked prerequisite |
| OPS-002 Medium | Claim sustained uptime, host-loss or off-host restore | Measured long drills expected; 60-second soak/fixture restore are insufficient | Run planned sustained/host-loss acceptance; preserve actual duration and fail history | Not tested |
| CI-001 Medium | Inspect hosted release checks | Hosted source-bound green checks expected; first hosted run has a failed Python advisory job | Run 50907453973 on 98dc765e1: Python audit reports 40 advisories in one package; JavaScript audit passes; offline qualification still in progress at receipt time; see github-qualification.md | Hosted attempted; blocked by advisory findings; remaining qualification pending |
| ML-001 Medium | Promote one-split small synthetic model | Independent robustness/holdout/risk/forward evidence expected; checksums and fit metrics alone insufficient | Preserve draft status, add predefined criteria and independent evidence | Open qualification gap |
| SECRET-001 Medium | Run historical repository metadata hygiene scan | Reviewed public hygiene expected; 786 historical metadata matches remain outside custom code | Owner triage; report only paths/categories; no history rewrite or automatic rotation | Open historical debt |

New reproducible calculation defects found during Phase 11 will be added with
hand/reference expectations, exact regression names and separate resolution
receipts. Missing prerequisites cannot be closed by aggregate scores, UI labels
or passing unrelated nearby unit tests.

Phase 11B reproduced additional clock defects with independent red fixtures:

| ID / severity | Reproduction / actual failure | Repair and evidence | Status |
|---|---|---|---|
| TIME-001 High | Repeated-hour Python events bypass earlier PIT cutoffs and can collide in revision keys | Absolute-instant view/validation/key ordering; repeated-hour history regression | Fixed; complete 372-test suite passed |
| TIME-002 High | Thirty-second assessment deadline lasts 3,630 elapsed seconds across fold | UTC assessment/deadline clock; test_risk_approval_ttl_is_absolute_even_when_clock_crosses_dst_fold | Focused fix passed; no external execution occurred |
| TIME-003 Medium | Option tenor 48 vs 47/49 elapsed hours; CAGR uses wall rather than elapsed interval | Shared aware elapsed-time helper, spring/fall and hand CAGR cases | Focused fix passed |
| TIME-004 Medium | Quote freshness, initial scanner cutoff and volatility ordering/availability ignore repeated hour | Absolute quote/cutoff/volatility comparisons; corrected old-scanner replay proves regression | Focused fix passed |
| REPRO-001 Medium | Newly shared clock dependency could change results without changing existing implementation IDs | Include helper source in backtest/feature/ML/worker identities, with four source-mutation regressions | Fixed; complete 372-test suite passed |
