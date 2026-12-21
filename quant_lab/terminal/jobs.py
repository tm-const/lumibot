"""Single-host durable bounded jobs with isolated processes, cancellation and no broker I/O."""

import json
import multiprocessing
import os
import re
import socket
import sys
import threading
import time
from datetime import UTC, timedelta
from pathlib import Path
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
    AllocationJob,
    BacktestJob,
    DiscoveryJob,
    DriftJob,
    FactorJob,
    FeatureJob,
    JobRequest,
    MLJob,
    MonteCarloJob,
    OptionsComparisonJob,
    RankJob,
    ReportJob,
    StatisticsJob,
    StressJob,
    TemporalJob,
    WalkForwardJob,
)
from quant_lab.terminal.security import authorize
from quant_lab.terminal.storage import utcnow

ADAPTER = TypeAdapter(JobRequest)
DATASET_RESEARCH = (
    FeatureJob,
    MLJob,
    DiscoveryJob,
    StatisticsJob,
    TemporalJob,
    DriftJob,
    OptionsComparisonJob,
)


def _worker(pipe, request, payload, timeout):
    permitted = {
        "PATH",
        "LANG",
        "LC_ALL",
        "TZ",
        "PYTHON_DOTENV_DISABLED",
        "LUMIBOT_DISABLE_DOTENV",
        "LUMIBOT_CACHE_FOLDER",
        "MPLCONFIGDIR",
        "XDG_CACHE_HOME",
        "OPENBLAS_NUM_THREADS",
        "OMP_NUM_THREADS",
        "MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    }
    clean = {k: v for k, v in os.environ.items() if k in permitted}
    home = Path(clean.get("LUMIBOT_CACHE_FOLDER", ".cache/lumibot")).parent / "worker-home"
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    clean["HOME"] = str(home)
    os.environ.clear()
    os.environ.update(clean)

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
        elif isinstance(job, (DATASET_RESEARCH + (AllocationJob, FactorJob, StressJob))):
            result = _quantitative_worker(job, payload)
            from quant_lab.research.provenance import quantitative_identity

            result["research_provenance"] = {
                **quantitative_identity(),
                "request_id": fingerprint(job),
                "data_basis": "retained_dataset"
                if isinstance(job, DATASET_RESEARCH)
                else "explicitly_supplied_research_observations_or_scenarios",
            }
            usage = resource.getrusage(resource.RUSAGE_SELF)
            result["worker_metrics"] = {
                "cpu_seconds": usage.ru_utime + usage.ru_stime,
                "peak_resident_bytes": usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024),
            }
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


