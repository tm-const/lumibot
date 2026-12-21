"""Durable calendar-aware research scheduling; no order, shell, URL or provider task."""

import json
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, model_validator

from quant_lab.data.models import Record
from quant_lab.execution.domain import canonical, fingerprint
from quant_lab.risk.market import session
from quant_lab.terminal.storage import utcnow


class ScheduleInput(Record):
    title: str = Field(min_length=1, max_length=120)
    request: dict
    timezone: str = Field(default="America/New_York", max_length=80)
    wall_time: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    weekday: int | None = Field(default=None, ge=0, le=6, strict=True)
    market_sessions_only: bool = True
    enabled: bool = False

    @model_validator(mode="after")
    def fixed_research(self):
        from quant_lab.terminal.jobs import ADAPTER, DATASET_RESEARCH
        from quant_lab.terminal.schemas import DiscoveryJob, DriftJob, MLJob

        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Supported IANA time zone required") from None
        job = ADAPTER.validate_python(self.request)
        if not isinstance(job, DATASET_RESEARCH):
            raise ValueError("Schedules require an owned retained-dataset research operation")
        if isinstance(job, (MLJob, DiscoveryJob)) and job.plan.evaluate_test:
            raise ValueError("Scheduled research cannot consume a final holdout")
        if isinstance(job, DriftJob):
            # The existing model/dataset guards still apply when the job is enqueued/run.
            pass
        return self


def next_occurrence(spec: ScheduleInput, after):
    if after.tzinfo is None:
        raise ValueError("Aware schedule clock required")
    zone = ZoneInfo(spec.timezone)
    clock = time.fromisoformat(spec.wall_time)
    for offset in range(370):
        day = after.astimezone(zone).date() + timedelta(days=offset)
        if spec.weekday is not None and day.weekday() != spec.weekday:
            continue
        candidate = datetime.combine(day, clock, zone)
        utc = candidate.astimezone(UTC)
        # Skip nonexistent spring times; one fold only prevents fall-back duplicates.
        if utc.astimezone(zone).replace(tzinfo=None) != candidate.replace(tzinfo=None):
            continue
        market_day = utc.astimezone(ZoneInfo("America/New_York")).date()
        if spec.market_sessions_only and session(market_day)[1] is None:
            continue
        if utc > after:
            return utc
    raise ValueError("No covered schedule occurrence")


def create_schedule(store, user, spec: ScheduleInput, *, now=None):
    from uuid import uuid4

    from fastapi import HTTPException

    from quant_lab.terminal.jobs import ADAPTER
    from quant_lab.terminal.schemas import DriftJob

    spec = ScheduleInput.model_validate_json(spec.model_dump_json())
    job = ADAPTER.validate_python(spec.request)
    store.dataset(job.dataset_id, user)
    now = now or utcnow()
    key = uuid4().hex
    with store.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        count = db.execute(
            "SELECT count(*) FROM research_schedules WHERE owner=?", (user["user_id"],)
        ).fetchone()[0]
        if count >= 20:
            raise HTTPException(409, "This workspace's schedule limit is reached")
        expires = db.execute(
            "SELECT expires_at FROM datasets WHERE id=?", (job.dataset_id,)
        ).fetchone()[0]
        if isinstance(job, DriftJob):
            store.job(job.model_id, user)
            parent = db.execute(
                "SELECT expires_at FROM job_retention WHERE job_id=?", (job.model_id,)
            ).fetchone()
            if parent:
                expires = min(expires, parent[0])
        db.execute(
            "INSERT INTO research_schedules VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                key,
                user["user_id"],
                spec.title,
                "research",
                canonical(spec.request),
                spec.timezone,
                spec.wall_time,
                spec.weekday,
                int(spec.market_sessions_only),
                int(spec.enabled),
                now.isoformat(),
                next_occurrence(spec, now).isoformat(),
                expires,
            ),
        )
    return key


def tick(store, config, *, now=None):
    from quant_lab.terminal.jobs import ADAPTER, create_job

    now = now or utcnow()
    with store.connection() as db:
        rows = db.execute(
            "SELECT id,owner,title,request,timezone,wall_time,weekday,market_only,"
            "next_at,expires_at FROM research_schedules WHERE enabled=1 AND next_at<=? "
            "ORDER BY next_at LIMIT 20",
            (now.isoformat(),),
        ).fetchall()
    for key, owner, title, wire, timezone, clock, weekday, market_only, due, expires in rows:
        spec = ScheduleInput(
            title=title,
            request=json.loads(wire),
            timezone=timezone,
            wall_time=clock,
            weekday=weekday,
            market_sessions_only=bool(market_only),
            enabled=True,
        )
        future = next_occurrence(spec, now).isoformat()
        late = (now - datetime.fromisoformat(due)).total_seconds() > 60
        expired = expires <= now.isoformat()
        with store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute(
                "SELECT enabled,next_at FROM research_schedules WHERE id=?", (key,)
            ).fetchone()
            if current != (1, due):
                continue
            if db.execute(
                "SELECT 1 FROM schedule_runs WHERE schedule_id=? AND slot=?", (key, due)
            ).fetchone():
                continue
            db.execute(
                "INSERT INTO schedule_runs VALUES(?,?,NULL,?,?,?)",
                (
                    key,
                    due,
                    "missed" if late or expired else "claimed",
                    "retention_expired" if expired else "missed_no_catchup" if late else None,
                    now.isoformat(),
                ),
            )
            db.execute(
                "UPDATE research_schedules SET next_at=?,enabled=? WHERE id=?",
                (future, 0 if expired else 1, key),
            )
        if late or expired:
            continue
        try:
            result = create_job(
                store,
                config,
                {"user_id": owner, "role": owner},
                ADAPTER.validate_json(wire),
                "schedule-" + fingerprint([key, due])[:40],
            )
            state, reason, job_id = "enqueued", None, result["id"]
        except Exception:
            state, reason, job_id = "rejected", "inputs_retention_or_queue_unavailable", None
        with store.connection() as db:
            db.execute(
                "UPDATE schedule_runs SET status=?,reason=?,job_id=? "
                "WHERE schedule_id=? AND slot=?",
                (state, reason, job_id, key, due),
            )


def install_schedules(app, envelope):
    from fastapi import Request

    from quant_lab.terminal.security import authorize

    @app.get("/api/v1/ops/schedules")
    def schedules(request: Request):
        user = authorize(request, admin=True)
        with app.state.store.connection() as db:
            rows = db.execute(
                "SELECT id,title,enabled,next_at,expires_at FROM research_schedules "
                "WHERE owner=? ORDER BY created_at DESC",
                (user["user_id"],),
            ).fetchall()
        return envelope(
            request,
            [
                dict(zip(("id", "title", "enabled", "next_at", "expires_at"), r, strict=True))
                for r in rows
            ],
        )

    @app.post("/api/v1/ops/schedules", status_code=201)
    def add(body: ScheduleInput, request: Request):
        user = authorize(request, write=True, admin=True)
        key = create_schedule(app.state.store, user, body)
        return envelope(request, {"id": key, "enabled": body.enabled})

    @app.delete("/api/v1/ops/schedules/{schedule_id}")
    def disable(schedule_id: str, request: Request):
        user = authorize(request, write=True, admin=True)
        with app.state.store.connection() as db:
            db.execute(
                "UPDATE research_schedules SET enabled=0 WHERE id=? AND owner=?",
                (schedule_id, user["user_id"]),
            )
        return envelope(request, {"disabled": True})
