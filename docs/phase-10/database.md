# Persistence, migrations and worker recovery

SQLite remains the metadata/evidence/job owner; DuckDB/Parquet remain analytical
owners. The financial Ledger retains its account/environment binding, journal,
reservation and recovery invariants. Infrastructure migrations do not reinterpret
prices, fills, portfolio accounting or existing risk decisions.

Terminal schema 2 upgrades schema 1 transactionally with operational tables,
receipt identity, queue priority and targeted owner/expiry/claim indexes. Unknown
or unidentified databases fail before DDL. A migration error rolls back its
transaction; an altered migration receipt is rejected. Once shipped, a schema
migration must not be edited to smuggle another change into its version.

The additive migration preserves existing workspace/job data. Regression tests
upgrade actual legacy DDL and verify the preserved record, one receipt, repeated
startup and SQLite integrity. Financial/risk regressions remain part of the full
platform suite. There is no destructive automatic downgrade: before an upgrade,
take a verified backup and retain matching source/dependencies. Recovery into a
new isolated directory is the rollback route for an older schema reader.

The CLI holds a POSIX state lease. A research worker separately acquires exclusive
process ownership before interrupting stale running jobs. Another worker cannot
reset the active owner's state. OS-held locks release after a crash; no expired
lease is guessed while an old worker may still own the process. These guarantees
target local Linux/macOS filesystems, not distributed/NFS or Windows operation.

Workers publish bounded heartbeat/current-job state. Administrative priority
changes affect queue ordering only; limits, ownership, input validation and final
test reservations still apply. A persistent research pause prevents new enqueue
and claim; it does not represent a broker cancellation or liquidation. In-flight
research has explicit cancellation and wall/CPU limits, with no automatic retry.
Children discard inherited service credentials and use a private worker home.

Research scheduling reuses this durable job owner. Typed retained-dataset tasks
run at explicit IANA-zone daily/weekly slots and optional NYSE sessions. DST
nonexistent slots are skipped; repeated fall-back times execute once. Occurrence
claims are durable and deduplicated. Missed slots do not catch up; source expiry
disables the request instead of renewing licensing. Scheduled final holdout
evaluation is forbidden. Provider synchronization, autonomous AI and paper
reconciliation are not invented as schedule tasks while those services are absent.

Existing cache keys remain dataset/version/as-of aware. No Redis, PostgreSQL
replacement or mathematical shortcut is introduced. Storage/retention telemetry
and backup qualification extend this owner in subsequent checkpoints.
