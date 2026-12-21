"""Single-host durable bounded jobs with isolated processes, cancellation and no broker I/O."""

import json
import multiprocessing
import re
import socket
import threading
import time
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException, Request
from pydantic import TypeAdapter

from quant_lab.backtests.cli import evaluate_experiment, evaluate_walk_forward
from quant_lab.backtests.replay import BacktestResult
from quant_lab.backtests.validation import monte_carlo
from quant_lab.data.processing.history import HistoricalDataset
from quant_lab.execution.domain import canonical, fingerprint
from quant_lab.risk.engine import RiskEngine
from quant_lab.strategies.selection import recommend
from quant_lab.terminal.reporting import quantstats_report
from quant_lab.terminal.schemas import (
    BacktestJob,
    JobRequest,
    MonteCarloJob,
    RankJob,
    ReportJob,
    WalkForwardJob,
)
from quant_lab.terminal.security import authorize
from quant_lab.terminal.storage import utcnow

ADAPTER = TypeAdapter(JobRequest)


def _worker(pipe, request, payload, timeout):
    def blocked(*args, **kwargs):
        raise RuntimeError("Research workers cannot contact network services")

    socket.socket.connect = blocked
    socket.create_connection = blocked
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (timeout, timeout + 1))
        resource.setrlimit(resource.RLIMIT_NOFILE, (512, 512))
        job = ADAPTER.validate_python(request)
        artifact = None
        if isinstance(job, BacktestJob):
            data = HistoricalDataset.model_validate(payload["dataset"])
            result = evaluate_experiment(data, job.experiment, driver=job.driver).model_dump(
                mode="json"
            )
        elif isinstance(job, MonteCarloJob):
            result = monte_carlo(
                job.observations, job.config, adverse_return_shock=job.adverse_return_shock
            )
        elif isinstance(job, WalkForwardJob):
            result = {"folds": evaluate_walk_forward(job.request)}
        elif isinstance(job, RankJob):
            q = job.request
            result = recommend(
                q.candidates,
                q.regime,
                q.account,
                q.portfolio,
                q.markets,
                RiskEngine(q.risk_limits),
                q.scoring,
                q.at,
            )
        elif isinstance(job, ReportJob):
            backtest = BacktestResult.model_validate(payload["backtest"])
            if backtest.data_export_policy == "local_only":
                raise ValueError("Report artifact needs licensed derived export permission")
            benchmark = (
                BacktestResult.model_validate(payload["benchmark"])
                if payload.get("benchmark")
                else None
            )
            result, artifact = quantstats_report(backtest, benchmark, html=True)
        else:
            raise ValueError("Unsupported fixed research operation")
        wire = {"ok": True, "result": result, "artifact": artifact}
        if (
            len(canonical(result)) > 12_000_000
            or artifact is not None
            and len(artifact) > 20_000_000
        ):
            raise ValueError("Research output exceeds the resource limit")
        pipe.send(wire)
    except Exception:
        pipe.send(
            {
                "ok": False,
                "error": "Research job failed; check inputs and sample requirements",
            }
        )
    finally:
        pipe.close()


