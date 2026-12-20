"""Controlled replay follows the existing backtest engine and fails closed on restarts."""

import pytest

pytest_plugins = ["quant_lab.tests.test_terminal"]


def test_controlled_replay_matches_backend_and_duplicate_step_cannot_advance(terminal):
    from quant_lab.terminal.services import demo_bundle

    app, client = terminal
    data, spec, expected = demo_bundle()
    wire = {
        "dataset_id": data.dataset_id,
        "title": "Replay qualification",
        "experiment": spec.model_dump(mode="json"),
    }
    created = client.post(
        "/api/v1/replay", json=wire, headers={"Idempotency-Key": "deterministic-replay"}
    )
    assert created.status_code == 201, created.text
    replay = created.json()["data"]
    assert replay["status"] == "paused" and not replay["broker_submission"]
    key = replay["id"]
    first = client.post(
        f"/api/v1/replay/{key}/control", json={"action": "step", "expected_cursor": 0, "steps": 2}
    )
    assert first.status_code == 200, first.text
    assert first.json()["data"]["cursor"] == 2
    duplicate = client.post(
        f"/api/v1/replay/{key}/control", json={"action": "step", "expected_cursor": 0}
    )
    assert duplicate.status_code == 409
    result = client.post(
        f"/api/v1/replay/{key}/control", json={"action": "step", "expected_cursor": 2, "steps": 20}
    ).json()["data"]
    assert result["status"] == "completed", result
    assert result["result"]["performance"] == expected.performance
    assert result["result"]["trades"] == [t.model_dump(mode="json") for t in expected.trades]
    assert (
        client.post(
            f"/api/v1/replay/{key}/control",
            json={"action": "resume", "expected_cursor": result["cursor"]},
        ).status_code
        == 409
    )
    from fastapi.testclient import TestClient

    from quant_lab.tests.test_terminal import VIEWER

    with TestClient(app) as viewer:
        login = viewer.post(
            "/api/v1/auth/login", json={"token": VIEWER}, headers={"Origin": "http://testserver"}
        )
        assert login.status_code == 200
        assert viewer.get(f"/api/v1/replay/{key}").status_code == 404
        denied = viewer.post(
            f"/api/v1/replay/{key}/control",
            json={"action": "resume", "expected_cursor": result["cursor"]},
            headers={"Origin": "http://testserver", "X-CSRF-Token": login.json()["data"]["csrf"]},
        )
        assert denied.status_code == 403


def test_restart_pauses_runner_and_account_environment_cannot_be_changed(terminal):
    from quant_lab.terminal.api import create_app
    from quant_lab.terminal.services import demo_bundle
    from quant_lab.terminal.testing import ReplayInput

    app, client = terminal
    data, spec, _ = demo_bundle()
    wire = {
        "dataset_id": data.dataset_id,
        "title": "Internal forward fixture",
        "environment": "internal_forward",
        "experiment": spec.model_dump(mode="json"),
    }
    with pytest.raises(ValueError):
        ReplayInput.model_validate({**wire, "environment": "live"})
    first = client.post(
        "/api/v1/replay", json=wire, headers={"Idempotency-Key": "restart-session"}
    ).json()["data"]
    client.post(
        f"/api/v1/replay/{first['id']}/control", json={"action": "resume", "expected_cursor": 0}
    )
    create_app(app.state.config)
    with app.state.store.connection() as db:
        assert (
            db.execute("SELECT status FROM testing_sessions WHERE id=?", (first["id"],)).fetchone()[
                0
            ]
            == "paused"
        )
    environments = client.get("/api/v1/testing").json()["data"]
    assert not environments["live_trading"]
    assert all(not e["external_orders"] for e in environments["environments"])
