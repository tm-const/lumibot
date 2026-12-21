# Explicit configuration and credentials

The terminal loads process variables or explicitly selected secret files only;
it never searches for dotenv files. TerminalConfig is immutable and validates
origins, distinct role credentials and resource limits before starting. Public
errors do not echo values or private file locations.

Each of `QUANT_TERMINAL_ADMIN_TOKEN`, `QUANT_TERMINAL_RESEARCHER_TOKEN` and
`QUANT_TERMINAL_VIEWER_TOKEN` accepts a mutually exclusive `_FILE` variant for
runtime-mounted credentials. Files must be regular, bounded UTF-8 files; symlinks,
devices and ambiguous environment/file definitions are rejected. Keep operator
source files private and grant them only to the intended container. Never place
credentials in image build arguments, Git, reports, URLs or frontend assets.
Noninteractive startup fails rather than waiting for a credential prompt.

| Variable | Default / supported constraint |
|---|---|
| QUANT_TERMINAL_ORIGIN | CLI loopback origin; canonical scheme/host/port only |
| QUANT_TERMINAL_SECURE_COOKIE | false for local HTTP; nonlocal origin requires HTTPS and true |
| QUANT_TERMINAL_WORKER_ENABLED | true; one bounded research subprocess |
| QUANT_TERMINAL_SESSION_SECONDS | 7200; 60–86400 |
| QUANT_TERMINAL_REQUESTS_PER_MINUTE | 180; 10–10000 |
| QUANT_TERMINAL_MAXIMUM_BODY_BYTES | 4000000; 1000–20000000 |
| QUANT_TERMINAL_REQUEST_TIMEOUT_SECONDS | 30; 1–300 |
| QUANT_TERMINAL_JOB_TIMEOUT_SECONDS | 120; 5–1200 |
| QUANT_TERMINAL_MAXIMUM_QUEUED_JOBS | 8 locally; container preset 4; allowed 1–32 |

Boolean variables require exactly true/false, case-insensitive. Origins reject
userinfo, query, fragments and non-origin paths; harmless case/default-port/
trailing-slash differences are canonicalized to browser Origin form. Role
credentials are distinct 32–512-character values. Rotating any role credential
invalidates existing sessions via the existing authentication revision binding.

Execution settings are validated using the existing Settings owner. Live mode,
contradictory paper switches and requested external submission fail startup.
No terminal environment can enable paper submission. Provider credentials remain
server-side and are not required for offline demonstration or tests.

Server paths, profiles, private access and all later operational settings are
documented in the corresponding runbooks. An untrusted document, model artifact
or AI output cannot set these operational controls.

`QUANT_TERMINAL_MAXIMUM_HTTP_CONCURRENCY` defaults to 32 (allowed 4–128).
The CLI applies it to Uvicorn connection/task admission and the listen backlog,
with a five-second keepalive timeout. HTTP deadlines cover incoming bodies and
response creation. A timeout cannot roll back an already committed synchronous
operation: reconcile state and use the original idempotency key on retry.

| Operational variable | Default / bounds |
|---|---|
| QUANT_TERMINAL_LOG_MAXIMUM_MB | 5 MiB; 1–20, plus three rotated files |
| QUANT_TERMINAL_AUDIT_RETENTION_DAYS | 30; 1–365; audit, alerts and schedule receipts |
| QUANT_TERMINAL_MINIMUM_FREE_DISK_MB | 256; 16–100000; readiness/alert threshold |
| QUANT_TERMINAL_MEMORY_ALERT_MB | 1536; 64–100000; process RSS alert threshold |
| QUANT_TERMINAL_BACKUP_KEY or _FILE | absent; independent valid Fernet key, server-only |
| QUANT_TERMINAL_BACKUP_INTERVAL_HOURS | 0/off; 0–168, positive requires key and worker |
| QUANT_TERMINAL_BACKUP_RETENTION_HOURS | 24; 1–168, clipped to source expiry |
| QUANT_TERMINAL_BACKUP_MAXIMUM_MB | 64; 8–256; combined plaintext envelope |

Backup work is serialized, with at most eight retained archives. These are
application limits, not license permissions or host-level quotas. See the
[monitoring](monitoring.md) and [recovery](backup-recovery.md) runbooks.