def _quantitative_worker(job, payload):
    from quant_lab.research.allocation import allocate
    from quant_lab.research.datasets import build_features, build_labels, feature_summary
    from quant_lab.research.discovery import discover
    from quant_lab.research.factors import factor_research
    from quant_lab.research.ml import run_ml
    from quant_lab.research.monitoring import model_diagnostics
    from quant_lab.research.regimes import RegimeObservation, RegimeStudy, compare_regimes
    from quant_lab.research.statistics import (
        ForecastRequest,
        StatisticalRequest,
        statistical_research,
        temporal_baselines,
    )

    if isinstance(job, AllocationJob):
        return allocate(job.request)
    if isinstance(job, FactorJob):
        return factor_research(job.request)
    if isinstance(job, StressJob):
        from quant_lab.terminal.services import scenario

        return scenario(job.request)
    data = HistoricalDataset.model_validate(payload["dataset"])
    if isinstance(job, OptionsComparisonJob):
        from quant_lab.terminal.quantitative import options_research

        return options_research(data, job)
    if isinstance(job, MLJob):
        return run_ml(data, job.plan)
    if isinstance(job, DiscoveryJob):
        return discover(data, job.plan)
    if isinstance(job, DriftJob):
        return model_diagnostics(
            payload["model"],
            data,
            job.features,
            mean_shift=job.maximum_standardized_mean_shift,
            missing_fraction=job.maximum_missing_fraction,
            age_days=job.maximum_training_age_days,
        )
    frame = build_features(data, job.config if isinstance(job, FeatureJob) else job.features)
    if isinstance(job, FeatureJob):
        return {
            "frame": frame.model_dump(mode="json"),
            "frame_id": frame.frame_id,
            "summary": feature_summary(frame),
            "labels": build_labels(data, frame, job.label) if job.label else None,
            "execution_eligible": False,
        }
    if any(any(v is None for v in r.values) for r in frame.rows):
        raise ValueError("Statistical/temporal research requires complete declared inputs")
    if isinstance(job, StatisticsJob):
        return {
            "feature_frame_id": frame.frame_id,
            "statistics": statistical_research(
                StatisticalRequest(
                    x=tuple(r.values[0] for r in frame.rows),
                    y=tuple(r.values[1] for r in frame.rows)
                    if len(frame.config.features) == 2
                    else None,
                    seed=job.seed,
                    block_length=job.block_length,
                    hac_lags=job.hac_lags,
                    bootstrap_samples=job.bootstrap_samples,
                )
            ),
        }
    if isinstance(job, TemporalJob):
        values = tuple(r.values[0] for r in frame.rows)
        forecast = temporal_baselines(
            ForecastRequest(
                returns=values[: job.training_observations],
                ar_lags=job.ar_lags,
                steps=job.steps,
                ewma_decay=job.ewma_decay,
                periods_per_year=job.features.periods_per_year,
            )
        )
        regimes = compare_regimes(
            RegimeStudy(
                observations=tuple(
                    RegimeObservation(
                        at=r.at, available_at=r.feature_available_at, simple_return=r.values[0]
                    )
                    for r in frame.rows
                ),
                training_observations=job.training_observations,
                window=job.window,
                clusters=job.clusters,
                seed=job.seed,
            )
        )
        return {
            "forecast_training_prefix_only": forecast,
            "regimes": regimes,
            "feature_frame_id": frame.frame_id,
            "execution_eligible": False,
        }
    raise ValueError("Unsupported fixed quantitative operation")


