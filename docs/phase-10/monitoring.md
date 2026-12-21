# Private monitoring and incident response

System health extends the existing terminal; no second dashboard or public
metrics port is introduced. `/api/v1/system/ready` exposes only runtime readiness
as a boolean and 200/503. It checks schema availability, disk headroom and a fresh
worker heartbeat when the worker is requested. Existing health requests are also
audited; a database outage therefore returns 503 even from that endpoint.
Runtime readiness is distinct from passing deployment qualification gates.

Administrator-only `/api/v1/ops/status` reports bounded request counters,
500-sample latency history, timeouts/rate limits, process RSS/CPU time/threads,
disk/database sizes, SQLite quick integrity check, queue states, worker heartbeat,
retained dataset count, backup inventory and explicit readiness blockers.
Counters reset on process restart and cover this process only. CPU time is not a
host utilization percentage, and host disk usage is not volume-exclusive usage.
Provider/model/paper states remain unavailable/disabled rather than fabricated
healthy connections. Existing research-budget and paper-ledger owners retain
financial and model usage accounting; inactive integrations produce no invented
latency, token or brokerage metrics.

The CLI owns one worker. It maintains operational retention and optional backups
at most once per minute, even without an open browser. Admin snapshots evaluate
local disk, worker, database, memory and queue-capacity alerts. Alerts are fixed
server categories, deduplicated per code for fifteen minutes, retained with audit
history and visible only to administrators. Backup/restore verification failures
also alert. No external notification is sent. A stopped process cannot deliver
its own failure alert: a private external supervisor must poll readiness and
watch container restarts. Provider, real-paper and model alerts need the missing
qualified integrations before continuous operations can be accepted.

The System page pauses/resumes research admission persistently. Pause blocks new
jobs and their scheduled admission; it does not interrupt an already running
study. Cancel that study through its existing job control. Broker submission
remains unconditionally denied, including after a restart, pause/resume or restore.

Structured JSON request logs include controlled route names, request IDs,
environment, status and measured latency. They exclude raw URLs, query strings,
bodies, credentials, prompts, documents and exception text. Files rotate at the
configured size (default 5 MiB), retaining three older files, all 0600 in 0700
state. File errors do not dump raw records through logging's stderr fallback;
the status page reports the local log failure. API audit records remain in SQLite
with bounded time retention (default 30 days), as do alerts and schedule receipts.
Audit failure returns a sanitized 503. This does not roll back an already committed
operation; reconcile its identifier before retrying. Do not export raw private
state/logs as public incident evidence.

For an incident: pause research admission; cancel abusive/stuck studies; retain
request/job IDs and sanitized status; check disk, worker heartbeat, backups and
container restarts; keep failed state intact. For suspected credentials, revoke/
rotate through the owner secret manager, restart with new values and verify old
sessions fail. Do not print tokens or automatically rotate remote accounts.
For a database/artifact failure, stop the application and follow
[isolated recovery](backup-recovery.md). An incompatible deployment rolls back
using its matching image and a verified compatible snapshot, never an in-place
schema downgrade. Escalate unknown broker outcomes to manual reconciliation;
research results and AI outputs cannot authorize account operations.
