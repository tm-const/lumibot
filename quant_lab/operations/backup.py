"""Bounded encrypted snapshots and restore into new isolated state only.

Uses established Fernet authenticated encryption; keys never enter archives.
No broker contact, untrusted archive upload API, or overwrite of active state.
"""

import hashlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from cryptography.fernet import Fernet, InvalidToken

from quant_lab.terminal.migrations import SCHEMA_VERSION, initialize, schema_version

ALLOWED = {"terminal.sqlite3", "research.duckdb", "financial-ledger.sqlite3"}


def digest(content):
    return hashlib.sha256(content).hexdigest()


def sqlite_snapshot(source, target, maximum):
    if source.is_symlink() or not source.is_file():
        raise ValueError("Snapshot source is unavailable")
    target.touch(mode=0o600, exist_ok=False)
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
        with closing(sqlite3.connect(target)) as dst:
            page_size = src.execute("PRAGMA page_size").fetchone()[0]

            def bound(status, remaining, total):
                if total * page_size > maximum:
                    raise ValueError("Snapshot exceeds the configured size envelope")

            src.backup(dst, pages=256, progress=bound, sleep=0.01)
            if dst.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError("Snapshot database integrity failed")


def _expiry(db, now, retention_hours):
    expiry = now + timedelta(hours=retention_hours)
    legacy = db.execute(
        "SELECT 1 FROM jobs j LEFT JOIN job_retention r ON r.job_id=j.id "
        "WHERE r.job_id IS NULL AND (coalesce(j.request,'{}')!='{}' OR j.result IS NOT NULL) "
        "LIMIT 1"
    ).fetchone()
    if legacy:
        raise ValueError("Legacy research requires explicit retention review before backup")
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table in ("datasets", "job_retention", "research_evidence"):
        if table in tables:
            # Names come from this fixed allowlist, never request input.
            rows = db.execute(f"SELECT expires_at FROM {table} WHERE expires_at IS NOT NULL")
            for (stamp,) in rows:
                at = datetime.fromisoformat(stamp).astimezone(UTC)
                if at <= now:
                    # Expired payloads must be removed before taking a usable backup.
                    if table in {"datasets", "job_retention"}:
                        continue  # Purged jobs keep tombstone expiry metadata only.
                    raise ValueError("Expired source state requires retention cleanup")
                expiry = min(expiry, at)
    return expiry


def _market_expiry(market, now, expiry):
    tables = {r[0] for r in market.execute("SHOW TABLES").fetchall()}
    for table in ("historical_snapshots", "market_records"):
        if table in tables:
            at = market.execute(f"SELECT min(expires_at) FROM {table}").fetchone()[0]
            if at is not None:
                if at <= now:
                    raise ValueError("Analytical retention cleanup required")
                expiry = min(expiry, at)
    return expiry


def create_backup(store, key, *, retention_hours=24, maximum_mb=64, ledger=None, now=None):
    with store.backup_lock:
        return _create_backup(
            store,
            key,
            retention_hours=retention_hours,
            maximum_mb=maximum_mb,
            ledger=ledger,
            now=now,
        )