class JobRunner:
    def __init__(self, store, config):
        self.store, self.config = store, config
        self.stop = threading.Event()
        self.thread = None
        self.process = None
        self.lease = None
        self.instance = uuid4().hex
        self.last_heartbeat = 0.0
        self.last_schedule_tick = 0.0

    def heartbeat(self, state="idle", active_job=None, *, force=False):
        if not force and time.monotonic() - self.last_heartbeat < 2:
            return
        with self.store.connection() as db:
            prior = db.execute(
                "SELECT instance FROM worker_health WHERE name='research'"
            ).fetchone()
            owned = self.lease is not None and self.lease.fd is not None
            if prior and prior[0] != self.instance and not owned:
                return
            db.execute(
                "INSERT INTO worker_health VALUES('research',?,?,?,?,NULL) "
                "ON CONFLICT(name) DO UPDATE SET instance=excluded.instance,state=excluded.state,"
                "heartbeat_at=excluded.heartbeat_at,active_job=excluded.active_job,error_category=NULL",
                (self.instance, state, utcnow().isoformat(), active_job),
            )
        self.last_heartbeat = time.monotonic()

    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self):
        if self.running:
            return
        from quant_lab.operations.locks import StateLease

        self.lease = StateLease(self.store.directory, "research-worker")
        self.lease.__enter__()
        try:
            with self.store.connection() as db:
                db.execute(
                    "UPDATE jobs SET status='interrupted',error='Server restarted; "
                    "create an explicit retry',finished_at=? "
                    "WHERE status IN ('running','canceling')",
                    (utcnow().isoformat(),),
                )
                db.execute(
                    "UPDATE schedule_runs SET status='interrupted',reason="
                    "'Explicit retry required after restart' WHERE status='claimed'"
                )
            self.heartbeat(force=True)
            self.thread = threading.Thread(
                target=self._loop, name="quant-research-worker", daemon=True
            )
            self.thread.start()
        except Exception:
            self.lease.__exit__()
            self.lease = None
            raise

    def close(self):
        self.stop.set()
        if self.process and self.process.is_alive():
            self.process.terminate()
        if self.thread:
            self.thread.join(timeout=5)
        if self.process and self.process.is_alive():
            self.process.kill()
            self.process.join(timeout=1)
        try:
            self.heartbeat("stopped", force=True)
        finally:
            if self.lease:
                self.lease.__exit__()
                self.lease = None

    def _loop(self):
        while not self.stop.is_set():
            try:
                self.heartbeat()
                self.store.purge_expired()
                operations = getattr(self.store, "operations", None)
                if operations:
                    operations.maintenance()
                if time.monotonic() - self.last_schedule_tick >= 1:
                    from quant_lab.operations.scheduling import tick

                    tick(self.store, self.config)
                    self.last_schedule_tick = time.monotonic()
                if not self.run_one():
                    self.stop.wait(0.1)
            except Exception:
                self.stop.wait(0.2)

    def run_one(self):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            paused = db.execute(
                "SELECT value FROM operation_settings WHERE name='research_paused'"
            ).fetchone()
            if paused and paused[0] == "true":
                return False
            row = db.execute(
                "SELECT id,owner,request FROM jobs WHERE status='queued' ORDER BY "
                "priority DESC,created_at,id LIMIT 1"
            ).fetchone()
            if row is None:
                return False
            key, owner, wire = row
            db.execute(
                "UPDATE jobs SET status='running',progress=.05,started_at=? WHERE id=?",
                (utcnow().isoformat(), key),
            )
        user = {"user_id": owner, "role": owner}
        self.heartbeat("running", key, force=True)
        try:
            request = json.loads(wire)
            job = ADAPTER.validate_python(request)
            payload = {}
            if isinstance(job, (BacktestJob, *DATASET_RESEARCH)):
                dataset = self.store.dataset(job.dataset_id, user)
                payload["dataset"] = dataset.model_dump(mode="json")
            if isinstance(job, DriftJob):
                model = self.store.job(job.model_id, user)
                if model["operation"] != "model_training" or model["status"] != "succeeded":
                    raise ValueError("Completed owned model experiment required")
                payload["model"] = model["result"]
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
                self.heartbeat("running", key)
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
            self.heartbeat(force=True)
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
                exposure = db.execute(
                    "SELECT reused,start_at,end_at FROM research_holdouts WHERE job_id=?", (key,)
                ).fetchone()
                if exposure:
                    result["holdout_exposure"] = {
                        "reused": bool(exposure[0]),
                        "start": exposure[1],
                        "end": exposure[2],
                        "qualification": "previously_exposed"
                        if exposure[0]
                        else "first_recorded_access",
                    }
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