class JobRunner:
    def __init__(self, store, config):
        self.store, self.config = store, config
        self.stop = threading.Event()
        self.thread = None
        self.process = None

    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self):
        with self.store.connection() as db:
            db.execute(
                "UPDATE jobs SET status='interrupted',error='Server restarted; "
                "create an explicit retry',finished_at=? "
                "WHERE status IN ('running','canceling')",
                (utcnow().isoformat(),),
            )
        self.thread = threading.Thread(target=self._loop, name="quant-research-worker", daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
        if self.process and self.process.is_alive():
            self.process.terminate()
        if self.thread:
            self.thread.join(timeout=5)
        if self.process and self.process.is_alive():
            self.process.kill()
            self.process.join(timeout=1)

    def _loop(self):
        while not self.stop.is_set():
            try:
                self.store.purge_expired()
                if not self.run_one():
                    self.stop.wait(0.1)
            except Exception:
                self.stop.wait(0.2)

    def run_one(self):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT id,owner,request FROM jobs WHERE status='queued' ORDER BY "
                "created_at LIMIT 1"
            ).fetchone()
            if row is None:
                return False
            key, owner, wire = row
            db.execute(
                "UPDATE jobs SET status='running',progress=.05,started_at=? WHERE id=?",
                (utcnow().isoformat(), key),
            )
        user = {"user_id": owner, "role": owner}
        try:
            request = json.loads(wire)
            job = ADAPTER.validate_python(request)
            payload = {}
            if isinstance(job, BacktestJob):
                dataset = self.store.dataset(job.dataset_id, user)
                payload["dataset"] = dataset.model_dump(mode="json")
            if isinstance(job, ReportJob):
                backtest = self.store.job(job.backtest_job_id, user)
                if backtest["status"] != "succeeded" or backtest["operation"] != "backtest":
                    raise ValueError("Completed owned backtest required")
                payload["backtest"] = backtest["result"]
                if job.benchmark_job_id:
                    benchmark = self.store.job(job.benchmark_job_id, user)
                    if benchmark["status"] != "succeeded" or benchmark["operation"] != "backtest":
                        raise ValueError("Benchmark unavailable")
                    payload["benchmark"] = benchmark["result"]
            ctx = multiprocessing.get_context("spawn")
            parent, child = ctx.Pipe(duplex=False)
            self.process = ctx.Process(
                target=_worker,
                args=(child, request, payload, self.config.job_timeout_seconds),
                daemon=True,
            )
            self.process.start()
            child.close()
            started = time.monotonic()
            message = None
            status = None
            while True:
                self.store.purge_expired()
                with self.store.connection() as db:
                    cancel = db.execute(
                        "SELECT cancel_requested FROM jobs WHERE id=?", (key,)
                    ).fetchone()[0]
                if cancel or self.stop.is_set():
                    status = "canceled" if cancel else "interrupted"
                    break
                if time.monotonic() - started > self.config.job_timeout_seconds:
                    status = "timed_out"
                    break
                if parent.poll(0.05):
                    try:
                        message = parent.recv()
                    except EOFError:
                        pass
                    break
                if not self.process.is_alive():
                    break
            if self.process.is_alive():
                self.process.join(timeout=0.2)
                if self.process.is_alive():
                    self.process.terminate()
            self.process.join(timeout=1)
            if self.process.is_alive():
                self.process.kill()
                self.process.join(timeout=1)
            parent.close()
            if status:
                self._finish(key, status, None, "Research job stopped without publishing a result")
            elif message and message["ok"]:
                result = message["result"]
                artifact = None
                if message.get("artifact"):
                    artifact = self.store.add_artifact(
                        owner, message["artifact"], "text/html", "QuantStats Lumi report"
                    )
                    result["artifact_id"] = artifact
                published = self._finish(
                    key, "succeeded", result, None, owner=owner, operation=job.operation
                )
                if artifact and not published:
                    with self.store.connection() as db:
                        db.execute("DELETE FROM artifacts WHERE id=?", (artifact,))
            else:
                self._finish(
                    key,
                    "failed",
                    None,
                    message.get("error") if message else "Research worker exited without a result",
                )
        except Exception:
            self._finish(
                key,
                "failed",
                None,
                "Research inputs or data are unavailable; no result was published",
            )
        finally:
            self.process = None
        return True

    def _finish(self, key, status, result, error, *, owner=None, operation=None):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute(
                "SELECT cancel_requested,status FROM jobs WHERE id=?", (key,)
            ).fetchone()
            retention = db.execute(
                "SELECT expires_at FROM job_retention WHERE job_id=?", (key,)
            ).fetchone()
            if current is None:
                return False
            if retention and retention[0] <= utcnow().isoformat():
                status, result, error = "expired", None, "Licensed snapshot retention expired"
                db.execute("UPDATE jobs SET request='{}' WHERE id=?", (key,))
            elif current[0] or current[1] in {"canceling", "canceled"}:
                status, result, error = "canceled", None, "Job canceled without publishing a result"
            if status == "succeeded":
                item = uuid4().hex
                db.execute(
                    "INSERT INTO workspace VALUES(?,?,?,?,?,?,?,?)",
                    (
                        item,
                        owner,
                        "research" if operation == "backtest" else "experiment",
                        operation + " — " + key[:8],
                        canonical(["job", operation]),
                        0,
                        canonical(result),
                        utcnow().isoformat(),
                    ),
                )
                db.execute("UPDATE job_retention SET workspace_id=? WHERE job_id=?", (item, key))
            db.execute(
                "UPDATE jobs SET status=?,progress=?,result=?,error=?,finished_at=? WHERE id=?",
                (
                    status,
                    1 if status == "succeeded" else 0,
                    canonical(result) if result is not None else None,
                    error,
                    utcnow().isoformat(),
                    key,
                ),
            )
        return status == "succeeded"


