"""SQLite ownership/jobs/audit; existing DuckDB remains the market/research owner."""

import json
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from quant_lab.data.processing.history import HistoricalCache, HistoricalDataset
from quant_lab.data.storage.local import MarketStore
from quant_lab.execution.domain import canonical, fingerprint
from quant_lab.terminal.migrations import initialize

BASELINE_SCHEMA = """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS schema_version(version INTEGER PRIMARY KEY);
                INSERT OR IGNORE INTO schema_version VALUES(1);
                CREATE TABLE IF NOT EXISTS server_metadata(name TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE IF NOT EXISTS sessions(
                  digest TEXT PRIMARY KEY, user_id TEXT, role TEXT, csrf TEXT, expires_at TEXT);
                CREATE TABLE IF NOT EXISTS datasets(
                  id TEXT PRIMARY KEY, owner TEXT, shared INTEGER, environment TEXT,
                  expires_at TEXT, title TEXT);
                CREATE TABLE IF NOT EXISTS workspace(
                  id TEXT PRIMARY KEY, owner TEXT, kind TEXT, title TEXT, tags TEXT,
                  archived INTEGER, payload TEXT, created_at TEXT);
                CREATE TABLE IF NOT EXISTS jobs(
                  id TEXT PRIMARY KEY, owner TEXT, operation TEXT, request TEXT,
                  request_hash TEXT, idempotency TEXT, status TEXT, progress REAL,
                  result TEXT, error TEXT, created_at TEXT, started_at TEXT,
                  finished_at TEXT, cancel_requested INTEGER DEFAULT 0,
                  UNIQUE(owner,idempotency));
                CREATE TABLE IF NOT EXISTS artifacts(
                  id TEXT PRIMARY KEY, owner TEXT, content BLOB, mime TEXT, title TEXT);
                CREATE TABLE IF NOT EXISTS job_retention(
                  job_id TEXT PRIMARY KEY, expires_at TEXT, workspace_id TEXT);
                CREATE TABLE IF NOT EXISTS research_holdouts(
                  job_id TEXT PRIMARY KEY, owner TEXT, symbol TEXT, start_at TEXT,
                  end_at TEXT, dataset_id TEXT, reused INTEGER);
                CREATE TABLE IF NOT EXISTS model_reviews(
                  job_id TEXT PRIMARY KEY, state TEXT, reviewer TEXT, at TEXT, note TEXT);
                CREATE TABLE IF NOT EXISTS model_review_events(
                  id TEXT PRIMARY KEY, job_id TEXT, state TEXT, reviewer TEXT, at TEXT, note TEXT);
                CREATE TABLE IF NOT EXISTS audit(
                  id TEXT PRIMARY KEY, at TEXT, user_id TEXT, action TEXT,
                  resource TEXT, request_id TEXT, outcome TEXT);
            """


def utcnow():
    return datetime.now(UTC)