def create_job(store, config, user, body, idempotency, *, priority=0):
    if type(priority) is not int or not 0 <= priority <= 9:
        raise HTTPException(422, "Priority must be between 0 and 9")
    if priority and user["role"] != "admin":
        raise HTTPException(403, "Administrator permission required for elevated priority")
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
    if isinstance(body, DATASET_RESEARCH):
        data = store.dataset(body.dataset_id, user)
        if len(data.events) > 30000:
            raise HTTPException(422, "Dataset exceeds the bounded research envelope")
    if isinstance(body, StatisticsJob) and len(body.features.features) > 2:
        raise HTTPException(422, "Statistics requires one or two declared features")
    if isinstance(body, TemporalJob) and body.features.features != ("return_1",):
        raise HTTPException(422, "Temporal comparison requires explicitly declared simple returns")
    if isinstance(body, DriftJob):
        model = store.job(body.model_id, user)
        if model["operation"] != "model_training" or model["status"] != "succeeded":
            raise HTTPException(422, "Completed owned model required")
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
    digest = fingerprint(wire if priority == 0 else {"request": wire, "priority": priority})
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
            paused = db.execute(
                "SELECT value FROM operation_settings WHERE name='research_paused'"
            ).fetchone()
            if paused and paused[0] == "true":
                raise HTTPException(409, "Research queue is administratively paused")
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
            db.execute("UPDATE jobs SET priority=? WHERE id=?", (priority, key))
            if isinstance(body, (MLJob, DiscoveryJob)) and body.plan.evaluate_test:
                if isinstance(body, MLJob):
                    start, end = body.plan.split.calibration_end, body.plan.split.test_end
                else:
                    start, end = body.plan.fold.validation_end, body.plan.fold.test_end
                start, end = (v.astimezone(UTC).isoformat() for v in (start, end))
                symbol = body.plan.features.symbol
                reused = (
                    db.execute(
                        "SELECT 1 FROM research_holdouts WHERE owner=? AND symbol=? "
                        "AND start_at<? AND end_at>? LIMIT 1",
                        (user["user_id"], symbol, end, start),
                    ).fetchone()
                    is not None
                )
                if reused and not body.plan.acknowledge_reused_holdout:
                    raise HTTPException(
                        409,
                        "Final test overlaps a previously reserved holdout; "
                        "explicitly acknowledge that it is no longer untouched",
                    )
                db.execute(
                    "INSERT INTO research_holdouts VALUES(?,?,?,?,?,?,?)",
                    (key, user["user_id"], symbol, start, end, body.dataset_id, int(reused)),
                )
            if isinstance(body, (RankJob, AllocationJob, FactorJob, StressJob)):
                db.execute(
                    "INSERT INTO job_retention VALUES(?,?,NULL)",
                    (
                        key,
                        (utcnow() + timedelta(hours=body.retention_hours)).isoformat(),
                    ),
                )
            elif isinstance(body, (BacktestJob, *DATASET_RESEARCH)):
                expires = db.execute(
                    "SELECT expires_at FROM datasets WHERE id=?", (body.dataset_id,)
                ).fetchone()[0]
                if isinstance(body, DriftJob):
                    parent = db.execute(
                        "SELECT expires_at FROM job_retention WHERE job_id=?", (body.model_id,)
                    ).fetchone()
                    if parent:
                        expires = min(expires, parent[0])
                if expires <= utcnow().isoformat():
                    raise HTTPException(409, "Source retention has expired")
                db.execute("INSERT INTO job_retention VALUES(?,?,NULL)", (key, expires))
            elif isinstance(body, ReportJob):
                parent = db.execute(
                    "SELECT expires_at FROM job_retention WHERE job_id=?", (body.backtest_job_id,)
                ).fetchone()
                expires = parent[0] if parent else (utcnow() + timedelta(hours=24)).isoformat()
                if expires <= utcnow().isoformat():
                    raise HTTPException(409, "Source retention has expired")
                db.execute("INSERT INTO job_retention VALUES(?,?,NULL)", (key, expires))
            else:
                # Supplied return series also require a bounded persistence window.
                db.execute(
                    "INSERT INTO job_retention VALUES(?,?,NULL)",
                    (key, (utcnow() + timedelta(hours=24)).isoformat()),
                )
    return store.job(key, user)


def install_job_routes(app, envelope):
    from typing import Annotated

    from fastapi import Query

    @app.post("/api/v1/jobs", response_model=None, status_code=202)
    def submit(body: JobRequest, request: Request, priority: Annotated[int, Query(ge=0, le=9)] = 0):
        user = authorize(request, write=True)
        return envelope(
            request,
            create_job(
                app.state.store,
                app.state.config,
                user,
                body,
                request.headers.get("idempotency-key"),
                priority=priority,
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