def create_job(store, config, user, body, idempotency):
    if not idempotency or not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", idempotency):
        raise HTTPException(422, "An explicit 8–80 character idempotency key is required")
    body = ADAPTER.validate_python(body.model_dump(mode="json"))
    if (
        isinstance(body, MonteCarloJob)
        and body.config.simulations * body.config.horizon > 2_000_000
    ):
        raise HTTPException(422, "Simulation paths exceed the local resource envelope")
    if isinstance(body, RankJob) and (
        len(body.request.candidates) > 100 or len(body.request.markets) > 100
    ):
        raise HTTPException(422, "Ranking exceeds the bounded research envelope")
    if isinstance(body, BacktestJob):
        data = store.dataset(body.dataset_id, user)
        if (
            len(body.experiment.timestamps) > 500
            or len(body.experiment.orders) > 1000
            or len(data.events) > 30000
        ):
            raise HTTPException(422, "Backtest exceeds this terminal's bounded research envelope")
    if isinstance(body, WalkForwardJob):
        from math import prod

        if (
            len(body.request.samples) > 5000
            or len(body.request.folds) > 20
            or prod(len(v) for v in body.request.grid.values()) > 200
        ):
            raise HTTPException(422, "Walk-forward grid exceeds the local limit")
    if isinstance(body, ReportJob):
        store.job(body.backtest_job_id, user)
    wire = body.model_dump(mode="json")
    digest = fingerprint(wire)
    with store.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        old = db.execute(
            "SELECT id,request_hash FROM jobs WHERE owner=? AND idempotency=?",
            (user["user_id"], idempotency),
        ).fetchone()
        if old:
            if old[1] != digest:
                raise HTTPException(409, "Idempotency key belongs to a different request")
            key = old[0]
        else:
            count = db.execute(
                "SELECT count(*) FROM jobs WHERE status IN ('queued','running','canceling')"
            ).fetchone()[0]
            if count >= config.maximum_queued_jobs:
                raise HTTPException(429, "Research queue is full")
            key = uuid4().hex
            db.execute(
                "INSERT INTO "
                "jobs(id,owner,operation,request,request_hash,idempotency,"
                "status,progress,created_at) "
                "VALUES(?,?,?,?,?,?,'queued',0,?)",
                (
                    key,
                    user["user_id"],
                    body.operation,
                    canonical(wire),
                    digest,
                    idempotency,
                    utcnow().isoformat(),
                ),
            )
            if isinstance(body, RankJob):
                db.execute(
                    "INSERT INTO job_retention VALUES(?,?,NULL)",
                    (
                        key,
                        (utcnow() + timedelta(hours=body.retention_hours)).isoformat(),
                    ),
                )
    return store.job(key, user)


def install_job_routes(app, envelope):
    @app.post("/api/v1/jobs", response_model=None, status_code=202)
    def submit(body: JobRequest, request: Request):
        user = authorize(request, write=True)
        return envelope(
            request,
            create_job(
                app.state.store,
                app.state.config,
                user,
                body,
                request.headers.get("idempotency-key"),
            ),
        )

    @app.post("/api/v1/backtests", response_model=None, status_code=202)
    def submit_backtest(body: BacktestJob, request: Request):
        return submit(body, request)

    @app.get("/api/v1/jobs")
    def jobs(request: Request):
        user = authorize(request)
        with app.state.store.connection() as db:
            rows = db.execute(
                "SELECT id,operation,status,progress,created_at,finished_at,error FROM jobs "
                "WHERE owner=? OR ?='admin' ORDER BY created_at DESC LIMIT 100",
                (user["user_id"], user["role"]),
            ).fetchall()
        return envelope(
            request,
            [
                dict(
                    zip(
                        (
                            "id",
                            "operation",
                            "status",
                            "progress",
                            "created_at",
                            "finished_at",
                            "error",
                        ),
                        r,
                        strict=True,
                    )
                )
                for r in rows
            ],
        )

    @app.get("/api/v1/jobs/{job_id}")
    def job(job_id: str, request: Request):
        return envelope(request, app.state.store.job(job_id, authorize(request)))

    @app.post("/api/v1/jobs/{job_id}/cancel")
    def cancel(job_id: str, request: Request):
        user = authorize(request, write=True)
        current = app.state.store.job(job_id, user)
        with app.state.store.connection() as db:
            if current["status"] in {"queued", "running", "canceling"}:
                db.execute(
                    "UPDATE jobs SET status=CASE WHEN status='queued' THEN 'canceled' "
                    "ELSE 'canceling' END,cancel_requested=1,"
                    "finished_at=CASE WHEN status='queued' THEN ? ELSE finished_at END "
                    "WHERE id=? AND status IN ('queued','running','canceling')",
                    (utcnow().isoformat(), job_id),
                )
        return envelope(request, app.state.store.job(job_id, user))
