# Deployment candidate

Historical Phase 6 candidate notes follow. Current qualified local containers,
mounted credentials, schema 2 and recovery procedures are documented in
[Phase 10 local development](../phase-10/local-development.md),
[private deployment](../phase-10/server-deployment.md) and
[backup/recovery](../phase-10/backup-recovery.md). Use those current commands;
the earlier env-token Compose example below is superseded. No external deployment
or continuous paper acceptance is implied.

The tested startup path is [local development](development.md). Docker files are
a candidate, **not a qualified image**. Docker Desktop 29.9.3 was found outside
PATH and started; Compose 5.7.0 configuration validation passed. A Linux ARM64
build installed the Python dependencies, then failed because setup had already
created `/state`. Initialization now uses `mkdir -p` and recursive ownership,
with dependency installation in a separate cacheable layer. A corrected rebuild
could not start because the daemon socket became unavailable. Image export,
runtime startup and container health remain unverified. No container was deployed.
Do not publish this candidate until those checks pass. Linux dependencies resolve
from the pinned checkout and terminal extras; the macOS freeze is not a Linux lock.
Pin reviewed base-image digests and record the resolved Linux environment before
distribution. Preserve GPL corresponding source and dependency notices.

With a deliberately configured server-only `QUANT_TERMINAL_ADMIN_TOKEN`, run:

```sh
docker compose --env-file /dev/null -f terminal/compose.yaml config --quiet
docker compose --env-file /dev/null -f terminal/compose.yaml up --build
```

The demo maps only loopback port 8765, runs as a non-root user, drops capabilities,
uses a read-only root, and stores private SQLite/DuckDB state in a named volume.
No broker key is supplied. The separate observed-research environment needs a
different state volume and CLI without `--demo`. Never expose this local identity
model to public adversarial tenants. HTTPS origin/Secure-cookie enforcement remains
required for nonlocal use; review reverse proxy trust explicitly.

Schema version 1 creates additive tables on startup. Unsupported versions fail;
there is no destructive automatic migration. Stop the server, back up the private
volume according to retention policy, and test a copy before upgrades. Restore
matching source/dependencies/database together. Do not reset or delete live state
to repair an unknown execution outcome. Historical datasets are immutable and
expired identities cannot silently renew their retention.

Health is `/api/v1/system/health`; detailed health requires authentication. If
startup fails, inspect local server diagnostics without copying credentials.
Worker restarts interrupt in-flight research jobs and pause controlled replay.
