# Encrypted backup and isolated recovery

The terminal uses existing SQLite/DuckDB owners and the established
`cryptography.Fernet` implementation. The independent encryption key must be
provided through `QUANT_TERMINAL_BACKUP_KEY` or its explicit `_FILE` variant,
never as a command argument, build argument, URL or frontend value. Keep keys in
a separate operator secret manager, with an independently controlled recovery
copy. Losing the key loses access to encrypted archives. Rotating the app login
credential invalidates sessions but does not change the backup encryption key.
To rotate backup keys, keep the previous key through its archive expiry, verify
a new snapshot with the new key and remove old keys only after their archives
are no longer needed and have expired. Do not rewrite existing archives in place.

The authenticated administrator can create snapshots from System health and
verify a selected snapshot by `POST /api/v1/ops/backups/<id>/verify` with the
normal session and CSRF controls. Verification decrypts into disposable isolated
state, performs database/manifest checks and records a restore receipt. Creating
a snapshot alone does not mark it restore-verified. The API never accepts a
restore destination or archive upload and never replaces running state.

Backups capture terminal SQLite through its online backup API (including WAL
commits), checkpoint and logically clone live DuckDB records under the shared operation lock, strip sessions
and credential revision metadata, and include a manifest of checksums and sizes.
The archive includes owned experiments, JSON model artifacts/reviews, schedules,
configuration records, evidence and local historical snapshots. It excludes
logs, caches, framework credentials, environment files and mounted secrets.
SQLite connections are explicitly closed before journal conversion; a real
roundtrip exposed and fixed a lock left by relying on connection context exit.

The current terminal has no active financial-ledger binding. A separate ledger
is included only with the stopped operator command's explicit `--ledger` path;
it is not discovered or silently omitted while claiming account-state coverage.
The ledger SQLite backup is transactionally consistent within that database;
it is not a distributed atomic snapshot with terminal research state. Stop any
separate account process before taking an operational recovery snapshot.

With the matching application stopped and the key already supplied privately:

```sh
.venv/bin/python -m quant_lab.operations backup --state-dir <state> --retention-hours 24
# Optional separate synthetic/paper ledger:
.venv/bin/python -m quant_lab.operations backup --state-dir <state> --ledger <ledger.sqlite3>
.venv/bin/python -m quant_lab.operations restore --snapshot <snapshot.fernet> --destination <new-isolated-state>
```

The CLI refuses state owned by a running platform. It refuses unsupported schema
versions before opening the application store: use the matching previous release
to create a pre-upgrade backup. No destructive schema downgrade is implemented.
For rollback, stop the candidate and restore its last compatible snapshot into
new state, verify using the matching image, and explicitly change the volume
binding after review. Preserve the failed volume for investigation.

Snapshots default to 64 MiB combined plaintext, with at most eight retained
archives and serialized snapshot/verification work. A larger state fails closed;
there is no silent partial backup. Disk headroom is checked before copying.
The in-memory encrypted format is deliberately bounded for the 2 GiB container.
Larger datasets need a separately qualified streaming/object-store design.
Archive permissions are 0600 in a 0700 directory. Local backup storage shares the
host failure domain; no off-host copy or remote recovery has been qualified.

`QUANT_TERMINAL_BACKUP_INTERVAL_HOURS=0` disables scheduling by default. An
explicit positive interval requires a key and the research worker; a failed
attempt is locally alerted and retried only at the configured next interval.
The scheduler never catches up research/execution instructions. Backup expiry is
the earlier of configured retention (default 24 hours) and retained source data/
evidence expiry. Deletion is limited to recorded expired archives. This policy
cannot grant data retention/redistribution rights; the operator must have rights
to make an encrypted local backup. Never copy these archives outside the licensed
boundary. Filesystem remnants, unknown external copies and provider erasure
requirements remain operator responsibilities.

Restore authenticates encryption, bounds sizes, rejects unexpected/duplicate/path
entries, verifies checksums, schema receipt and SQLite integrity, and opens the
analytical database. It rejects expired archives and retention extensions. It
requires an unused destination; validation failure does not create it. An I/O
failure during final copy may leave partial new state: quarantine it, do not start
it, and retry into another new directory. Existing state is never overwritten.

Restored sessions are removed, research admission is paused, schedules disabled,
queued/running/canceling jobs interrupted, worker heartbeats removed and running
replay sessions paused. An optional ledger's kill switch is true; unresolved
submitted/working/partial/cancel-pending orders become unknown while fills and
reserved risk/capital are retained. No order is sent, resent, canceled or
reconciled against a real broker. Account identity and reconciliation must be
revalidated separately; restoration is not permission to execute.

The automated isolated tests verify research IDs/content, historical dataset
identity, job interruption, unchanged source state, financial fills/reservations,
kill switch, wrong key, tampering, path traversal, checksum mismatch, expiry,
private permissions and restore receipts. These prove fixture recovery, not a
recovery SLA. Recovery point objective is the configured successful interval,
limited by data TTL and failed backups; recovery time is not yet committed as an
SLA. Host-loss/off-host and real-paper disaster exercises remain pending.

Legacy raw job payloads lacking a retention record block snapshot creation.
Review their source rights and clean expired legacy state explicitly before
relying on backups. The application does not silently assign a new license/TTL
to those records. Report HTML follows the owning report job's expiry and is
removed before snapshotting expired results.

Analytical snapshots use DuckDB `COPY FROM DATABASE` into new private staging,
so deleted analytical pages are not copied into a fresh archive. This is a logical
snapshot, not a filesystem erasure claim. The established operation is documented
in [DuckDB COPY](https://duckdb.org/docs/2.0/sql/statements/copy#copy-from-database).