def _create_backup(store, key, *, retention_hours=24, maximum_mb=64, ledger=None, now=None):
    """Snapshot all terminal-owned records; optional ledger is operator-selected only."""
    now = now or datetime.now(UTC)
    if not 1 <= retention_hours <= 168 or not 8 <= maximum_mb <= 256:
        raise ValueError("Invalid backup resource or retention limit")
    cipher = Fernet(key.encode())
    maximum = maximum_mb * 1024 * 1024
    expire_backups(store, now=now)
    with store.connection() as db:
        if (
            db.execute("SELECT count(*) FROM backup_records WHERE state!='expired'").fetchone()[0]
            >= 8
        ):
            raise ValueError("Retained backup count is at capacity")
    if shutil.disk_usage(store.directory).free < maximum * 3 + 16 * 1024 * 1024:
        raise ValueError("Insufficient free storage for a bounded snapshot")
    store.purge_expired(force=True)
    directory = store.directory / "backups"
    if directory.is_symlink():
        raise ValueError("Backup directory must not be a symbolic link")
    directory.mkdir(mode=0o700, exist_ok=True)
    directory.chmod(0o700)
    key_id = uuid4().hex
    with tempfile.TemporaryDirectory(prefix=".snapshot-", dir=store.directory) as temp:
        staging = Path(temp)
        with store.operation_lock:
            sqlite_snapshot(store.path, staging / "terminal.sqlite3", maximum)
            with closing(sqlite3.connect(staging / "terminal.sqlite3")) as db:
                if schema_version(db) != SCHEMA_VERSION:
                    raise ValueError("Snapshot requires the current schema")
                expiry = _expiry(db, now, retention_hours)
                db.execute("DELETE FROM sessions")
                db.execute("DELETE FROM server_metadata WHERE name='auth_revision'")
                db.commit()
                db.execute("PRAGMA journal_mode=DELETE")
                db.execute("VACUUM")
            if store.market_path.exists():
                import duckdb

                if store.market_path.is_symlink():
                    raise ValueError("Analytical state must not be a symbolic link")
                if store.market_path.stat().st_size > maximum:
                    raise ValueError("Analytical state exceeds the backup envelope")
                with duckdb.connect(str(store.market_path)) as market:
                    expiry = _market_expiry(market, now, expiry)
                    market.execute("CHECKPOINT")
                    # Rebuild live records, excluding deleted analytical pages from the archive.
                    destination = str(staging / "research.duckdb").replace("'", "''")
                    source_name = market.execute("SELECT current_database()").fetchone()[0]
                    source_name = '"' + source_name.replace('"', '""') + '"'
                    market.execute(f"ATTACH '{destination}' AS backup_snapshot")
                    market.execute(f"COPY FROM DATABASE {source_name} TO backup_snapshot")
                    market.execute("DETACH backup_snapshot")
            if ledger is not None:
                sqlite_snapshot(Path(ledger), staging / "financial-ledger.sqlite3", maximum)
            files = {p.name: p.read_bytes() for p in staging.iterdir() if p.name in ALLOWED}
            if sum(map(len, files.values())) > maximum:
                raise ValueError("Combined state exceeds the backup envelope")
        manifest = {
            "format": 1,
            "schema": SCHEMA_VERSION,
            "id": key_id,
            "created_at": now.isoformat(),
            "expires_at": expiry.isoformat(),
            "files": {
                name: {"bytes": len(data), "sha256": digest(data)} for name, data in files.items()
            },
        }
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, sort_keys=True))
            for name, data in files.items():
                archive.writestr(name, data)
        encrypted = cipher.encrypt(buffer.getvalue())
        if len(encrypted) > maximum * 2:
            raise ValueError("Encrypted snapshot exceeds the backup envelope")
        target = directory / (key_id + ".fernet")
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(descriptor, "wb") as output:
            output.write(encrypted)
            output.flush()
            os.fsync(output.fileno())
        checksum = digest(encrypted)
        with store.connection() as db:
            db.execute(
                "INSERT INTO backup_records VALUES(?,?,?,?,?,?,NULL,NULL)",
                (key_id, now.isoformat(), expiry.isoformat(), "created", len(encrypted), checksum),
            )
        return {
            "id": key_id,
            "bytes": len(encrypted),
            "sha256": checksum,
            "created_at": now.isoformat(),
            "expires_at": expiry.isoformat(),
            "state": "created",
            "restore_verified": False,
        }


