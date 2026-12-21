"""Private operational metrics, bounded logs and deduplicated local alerts."""

import json
import logging
import os
import shutil
import threading
import time
from collections import Counter, deque
from datetime import datetime, timedelta
from logging.handlers import RotatingFileHandler
from uuid import uuid4

import psutil
from fastapi import HTTPException, Request
from pydantic import StrictBool

from quant_lab.data.models import Record
from quant_lab.terminal.security import authorize
from quant_lab.terminal.storage import utcnow


class PauseInput(Record):
    paused: StrictBool


class PrivateLogHandler(RotatingFileHandler):
    failed = False

    def _open(self):
        fd = os.open(
            self.baseFilename, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600
        )
        os.fchmod(fd, 0o600)
        return os.fdopen(fd, "a", encoding="utf-8")

    def handleError(self, record):
        # Logging's default fallback prints paths/records to stderr on disk failure.
        self.failed = True


class Operations:
    def __init__(self, store, config):
        self.store, self.config = store, config
        self.started = time.monotonic()
        self.counts = Counter()
        self.latencies = deque(maxlen=500)
        self.lock = threading.Lock()
        self.next_maintenance = 0.0
        directory = store.directory / "logs"
        if directory.is_symlink():
            raise ValueError("Log directory must not be a symbolic link")
        directory.mkdir(mode=0o700, exist_ok=True)
        directory.chmod(0o700)
        # Each factory owns its handler; no global logger or upstream handler mutation.
        path = directory / "operations.jsonl"
        for item in (path, *(directory / f"operations.jsonl.{i}" for i in range(1, 4))):
            if item.is_symlink():
                raise ValueError("Log files must not be symbolic links")
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        os.close(fd)
        path.chmod(0o600)
        self.handler = PrivateLogHandler(
            path, maxBytes=config.log_maximum_mb * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        self.handler.setFormatter(logging.Formatter("%(message)s"))

    def close(self):
        self.handler.close()

    def request(self, request_id, route_name, status, latency):
        # Route name is registered server metadata; no URL, query, body or exception text.
        with self.lock:
            self.counts["requests"] += 1
            self.counts["errors"] += int(status >= 500)
            self.counts["timeouts"] += int(status == 504)
            self.counts["rate_limits"] += int(status == 429)
            self.latencies.append(latency)
        payload = {
            "at": utcnow().isoformat(),
            "severity": "error" if status >= 500 else "info",
            "service": "quant-terminal",
            "environment": self.config.environment,
            "request_id": request_id,
            "route": route_name,
            "status": status,
            "latency_ms": round(latency, 3),
        }
        self.handler.handle(
            logging.LogRecord(
                "quant-operations", logging.INFO, "", 0, json.dumps(payload), (), None
            )
        )

    def event(self, code, severity="warning"):
        # Codes are server constants; details never contain raw provider/errors/documents.
        now = utcnow()
        with self.store.connection() as db:
            previous = db.execute(
                "SELECT at FROM ops_events WHERE code=? ORDER BY at DESC LIMIT 1", (code,)
            ).fetchone()
            if previous and datetime.fromisoformat(previous[0]) > now - timedelta(minutes=15):
                return
            db.execute(
                "INSERT INTO ops_events VALUES(?,?,?,?,?,?,?)",
                (uuid4().hex, now.isoformat(), "alert", severity, code, None, "{}"),
            )

    def readiness(self):
        checks = {"database": False, "disk": False, "worker": not self.config.worker_enabled}
        try:
            with self.store.connection() as db:
                checks["database"] = db.execute(
                    "SELECT version FROM schema_version"
                ).fetchone() == (2,)
                row = db.execute(
                    "SELECT state,heartbeat_at FROM worker_health WHERE name='research'"
                ).fetchone()
            checks["disk"] = (
                shutil.disk_usage(self.store.directory).free
                >= self.config.minimum_free_disk_mb * 1024 * 1024
            )
            if self.config.worker_enabled:
                checks["worker"] = bool(
                    row
                    and row[0] != "stopped"
                    and (utcnow() - datetime.fromisoformat(row[1])).total_seconds() <= 30
                )
        except Exception:
            pass
        return {"ready": all(checks.values()), "checks": checks, "execution_enabled": False}

    def snapshot(self):
        ready = self.readiness()
        process = psutil.Process()
        disk = shutil.disk_usage(self.store.directory)
        with self.lock:
            api = {**self.counts, "latency_samples_ms": list(self.latencies)}
        with self.store.connection() as db:
            integrity = db.execute("PRAGMA quick_check(1)").fetchone() == ("ok",)
            queue = dict(db.execute("SELECT status,count(*) FROM jobs GROUP BY status").fetchall())
            worker = db.execute(
                "SELECT state,heartbeat_at,active_job FROM worker_health WHERE name='research'"
            ).fetchone()
            paused = (
                db.execute(
                    "SELECT value FROM operation_settings WHERE name='research_paused'"
                ).fetchone()[0]
                == "true"
            )
            backups = [
                dict(
                    zip(
                        (
                            "id",
                            "created_at",
                            "expires_at",
                            "state",
                            "bytes",
                            "verified_at",
                            "error_category",
                        ),
                        r,
                        strict=True,
                    )
                )
                for r in db.execute(
                    "SELECT id,created_at,expires_at,state,bytes,verified_at,error_category "
                    "FROM backup_records ORDER BY created_at DESC LIMIT 20"
                )
            ]
            alerts = [
                dict(zip(("at", "severity", "code"), r, strict=True))
                for r in db.execute(
                    "SELECT at,severity,code FROM ops_events ORDER BY at DESC LIMIT 50"
                )
            ]
            datasets = db.execute(
                "SELECT count(*) FROM datasets WHERE expires_at>?", (utcnow().isoformat(),)
            ).fetchone()[0]
        rss = process.memory_info().rss
        if not ready["checks"]["worker"]:
            self.event("worker_heartbeat_stale")
        if not ready["checks"]["disk"]:
            self.event("disk_space_low", "error")
        if not integrity:
            self.event("database_integrity_failed", "error")
        if self.handler.failed:
            self.event("operational_log_unavailable", "error")
        if rss > self.config.memory_alert_mb * 1024 * 1024:
            self.event("process_memory_high")
        if (
            sum(queue.get(s, 0) for s in ("queued", "running", "canceling"))
            >= self.config.maximum_queued_jobs
        ):
            self.event("research_queue_at_capacity")
        return {
            "readiness": ready,
            "uptime_seconds": round(time.monotonic() - self.started, 2),
            "process": {
                "rss_bytes": rss,
                "cpu_seconds": sum(process.cpu_times()[:2]),
                "threads": process.num_threads(),
            },
            "disk": {
                "free_bytes": disk.free,
                "total_bytes": disk.total,
                "database_bytes": self.store.path.stat().st_size,
                "analytical_bytes": self.store.market_path.stat().st_size
                if self.store.market_path.exists()
                else 0,
            },
            "database": {"schema": 2, "integrity": "ok" if integrity else "failed"},
            "worker": dict(zip(("state", "heartbeat_at", "active_job"), worker, strict=True))
            if worker
            else None,
            "queue": queue,
            "research_paused": paused,
            "retained_datasets": datasets,
            "api": api,
            "alerts": alerts,
            "backups": backups,
            "backup_configured": self.config.backup_key is not None,
            "backup_interval_hours": self.config.backup_interval_hours,
            "providers": "operator-managed; no automatic connections",
            "ai_execution": "disabled_pending_qualification",
            "paper_execution": "disabled",
            "live_execution": "disabled",
            "gates": [
                {
                    "gate": "Local development",
                    "status": "Partially verified",
                    "reason": "Runtime checks only; see committed qualification report",
                },
                {
                    "gate": "Quantitative research",
                    "status": "Partially verified",
                    "reason": "Offline research available; AI and forward qualification pending",
                },
                {
                    "gate": "Private deployment",
                    "status": "Blocked",
                    "reason": "Open dependency advisory and deployment security qualification",
                },
                {
                    "gate": "Continuous paper testing",
                    "status": "Blocked",
                    "reason": "Submission disabled; account and execution acceptance required",
                },
            ],
        }

    def backup(self):
        from quant_lab.operations.backup import create_backup

        if self.config.backup_key is None:
            raise HTTPException(409, "An independent server backup key must be configured")
        try:
            result = create_backup(
                self.store,
                self.config.backup_key.get_secret_value(),
                retention_hours=self.config.backup_retention_hours,
                maximum_mb=self.config.backup_maximum_mb,
            )
            return result
        except Exception:
            self.event("backup_failed", "error")
            raise HTTPException(503, "Backup failed; inspect operational alerts") from None

    def maintenance(self):
        if time.monotonic() < self.next_maintenance:
            return
        self.next_maintenance = time.monotonic() + 60
        from quant_lab.operations.backup import expire_backups

        expire_backups(self.store)
        self.snapshot()
        now = utcnow()
        with self.store.connection() as db:
            before = (now - timedelta(days=self.config.audit_retention_days)).isoformat()
            for table in ("audit", "ops_events"):
                db.execute(f"DELETE FROM {table} WHERE at<?", (before,))
            db.execute("DELETE FROM schedule_runs WHERE recorded_at<?", (before,))
            last = db.execute(
                "SELECT max(created_at) FROM backup_records WHERE state!='expired'"
            ).fetchone()[0]
            attempt = db.execute(
                "SELECT value FROM operation_settings WHERE name='last_backup_attempt'"
            ).fetchone()
        interval = self.config.backup_interval_hours
        times = [datetime.fromisoformat(v) for v in (last, attempt[0] if attempt else None) if v]
        if interval and (not times or max(times) + timedelta(hours=interval) <= now):
            with self.store.connection() as db:
                db.execute(
                    "INSERT OR REPLACE INTO operation_settings VALUES('last_backup_attempt',?)",
                    (now.isoformat(),),
                )
            self.backup()


def install_operations(app, envelope):
    operations = Operations(app.state.store, app.state.config)
    app.state.operations = operations
    app.state.store.operations = operations

    @app.get("/api/v1/system/ready")
    def ready():
        from fastapi.responses import JSONResponse

        status = operations.readiness()
        # Public readiness reveals only a boolean, never metrics or storage paths.
        return JSONResponse({"ready": status["ready"]}, status_code=200 if status["ready"] else 503)

    @app.get("/api/v1/ops/status")
    def status(request: Request):
        authorize(request, admin=True)
        return envelope(request, operations.snapshot())

    @app.post("/api/v1/ops/research-pause")
    def pause(body: PauseInput, request: Request):
        authorize(request, write=True, admin=True)
        with app.state.store.connection() as db:
            db.execute(
                "UPDATE operation_settings SET value=? WHERE name='research_paused'",
                ("true" if body.paused else "false",),
            )
        return envelope(
            request,
            {
                "research_paused": body.paused,
                "active_jobs": "Use job cancellation to stop an existing study",
                "broker_submission": False,
            },
        )

    @app.post("/api/v1/ops/backups", status_code=201)
    def backup(request: Request):
        authorize(request, write=True, admin=True)
        return envelope(request, operations.backup())

    @app.post("/api/v1/ops/backups/{snapshot_id}/verify")
    def verify(snapshot_id: str, request: Request):
        from quant_lab.operations.backup import verify_backup

        authorize(request, write=True, admin=True)
        config = app.state.config
        if config.backup_key is None:
            raise HTTPException(409, "Server backup key is not configured")
        try:
            result = verify_backup(
                app.state.store,
                snapshot_id,
                config.backup_key.get_secret_value(),
                maximum_mb=config.backup_maximum_mb,
            )
        except Exception:
            operations.event("backup_restore_verification_failed", "error")
            raise HTTPException(503, "Isolated restore verification failed") from None
        return envelope(request, result)
