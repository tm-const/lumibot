# Defensive security audit and open findings

Scope is this repository's custom platform, disposable local fixtures and public
dependency advisory metadata. No unrelated external system, real brokerage or
model account was targeted. Values of suspected secrets are not printed.

## Startup and application findings

Malformed Origin settings, silent boolean fallback, mutation of unsupported
schema state and permissive existing state-directory modes were found and fixed
with regressions. Explicit credential-file loading rejects ambiguous env/file
definitions, symlinks/devices and oversized inputs. No secret is a build argument.
The empty observed-research UI also blocked its own Settings/System pages behind
the dataset requirement; this bootstrap failure is repaired and browser-tested.

Session/CSRF/ownership, typed numerical inputs, parameterized queries, escaped
source rendering, report sandboxing, JSON-only model artifacts and unconditional
broker submission denial remain existing owners. Model/AI request schemas do
not grant execution. AI prompt-injection qualification is still absent because
the specialist runtime is inactive; deterministic fixtures are not real-model
eval evidence. No shared agent prompt/runtime was modified.

## Advisory and repository scan status

pip-audit 2.10.1 was isolated from application dependencies and queried the exact
recorded package pins without dependency installation. It reported **40 advisory
entries against filelock 3.32.7**. This is not a claim of 40 independently verified
reachable vulnerabilities. Descriptions include lock-directory write/rename
preconditions and several lock families; all need source/range/exposure review.

The suggested 4.x remediation was compatibility-tested, but `pip check` found
that pinned LiteLLM 1.105.7 requires filelock <4.0. Public metadata confirms that
the maintained 1.105 branch shares that restriction, while LumiBot intentionally
pins LiteLLM below 1.106 for its MCP contract. The update was **reverted** and
dependency consistency restored. No package metadata was patched or provider
support removed to conceal the conflict. Advisory clearance remains blocked
pending a qualified upstream dependency solution or verified advisory/range
triage. A direct v4 upgrade is not an accepted mitigation.

Current mitigations restrict state/lock directories to the service identity,
run a non-root container, grant no arbitrary filesystem/model execution API,
and leave native model/auth/trading integrations inactive. The custom API does
not invoke upstream MetaMask/ChatGPT file-lock paths. These reduce exposure;
they do not establish that the vulnerable library is fixed. Do not mark the
private-deployment security gate passed on this evidence alone.

The official npm audit request failed; no JS advisory clearance is claimed.
Container OS-package scanning remains a separate qualification requirement.
Existing pip consistency checks are not security scans.

The existing public-hygiene scanner inspected current tracked text and reported
786 historical findings outside quant_lab/terminal: 450 personal-path patterns,
290 private-folder patterns, 43 local-credential-file references and three
internal-email matches. No values were printed; current custom-platform findings
were zero. This rule set does not prove the absence of all secrets. Historical
metadata findings require triage; they are not automatically classified as
exposed credentials. No Git history was rewritten and no external credentials
were rotated. Confirmed credentials, if found, require removal and owner-led
revocation/rotation without reproducing values in this public report.