class TerminalStore:
    def __init__(self, directory: Path):
        self.directory = directory
        if directory.is_symlink():
            raise ValueError("State directory must not be a symbolic link")
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        directory.chmod(0o700)
        self.path = directory / "terminal.sqlite3"
        self.market_path = directory / "research.duckdb"
        for path in (self.path, self.market_path):
            if path.is_symlink():
                raise ValueError("State files must not be symbolic links")
        self.path.touch(mode=0o600, exist_ok=True)
        self.path.chmod(0o600)
        self.market_lock = threading.RLock()
        self.operation_lock = self.market_lock
        self.maintenance_lock = threading.Lock()
        self.backup_lock = threading.Lock()
        self.next_maintenance = 0.0
        self.evidence_maintenance = None
        with self.connection() as db:
            initialize(
                db,
                BASELINE_SCHEMA,
            )
        self.path.chmod(0o600)

    @contextmanager
    def connection(self):
        with self.operation_lock:
            if self.path.is_symlink():
                raise ValueError("State files must not be symbolic links")
            # Fail on a lost database instead of silently creating empty replacement state.
            db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True, timeout=10)
            try:
                yield db
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

    def bind(self, environment, auth_revision):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT value FROM server_metadata WHERE name='environment'"
            ).fetchone()
            existing = {r[0] for r in db.execute("SELECT DISTINCT environment FROM datasets")}
            if (row and row[0] != environment) or existing - {environment}:
                raise ValueError("State directory is bound to another research environment")
            db.execute(
                "INSERT OR IGNORE INTO server_metadata VALUES('environment',?)", (environment,)
            )
            auth = db.execute(
                "SELECT value FROM server_metadata WHERE name='auth_revision'"
            ).fetchone()
            if not auth or auth[0] != auth_revision:
                db.execute("DELETE FROM sessions")
                db.execute(
                    "INSERT OR REPLACE INTO server_metadata VALUES('auth_revision',?)",
                    (auth_revision,),
                )

    def purge_expired(self, *, now=None, force=False):
        """Logical deletion; private backups and filesystem erasure remain operator policy."""
        if not force and time.monotonic() < self.next_maintenance:
            return
        with self.maintenance_lock:
            if not force and time.monotonic() < self.next_maintenance:
                return
            now = now or utcnow()
            with self.connection() as db:
                db.execute("BEGIN IMMEDIATE")
                expired = db.execute(
                    "SELECT job_id,workspace_id FROM job_retention WHERE expires_at<=?",
                    (now.isoformat(),),
                ).fetchall()
                for key, item in expired:
                    db.execute(
                        "DELETE FROM artifacts WHERE id IN (SELECT json_extract("
                        "CASE WHEN json_valid(result) THEN result ELSE '{}' END, '$.artifact_id') "
                        "FROM jobs WHERE id=? AND operation='report') "
                        "AND owner=(SELECT owner FROM jobs WHERE id=?)",
                        (key, key),
                    )
                    db.execute("DELETE FROM model_reviews WHERE job_id=?", (key,))
                    db.execute("DELETE FROM model_review_events WHERE job_id=?", (key,))
                    db.execute("DELETE FROM workspace WHERE id=?", (item,))
                    db.execute(
                        "UPDATE jobs SET status='expired',request='{}',result=NULL,"
                        "cancel_requested=1,error='Licensed snapshot retention expired' "
                        "WHERE id=?",
                        (key,),
                    )
                db.execute("DELETE FROM sessions WHERE expires_at<=?", (now.isoformat(),))
                db.execute(
                    "UPDATE research_schedules SET enabled=0,request='{}' WHERE expires_at<=?",
                    (now.isoformat(),),
                )
            with self.market_lock:
                market = MarketStore(self.market_path)
                try:
                    HistoricalCache(market).purge_expired(now)
                finally:
                    market.close()
            self.next_maintenance = time.monotonic() + 30
            if self.evidence_maintenance:
                self.evidence_maintenance()

    def check_retained_item(self, key):
        with self.connection() as db:
            row = db.execute(
                "SELECT expires_at FROM job_retention WHERE workspace_id=?", (key,)
            ).fetchone()
        if row and row[0] <= utcnow().isoformat():
            raise KeyError("Snapshot retention expired")
        return row is not None

    def audit(self, user_id, action, resource, request_id, outcome="ok"):
        with self.connection() as db:
            db.execute(
                "INSERT INTO audit VALUES(?,?,?,?,?,?,?)",
                (uuid4().hex, utcnow().isoformat(), user_id, action, resource, request_id, outcome),
            )

    def add_dataset(self, dataset, *, owner, shared, environment, retention_hours, title):
        dataset = HistoricalDataset.model_validate_json(dataset.model_dump_json())
        now = utcnow()
        if dataset.created_at > now or not 0 < retention_hours <= 168:
            raise ValueError(
                "Require nonfuture data and explicit licensed retention up to 168 hours"
            )
        synthetic = all(e.nature == "synthetic" for e in dataset.events)
        if (environment == "demo") != synthetic:
            raise ValueError(
                "Demo and observed research data must use separate server environments"
            )
        with self.connection() as db:
            old = db.execute(
                "SELECT owner,shared,expires_at FROM datasets WHERE id=?", (dataset.dataset_id,)
            ).fetchone()
        if old and (old[:2] != (owner, int(shared)) or old[2] <= now.isoformat()):
            raise ValueError("Dataset identity cannot change visibility or renew expired retention")
        with self.market_lock:
            market = MarketStore(self.market_path)
            try:
                HistoricalCache(market).put(
                    dataset, now=now, retention=timedelta(hours=retention_hours)
                )
            finally:
                market.close()
        with self.connection() as db:
            db.execute(
                "INSERT OR IGNORE INTO datasets VALUES(?,?,?,?,?,?)",
                (
                    dataset.dataset_id,
                    owner,
                    int(shared),
                    environment,
                    (now + timedelta(hours=retention_hours)).isoformat(),
                    title,
                ),
            )
        return dataset.dataset_id

    def datasets(self, user):
        with self.connection() as db:
            rows = db.execute(
                "SELECT id,owner,shared,environment,expires_at,title FROM datasets "
                "WHERE expires_at>? AND (owner=? OR shared=1 OR ?='admin') ORDER BY title",
                (utcnow().isoformat(), user["user_id"], user["role"]),
            ).fetchall()
        return [
            dict(
                zip(("id", "owner", "shared", "environment", "expires_at", "title"), r, strict=True)
            )
            for r in rows
        ]

    def dataset(self, key, user):
        if key not in {d["id"] for d in self.datasets(user)}:
            raise KeyError("Dataset unavailable")
        with self.market_lock:
            market = MarketStore(self.market_path)
            try:
                data = HistoricalCache(market).get(key, now=utcnow())
                if data is None:
                    raise KeyError("Dataset retention expired")
                return data
            finally:
                market.close()

    def create_session(self, user_id, role, seconds):
        cookie, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with self.connection() as db:
            db.execute("DELETE FROM sessions WHERE expires_at<=?", (utcnow().isoformat(),))
            db.execute(
                "INSERT INTO sessions VALUES(?,?,?,?,?)",
                (
                    fingerprint(cookie),
                    user_id,
                    role,
                    csrf,
                    (utcnow() + timedelta(seconds=seconds)).isoformat(),
                ),
            )
        return cookie, csrf

    def session(self, cookie):
        with self.connection() as db:
            row = db.execute(
                "SELECT user_id,role,csrf,expires_at FROM sessions WHERE digest=? AND expires_at>?",
                (fingerprint(cookie), utcnow().isoformat()),
            ).fetchone()
        return (
            dict(zip(("user_id", "role", "csrf", "expires_at"), row, strict=True)) if row else None
        )

    def logout(self, cookie):
        with self.connection() as db:
            db.execute("DELETE FROM sessions WHERE digest=?", (fingerprint(cookie),))

    @staticmethod
    def allowed(owner, user):
        return owner == user["user_id"] or user["role"] == "admin"

    def save_item(self, user, kind, title, tags, payload):
        key = uuid4().hex
        with self.connection() as db:
            db.execute(
                "INSERT INTO workspace VALUES(?,?,?,?,?,?,?,?)",
                (
                    key,
                    user["user_id"],
                    kind,
                    title,
                    canonical(list(tags)),
                    0,
                    canonical(payload),
                    utcnow().isoformat(),
                ),
            )
        return key

    def items(self, user, *, query="", kind=None, offset=0, limit=50):
        with self.connection() as db:
            rows = db.execute(
                "SELECT id,owner,kind,title,tags,archived,created_at FROM workspace "
                "WHERE (owner=? OR ?='admin') AND (? IS NULL OR kind=?) "
                "AND (instr(lower(title),lower(?))>0 OR instr(lower(tags),lower(?))>0) "
                "AND id NOT IN (SELECT workspace_id FROM job_retention "
                "WHERE expires_at<=? AND workspace_id IS NOT NULL) "
                "ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (
                    user["user_id"],
                    user["role"],
                    kind,
                    kind,
                    query,
                    query,
                    utcnow().isoformat(),
                    limit,
                    offset,
                ),
            ).fetchall()
        result = []
        for r in rows:
            item = dict(
                zip(
                    ("id", "owner", "kind", "title", "tags", "archived", "created_at"),
                    r,
                    strict=True,
                )
            )
            item["tags"] = json.loads(item["tags"])
            result.append(item)
        return result

    def item(self, key, user):
        protected = self.check_retained_item(key)
        with self.connection() as db:
            row = db.execute(
                "SELECT owner,payload,kind,title,tags,archived FROM workspace WHERE id=?", (key,)
            ).fetchone()
        if not row or not self.allowed(row[0], user):
            raise KeyError("Item unavailable")
        return {
            "id": key,
            "owner": row[0],
            "payload": json.loads(row[1]),
            "kind": row[2],
            "title": row[3],
            "tags": json.loads(row[4]),
            "archived": bool(row[5]),
            "retention_protected": protected,
        }

    def archive(self, key, user, archived):
        self.item(key, user)
        with self.connection() as db:
            db.execute("UPDATE workspace SET archived=? WHERE id=?", (int(archived), key))

    def artifact(self, key, user):
        with self.connection() as db:
            row = db.execute(
                "SELECT owner,content,mime,title FROM artifacts WHERE id=?", (key,)
            ).fetchone()
            expired = db.execute(
                "SELECT 1 FROM jobs j JOIN job_retention r ON r.job_id=j.id "
                "WHERE j.operation='report' AND r.expires_at<=? AND json_extract("
                "CASE WHEN json_valid(j.result) THEN j.result ELSE '{}' END, '$.artifact_id')=?",
                (utcnow().isoformat(), key),
            ).fetchone()
        if not row or expired or not self.allowed(row[0], user):
            raise KeyError("Artifact unavailable")
        return row[1], row[2], row[3]

    def add_artifact(self, user_id, content, mime, title):
        key = uuid4().hex
        with self.connection() as db:
            db.execute(
                "INSERT INTO artifacts VALUES(?,?,?,?,?)", (key, user_id, content, mime, title)
            )
        return key

    def job(self, key, user):
        with self.connection() as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone()
            retention = db.execute(
                "SELECT expires_at FROM job_retention WHERE job_id=?", (key,)
            ).fetchone()
        if not row or not self.allowed(row["owner"], user):
            raise KeyError("Job unavailable")
        result = dict(row)
        if retention and retention[0] <= utcnow().isoformat():
            result.update(
                status="expired",
                request="{}",
                result=None,
                error="Licensed snapshot retention expired",
            )
        result["request"] = json.loads(result["request"])
        result["result"] = json.loads(result["result"]) if result["result"] else None
        result.pop("request_hash")
        result.pop("idempotency")
        return result
