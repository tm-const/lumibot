"""Transactional additive migrations. Financial account ledgers retain their own owner."""

from datetime import UTC, datetime

from quant_lab.execution.domain import fingerprint

SCHEMA_VERSION = 2
MIGRATION_2 = """
CREATE TABLE IF NOT EXISTS schema_migrations(
  version INTEGER PRIMARY KEY, applied_at TEXT, source_id TEXT);
CREATE TABLE IF NOT EXISTS worker_health(name TEXT PRIMARY KEY, instance TEXT,
  state TEXT, heartbeat_at TEXT, active_job TEXT, error_category TEXT);
CREATE TABLE IF NOT EXISTS operation_settings(name TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS ops_events(id TEXT PRIMARY KEY, at TEXT, kind TEXT,
  severity TEXT, code TEXT, resource_id TEXT, details TEXT);
CREATE TABLE IF NOT EXISTS research_schedules(id TEXT PRIMARY KEY, owner TEXT,
  title TEXT, task TEXT, request TEXT, timezone TEXT, wall_time TEXT, weekday INTEGER,
  market_only INTEGER, enabled INTEGER, created_at TEXT, next_at TEXT, expires_at TEXT);
CREATE TABLE IF NOT EXISTS schedule_runs(schedule_id TEXT, slot TEXT, job_id TEXT,
  status TEXT, reason TEXT, recorded_at TEXT, PRIMARY KEY(schedule_id,slot));
CREATE TABLE IF NOT EXISTS backup_records(id TEXT PRIMARY KEY, created_at TEXT,
  expires_at TEXT, state TEXT, bytes INTEGER, checksum TEXT, verified_at TEXT,
  error_category TEXT);
ALTER TABLE jobs ADD COLUMN priority INTEGER NOT NULL DEFAULT 0
  CHECK(priority BETWEEN 0 AND 9);
CREATE INDEX jobs_claim ON jobs(status,priority DESC,created_at,id);
CREATE INDEX IF NOT EXISTS jobs_owner_created ON jobs(owner,created_at);
CREATE INDEX IF NOT EXISTS workspace_owner_created ON workspace(owner,created_at);
CREATE INDEX IF NOT EXISTS retention_expiry ON job_retention(expires_at);
CREATE INDEX IF NOT EXISTS datasets_expiry ON datasets(expires_at);
CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires_at);
CREATE INDEX IF NOT EXISTS audit_at ON audit(at);
CREATE INDEX IF NOT EXISTS ops_at ON ops_events(at);
CREATE INDEX IF NOT EXISTS schedules_due ON research_schedules(enabled,next_at);
"""


def schema_version(db):
    table = db.execute("SELECT 1 FROM sqlite_master WHERE name='schema_version'").fetchone()
    if table is None:
        tables = db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        if tables:
            raise ValueError("Database has no supported schema identity")
        return 0
    rows = db.execute("SELECT version FROM schema_version").fetchall()
    if len(rows) != 1 or rows[0][0] not in {1, SCHEMA_VERSION}:
        raise ValueError("Unsupported terminal database schema")
    return rows[0][0]


def initialize(db, baseline):
    current = schema_version(db)
    if current == SCHEMA_VERSION:
        receipt = db.execute("SELECT source_id FROM schema_migrations WHERE version=2").fetchone()
        if receipt != (fingerprint(MIGRATION_2),):
            raise ValueError("Application migration receipt differs from this candidate")
        return
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("BEGIN IMMEDIATE")
    try:
        for statement in baseline.split(";"):
            statement = statement.strip()
            if statement and not statement.startswith("PRAGMA"):
                db.execute(statement)
        for statement in MIGRATION_2.split(";"):
            if statement.strip():
                db.execute(statement)
        db.execute("INSERT OR IGNORE INTO operation_settings VALUES('research_paused','false')")
        db.execute(
            "INSERT INTO schema_migrations VALUES(?,?,?)",
            (2, datetime.now(UTC).isoformat(), fingerprint(MIGRATION_2)),
        )
        db.execute("UPDATE schema_version SET version=2")
        db.commit()
    except Exception:
        db.rollback()
        raise
