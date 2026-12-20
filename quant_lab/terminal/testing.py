"""Durable controlled replay over the existing Phase 5 engine; no broker access."""

import json
import sqlite3
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException, Request
from pydantic import Field

from quant_lab.backtests.cli import Experiment
from quant_lab.backtests.replay import Replay
from quant_lab.data.models import Record
from quant_lab.execution.domain import canonical, fingerprint
from quant_lab.terminal.security import authorize
from quant_lab.terminal.storage import utcnow


class ReplayInput(Record):
    dataset_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=120)
    environment: Literal["historical_replay", "internal_forward"] = "historical_replay"
    experiment: Experiment


class ReplayControl(Record):
    action: Literal["step", "pause", "resume", "stop"]
    expected_cursor: int = Field(ge=0)
    steps: int = Field(default=1, ge=1, le=20)


def install_testing(app, envelope):
    store = app.state.store
    with store.connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS testing_sessions(
            id TEXT PRIMARY KEY,owner TEXT,title TEXT,environment TEXT,body TEXT,
            status TEXT,cursor INTEGER,result TEXT,error TEXT,created_at TEXT,
            idempotency TEXT,request_hash TEXT,UNIQUE(owner,idempotency))""")
        # Never automatically resume a previously playing experiment after restart.
        db.execute("UPDATE testing_sessions SET status='paused' WHERE status='running'")

    def owned(db, key, user):
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM testing_sessions WHERE id=?", (key,)).fetchone()
        if row is None or not store.allowed(row["owner"], user):
            raise HTTPException(404, "Testing session unavailable")
        return dict(row)

    def payload(row):
        result = dict(row)
        result.pop("idempotency", None)
        result.pop("request_hash", None)
        result["body"] = json.loads(result["body"])
        result["result"] = json.loads(result["result"]) if result["result"] else None
        result["broker_submission"] = False
        return result

    @app.get("/api/v1/testing")
    def environments(request: Request):
        authorize(request)
        return envelope(
            request,
            {
                "environments": [
                    {"id": "offline", "status": "available", "external_orders": False},
                    {"id": "historical_replay", "status": "available", "external_orders": False},
                    {
                        "id": "internal_forward",
                        "status": "retained_data_only",
                        "external_orders": False,
                    },
                    {
                        "id": "alpaca_paper",
                        "status": "blocked",
                        "external_orders": False,
                        "reason": "Equity risk/lifecycle and account acceptance pending",
                    },
                ],
                "paper_endpoint": "https://paper-api.alpaca.markets/v2",
                "live_trading": False,
                "interactive_brokers": "deferred",
            },
        )

    @app.get("/api/v1/replay")
    def sessions(request: Request):
        user = authorize(request)
        with store.connection() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT id,title,environment,status,cursor,created_at FROM testing_sessions "
                "WHERE owner=? OR ?='admin' ORDER BY created_at DESC LIMIT 100",
                (user["user_id"], user["role"]),
            ).fetchall()
        return envelope(request, [dict(r) for r in rows])

    @app.post("/api/v1/replay", status_code=201)
    def create(body: ReplayInput, request: Request):
        user = authorize(request, write=True)
        data = store.dataset(body.dataset_id, user)
        if (
            len(body.experiment.timestamps) > 500
            or len(data.events) > 30000
            or len(body.experiment.orders) > 1000
        ):
            raise HTTPException(422, "Replay exceeds the bounded research envelope")
        if body.experiment.timestamps[-1] > data.created_at:
            raise HTTPException(422, "Replay clock exceeds retained observation coverage")
        identity = request.headers.get("idempotency-key", "")
        if not 8 <= len(identity) <= 80:
            raise HTTPException(422, "Explicit idempotency key required")
        digest = fingerprint(body)
        with store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT id,request_hash FROM testing_sessions WHERE owner=? AND idempotency=?",
                (user["user_id"], identity),
            ).fetchone()
            if prior and prior[1] != digest:
                raise HTTPException(409, "Idempotency key belongs to a different experiment")
            key = prior[0] if prior else uuid4().hex
            if not prior:
                db.execute(
                    "INSERT INTO testing_sessions VALUES(?,?,?,?,?,'paused',0,NULL,NULL,?,?,?)",
                    (
                        key,
                        user["user_id"],
                        body.title,
                        body.environment,
                        canonical(body),
                        utcnow().isoformat(),
                        identity,
                        digest,
                    ),
                )
            row = owned(db, key, user)
        return envelope(request, payload(row))

    @app.get("/api/v1/replay/{session_id}")
    def get(session_id: str, request: Request):
        user = authorize(request)
        with store.connection() as db:
            row = owned(db, session_id, user)
        store.dataset(json.loads(row["body"])["dataset_id"], user)
        return envelope(request, payload(row))

    @app.post("/api/v1/replay/{session_id}/control")
    def control(session_id: str, body: ReplayControl, request: Request):
        user = authorize(request, write=True)
        # Immediate transaction provides one cursor owner across processes/tabs.
        with store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = owned(db, session_id, user)
            if row["cursor"] != body.expected_cursor:
                raise HTTPException(409, "Replay advanced; refresh before another action")
            if row["status"] in {"stopped", "failed", "completed"}:
                raise HTTPException(409, "Terminal session requires a new explicit experiment")
            spec = ReplayInput.model_validate_json(row["body"])
            data = store.dataset(spec.dataset_id, user)
            status, cursor, result, error = row["status"], row["cursor"], row["result"], None
            if body.action in {"pause", "resume", "stop"}:
                status = {"pause": "paused", "resume": "running", "stop": "stopped"}[body.action]
            else:
                cursor = min(cursor + body.steps, len(spec.experiment.timestamps))
                try:
                    # Rebuild from the immutable event/config prefix, never unpickle state.
                    # This also makes restart and repeated-cursor behavior reproducible.
                    replay = Replay(data, spec.experiment.policy)
                    for at in spec.experiment.timestamps[:cursor]:
                        replay.step(at)
                        for order in spec.experiment.orders:
                            if order.created_at == at:
                                replay.submit(order, at)
                    result = canonical(replay.result()) if cursor >= 2 else None
                    if cursor == len(spec.experiment.timestamps):
                        status = "completed"
                except Exception:
                    status, result = "failed", None
                    error = "Replay failed; inputs or marks are unavailable; no result published"
            db.execute(
                "UPDATE testing_sessions SET status=?,cursor=?,result=?,error=? WHERE id=?",
                (status, cursor, result, error, session_id),
            )
            row = owned(db, session_id, user)
        return envelope(request, payload(row))
