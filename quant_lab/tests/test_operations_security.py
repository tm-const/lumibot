"""Defensive regressions for our own API; no external security targets."""

import asyncio

from fastapi.testclient import TestClient

from quant_lab.terminal.api import create_app
from quant_lab.tests.test_operations import config


def test_validation_does_not_echo_untrusted_field_names(tmp_path):
    app = create_app(config(tmp_path, origin="http://testserver", worker_enabled=False))
    with TestClient(app) as client:
        marker = "synthetic-sensitive-key-never-echo"
        reply = client.post("/api/v1/auth/login", json={marker: marker})
        assert reply.status_code == 422
        assert marker not in reply.text
        assert reply.json()["error"]["fields"] == ["body"]


def test_request_deadline_returns_correlated_safe_error(tmp_path):
    app = create_app(
        config(
            tmp_path, origin="http://testserver", worker_enabled=False, request_timeout_seconds=1
        )
    )

    @app.get("/api/v1/test-slow")
    async def slow():
        await asyncio.sleep(5)
        return {"unexpected": True}

    app.router.routes.insert(0, app.router.routes.pop())
    with TestClient(app) as client:
        reply = client.get("/api/v1/test-slow")
        assert reply.status_code == 504
        assert reply.json()["request_id"] == reply.headers["x-request-id"]
        assert reply.headers["cache-control"] == "no-store"


def test_audit_storage_loss_fails_closed_without_recreating_database(tmp_path):
    app = create_app(config(tmp_path, origin="http://testserver", worker_enabled=False))
    store = app.state.store
    with TestClient(app) as client:
        saved = tmp_path / "saved.sqlite3"
        store.path.rename(saved)
        try:
            reply = client.get("/api/v1/system/health")
            assert reply.status_code == 503
            assert not store.path.exists()
            assert reply.headers["x-content-type-options"] == "nosniff"
            assert str(tmp_path) not in reply.text
        finally:
            saved.rename(store.path)


def test_backtest_retention_inherits_source_and_report_cannot_extend_it(terminal, bundle):
    app, client = terminal
    data, spec, _ = bundle
    reply = client.post(
        "/api/v1/jobs",
        json={
            "operation": "backtest",
            "dataset_id": data.dataset_id,
            "experiment": spec.model_dump(mode="json"),
        },
        headers={"Idempotency-Key": "retention-backtest"},
    )
    assert reply.status_code == 202, reply.text
    key = reply.json()["data"]["id"]
    report = client.post(
        "/api/v1/jobs",
        json={"operation": "report", "backtest_job_id": key},
        headers={"Idempotency-Key": "retention-report"},
    )
    assert report.status_code == 202, report.text
    with app.state.store.connection() as db:
        expires = db.execute(
            "SELECT expires_at FROM datasets WHERE id=?", (data.dataset_id,)
        ).fetchone()[0]
        assert {r[0] for r in db.execute("SELECT expires_at FROM job_retention")} == {expires}


pytest_plugins = ["quant_lab.tests.test_terminal"]