def _pause_restored_terminal(path, now):
    with closing(sqlite3.connect(path)) as db:
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("Restored database integrity failed")
        if schema_version(db) != SCHEMA_VERSION:
            raise ValueError("Restore candidate schema differs")
        initialize(db, "")  # Current schema verifies the immutable migration receipt.
        db.execute("DELETE FROM sessions")
        db.execute("DELETE FROM server_metadata WHERE name='auth_revision'")
        db.execute("UPDATE operation_settings SET value='true' WHERE name='research_paused'")
        db.execute("UPDATE research_schedules SET enabled=0")
        db.execute("DELETE FROM worker_health")
        db.execute(
            "UPDATE jobs SET status='interrupted',cancel_requested=1,"
            "error='Restored state; explicit retry required',finished_at=? "
            "WHERE status IN ('queued','running','canceling')",
            (now.isoformat(),),
        )
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "testing_sessions" in tables:
            db.execute("UPDATE testing_sessions SET status='paused' WHERE status='running'")
        db.commit()
        db.execute("PRAGMA journal_mode=DELETE")
        db.execute("VACUUM")


def _pause_ledger(path, now):
    with closing(sqlite3.connect(path)) as db:
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("Restored financial ledger integrity failed")
        if db.execute("SELECT value FROM metadata WHERE key='schema_version'").fetchone() != ("1",):
            raise ValueError("Unsupported financial ledger schema")
        db.execute("UPDATE metadata SET value='true' WHERE key='kill_switch'")
        rows = db.execute(
            "SELECT client_id FROM orders WHERE status IN "
            "('submitted','working','partially_filled','cancel_pending')"
        ).fetchall()
        for (client_id,) in rows:
            db.execute(
                "UPDATE orders SET status='unknown',updated_at=? WHERE client_id=?",
                (now.isoformat(), client_id),
            )
            db.execute(
                "INSERT INTO journal(at,client_id,event,details) VALUES(?,?,?,?)",
                (
                    now.isoformat(),
                    client_id,
                    "order_unknown",
                    '{"reason":"backup_restore_requires_reconciliation"}',
                ),
            )
        db.commit()


def restore_backup(source, destination, key, *, maximum_mb=64, now=None):
    """No active-state overwrite. Failed validation never creates the destination."""
    now = now or datetime.now(UTC)
    source, destination = Path(source), Path(destination)
    if destination.exists() or destination.is_symlink() or source.is_symlink():
        raise ValueError("Restore requires an unused destination and a regular snapshot")
    if not 8 <= maximum_mb <= 256:
        raise ValueError("Invalid restore resource envelope")
    maximum = maximum_mb * 1024 * 1024
    if not source.is_file() or source.stat().st_size > maximum * 2:
        raise ValueError("Snapshot is unavailable or exceeds the restore envelope")
    try:
        plain = Fernet(key.encode()).decrypt(source.read_bytes())
        if len(plain) > maximum + 65536:
            raise ValueError("Snapshot exceeds the restore envelope")
        with zipfile.ZipFile(io.BytesIO(plain)) as archive:
            names = archive.namelist()
            if (
                len(names) != len(set(names))
                or set(names) - (ALLOWED | {"manifest.json"})
                or not {"manifest.json", "terminal.sqlite3"} <= set(names)
            ):
                raise ValueError("Snapshot contains unsupported entries")
            infos = archive.infolist()
            if (
                sum(i.file_size for i in infos) > maximum + 65536
                or any(i.compress_type != zipfile.ZIP_STORED for i in infos)
                or archive.getinfo("manifest.json").file_size > 65536
            ):
                raise ValueError("Snapshot exceeds the restore envelope")
            manifest = json.loads(archive.read("manifest.json"))
            if manifest["format"] != 1 or manifest["schema"] != SCHEMA_VERSION:
                raise ValueError("Unsupported snapshot format")
            expires = datetime.fromisoformat(manifest["expires_at"])
            if expires.tzinfo is None or expires <= now:
                raise ValueError("Snapshot retention has expired")
            if set(manifest["files"]) != set(names) - {"manifest.json"}:
                raise ValueError("Snapshot manifest differs from contents")
            files = {name: archive.read(name) for name in manifest["files"]}
            for name, content in files.items():
                record = manifest["files"][name]
                if record["bytes"] != len(content) or record["sha256"] != digest(content):
                    raise ValueError("Snapshot content integrity failed")
    except (
        InvalidToken,
        zipfile.BadZipFile,
        KeyError,
        TypeError,
        UnicodeError,
        json.JSONDecodeError,
    ):
        raise ValueError("Snapshot authentication or format validation failed") from None
    with tempfile.TemporaryDirectory(prefix="quant-restore-") as temp:
        staging = Path(temp)
        for name, content in files.items():
            (staging / name).write_bytes(content)
            (staging / name).chmod(0o600)
        with closing(sqlite3.connect(staging / "terminal.sqlite3")) as db:
            actual_expiry = _expiry(db, now, 168)
            if actual_expiry < expires:
                raise ValueError("Manifest cannot extend source retention")
        _pause_restored_terminal(staging / "terminal.sqlite3", now)
        if "financial-ledger.sqlite3" in files:
            _pause_ledger(staging / "financial-ledger.sqlite3", now)
        if "research.duckdb" in files:
            import duckdb

            with duckdb.connect(str(staging / "research.duckdb"), read_only=True) as market:
                if _market_expiry(market, now, expires) < expires:
                    raise ValueError("Manifest cannot extend analytical retention")
        destination.mkdir(mode=0o700, parents=False, exist_ok=False)
        for name in files:
            descriptor = os.open(
                destination / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
            )
            with os.fdopen(descriptor, "wb") as output:
                output.write((staging / name).read_bytes())
                output.flush()
                os.fsync(output.fileno())
    return {
        "id": manifest["id"],
        "restored": True,
        "research_paused": True,
        "execution_enabled": False,
        "files": sorted(files),
        "expires_at": expires.isoformat(),
    }


