# Terminal security model

Local/restricted same-origin research service. CLI binds 127.0.0.1 by default.
A remotely accessible configured origin requires HTTPS and Secure cookies.
Reverse proxies must be configured deliberately; forwarded headers are not trusted.
No CORS wildcard is enabled. Deployment is for trusted local researchers, not a
qualified public multi-tenant brokerage service.

Distinct access tokens (minimum 32 characters) are server-only environment inputs
or an interactive no-echo prompt. Do not put them in URLs, shell arguments,
frontend environment files, logs or tracked configs. Login compares through the
standard constant-time library API and exchanges a token for a random HttpOnly,
SameSite=Strict session. Cookie digests, explicit expiry and CSRF state live in
ignored private SQLite state; logout revokes the session. Auth tokens are never
stored in browser localStorage. Roles are admin/researcher/viewer. Ownership is
checked on jobs, results, notes and artifacts; admin's wider local access is explicit.

Unsafe methods require the exact origin and per-session CSRF header. Viewer
cannot mutate research state. Inputs are bounded Pydantic models. Validation
errors drop input values and contexts. Request IDs are generated server-side;
audit rows record operation, principal, resource class, status and time, not bodies
or credentials. SQL uses parameters, and no filesystem/URL/shell/Python import
input is exposed. Metadata-only health is public; detailed OpenAPI and health need
a session. Rate limits apply to login and API clients; body/job/grid/queue/time
limits constrain workloads. Single process worker concurrency is deliberate.

No execution endpoint can submit orders; execution/* denies requests server-side.
Existing RiskEngine and paper defaults remain authoritative. AI and macro features
are capability disclosures until their prerequisite data/policies are qualified.
No AI inference provider is automatically contacted.

HTML reports come only from owned typed reporting jobs. Artifact IDs are opaque,
not paths; responses have a restrictive sandbox/default-none CSP. The UI iframe
adds its own sandbox without scripts/same-origin permissions. Notes and externally
sourced content render as text, never trusted HTML. Application CSP excludes
unsafe-eval; Plotly strict distribution is selected. Same-origin scripts only,
no CDN fonts or chart dependencies. Preserve inherited SVG/HTML attribution;
report isolation does not turn arbitrary uploaded scripts into trusted content.

Licensed data retention/export is separate from software authorization. Retained
datasets are checked before use; local-only backtest reports cannot export.
Do not place secrets in free-text notes or provider metadata. Database/export
paths stay ignored and private. Back up encrypted private storage according to
operator policy; no encryption-at-rest or enterprise identity service is claimed.

See testing.md for concrete negative controls, dependency advisories and browser
checks. Public hosting, password recovery/MFA, distributed rate limiting, enterprise
SSO and adversarial multi-tenancy require a separate security review.