def expire_backups(store, *, now=None):
    """Remove only recorded expired snapshots; never delete shared caches or unknown files."""
    now = now or datetime.now(UTC)
    with store.connection() as db:
        rows = db.execute(
            "SELECT id FROM backup_records WHERE expires_at<=? AND state!='expired'",
            (now.isoformat(),),
        ).fetchall()
        for (key,) in rows:
            if len(key) != 32 or any(c not in "0123456789abcdef" for c in key):
                raise ValueError("Invalid stored snapshot identity")
            directory = store.directory / "backups"
            if directory.is_symlink():
                raise ValueError("Backup directory must not be a symbolic link")
            (directory / (key + ".fernet")).unlink(missing_ok=True)
            db.execute("UPDATE backup_records SET state='expired' WHERE id=?", (key,))


def verify_backup(store, key_id, key, *, maximum_mb=64):
    with store.backup_lock:
        return _verify_backup(store, key_id, key, maximum_mb=maximum_mb)


def _verify_backup(store, key_id, key, *, maximum_mb=64):
    if len(key_id) != 32 or any(c not in "0123456789abcdef" for c in key_id):
        raise ValueError("Invalid snapshot identity")
    directory = store.directory / "backups"
    if directory.is_symlink():
        raise ValueError("Backup directory must not be a symbolic link")
    with store.connection() as db:
        row = db.execute("SELECT checksum FROM backup_records WHERE id=?", (key_id,)).fetchone()
    source = directory / (key_id + ".fernet")
    if row is None or source.is_symlink() or source.stat().st_size > maximum_mb * 1024 * 1024 * 2:
        raise ValueError("Recorded snapshot is unavailable")
    if digest(source.read_bytes()) != row[0]:
        raise ValueError("Recorded snapshot checksum differs")
    with tempfile.TemporaryDirectory(prefix=".verify-", dir=store.directory) as temp:
        result = restore_backup(source, Path(temp) / "restored", key, maximum_mb=maximum_mb)
    at = datetime.now(UTC).isoformat()
    with store.connection() as db:
        db.execute(
            "UPDATE backup_records SET state='restore_verified',verified_at=? WHERE id=?",
            (at, key_id),
        )
    return {**result, "verified_at": at}
