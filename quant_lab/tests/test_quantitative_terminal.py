"""Authenticated quantitative jobs, retention, holdout and model boundaries."""

import copy
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from quant_lab.terminal.jobs import _quantitative_worker
from quant_lab.terminal.schemas import DriftJob, MLJob
from quant_lab.terminal.storage import utcnow
from quant_lab.tests.test_terminal import RESEARCHER, VIEWER

pytest_plugins = ["quant_lab.tests.test_terminal"]


def templates(client):
    datasets = client.get("/api/v1/market/datasets").json()["data"]
    key = next(d["id"] for d in datasets if d["title"] == "Daily portfolio research")
    response = client.get(f"/api/v1/features/templates/{key}", params={"symbol": "DEMO"})
    assert response.status_code == 200, response.text
    return response.json()["data"]


def submit(client, body, key=None, endpoint="/api/v1/jobs"):
    return client.post(endpoint, json=body, headers={"Idempotency-Key": key or uuid4().hex})


def test_authenticated_feature_worker_retention_and_export(terminal):
    app, client = terminal
    definitions = client.get("/api/v1/features").json()["data"]
    assert any(d["feature_id"] == "return_1" for d in definitions)
    body = templates(client)["features"]
    created = submit(client, body, endpoint="/api/v1/features")
    assert created.status_code == 202, created.text
    key = created.json()["data"]["id"]
    assert app.state.runner.run_one()
    job = client.get(f"/api/v1/jobs/{key}").json()["data"]
    assert job["status"] == "succeeded", job
    assert job["result"]["summary"]["columns"][0]["missing"] == 0
    with app.state.store.connection() as db:
        expires, workspace = db.execute(
            "SELECT expires_at,workspace_id FROM job_retention WHERE job_id=?", (key,)
        ).fetchone()
        parent_expiry = db.execute(
            "SELECT expires_at FROM datasets WHERE id=?", (body["dataset_id"],)
        ).fetchone()[0]
    assert expires == parent_expiry
    assert client.get(f"/api/v1/research/{workspace}").json()["data"]["retention_protected"]
    assert client.get(f"/api/v1/research/{workspace}/export").status_code == 403
    with app.state.store.connection() as db:
        db.execute(
            "UPDATE job_retention SET expires_at=? WHERE job_id=?",
            ((utcnow() - timedelta(seconds=1)).isoformat(), key),
        )
    app.state.store.purge_expired(force=True)
    assert client.get(f"/api/v1/jobs/{key}").json()["data"]["result"] is None
    assert client.get(f"/api/v1/research/{workspace}").status_code == 404


def test_holdout_reservation_idempotency_overlap_and_restart(terminal):
    app, client = terminal
    body = templates(client)["model_training"]
    body["plan"]["evaluate_test"] = True
    response = submit(client, body, "first-holdout-key")
    assert response.status_code == 202
    assert (
        submit(client, body, "first-holdout-key").json()["data"]["id"]
        == response.json()["data"]["id"]
    )
    assert submit(client, body).status_code == 409
    acknowledged = copy.deepcopy(body)
    acknowledged["plan"]["acknowledge_reused_holdout"] = True
    assert submit(client, acknowledged).status_code == 202
    # Reserving a test keeps its exposure history even when a job is canceled.
    client.post("/api/v1/jobs/" + response.json()["data"]["id"] + "/cancel")
    assert submit(client, body).status_code == 409
    with app.state.store.connection() as db:
        assert db.execute("SELECT reused FROM research_holdouts ORDER BY reused").fetchall() == [
            (0,),
            (1,),
        ]


def test_model_registry_integrity_review_and_monitoring(terminal):
    app, client = terminal
    body = templates(client)["model_training"]
    response = submit(client, body)
    assert response.status_code == 202
    key = response.json()["data"]["id"]
    assert app.state.runner.run_one()
    model = client.get("/api/v1/models/" + key)
    assert model.status_code == 200, model.text
    result = model.json()["data"]["result"]
    assert result["artifact_checksum"]
    assert (
        client.post(
            f"/api/v1/models/{key}/review",
            json={"state": "approved_paper_testing", "note": "Insufficient qualification"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/v1/models/{key}/review",
            json={"state": "rejected", "note": "No strategy replay or independent risk review"},
        ).status_code
        == 200
    )
    assert client.get("/api/v1/models").json()["data"][0]["state"] == "rejected"
    data = app.state.store.dataset(body["dataset_id"], {"user_id": "admin", "role": "admin"})
    drift = DriftJob(
        operation="model_monitoring",
        model_id=key,
        dataset_id=data.dataset_id,
        features=MLJob.model_validate(body).plan.features,
        maximum_standardized_mean_shift=0.001,
        maximum_missing_fraction=0.05,
        maximum_training_age_days=1,
    )
    with pytest.raises(ValueError, match="untouched final test"):
        _quantitative_worker(drift, {"dataset": data.model_dump(mode="json"), "model": result})
    drift = drift.model_copy(
        update={
            "features": drift.features.model_copy(
                update={
                    "timestamps": tuple(
                        t
                        for t in drift.features.timestamps
                        if t < MLJob.model_validate(body).plan.split.calibration_end
                    )
                }
            )
        }
    )
    report = _quantitative_worker(drift, {"dataset": data.model_dump(mode="json"), "model": result})
    assert report["alerts"]
    assert report["evaluation"] == "retrospective_retained_history_diagnostic"
    corrupted = copy.deepcopy(result)
    corrupted["artifact"]["intercept"] += 1
    with pytest.raises(ValueError, match="integrity"):
        _quantitative_worker(drift, {"dataset": data.model_dump(mode="json"), "model": corrupted})
    with TestClient(app) as outsider:
        outsider.post(
            "/api/v1/auth/login",
            json={"token": RESEARCHER},
            headers={"Origin": "http://testserver"},
        )
        assert outsider.get("/api/v1/models/" + key).status_code == 404
        assert outsider.get("/api/v1/experiments").json()["data"] == []


def test_quantitative_permissions_untrusted_models_and_limits(terminal):
    app, client = terminal
    body = templates(client)["model_training"]
    arbitrary = copy.deepcopy(body)
    arbitrary["plan"]["candidates"] = [{"kind": "python", "path": "model.pkl"}]
    assert submit(client, arbitrary).status_code == 422
    excessive = copy.deepcopy(body)
    excessive["plan"]["maximum_trials"] = 1000000
    assert submit(client, excessive).status_code == 422
    with TestClient(app) as viewer:
        login = viewer.post(
            "/api/v1/auth/login", json={"token": VIEWER}, headers={"Origin": "http://testserver"}
        )
        viewer.headers.update(
            {"Origin": "http://testserver", "X-CSRF-Token": login.json()["data"]["csrf"]}
        )
        assert submit(viewer, body).status_code == 403
        assert viewer.post("/api/v1/execution/models", json={}).status_code == 403


def test_options_comparison_uses_quotes_and_rejects_undated_liquidity():
    from quant_lab.execution.demo import example_limits
    from quant_lab.terminal.quantitative import options_research
    from quant_lab.terminal.schemas import BuildRequest, OptionsComparisonJob
    from quant_lab.terminal.services import demo_bundle

    data, spec, _ = demo_bundle()
    expiry = next(i.contract.expiration for i in data.instruments if i.contract)
    request = BuildRequest(
        dataset_id=data.dataset_id,
        as_of=spec.timestamps[-1],
        strategy_id="bull_call_spread",
        expiration=expiry,
        strikes=(100, 105),
        risk_free_rate=0.04,
        dividend_yield=0,
        volatility=None,
    )
    job = OptionsComparisonJob(
        operation="options_research",
        dataset_id=data.dataset_id,
        requests=(request,),
        minimum_open_interest=1,
        minimum_volume=1,
        maximum_spread_fraction=0.5,
        risk_limits=example_limits(),
    )
    report = options_research(data, job)
    assert report["candidates"][0]["status"] == "research_comparison", report
    assert report["candidates"][0]["analysis"]["payoff"]["actual_fill"] is None
    changed = data.model_copy(
        update={
            "events": tuple(
                e.model_copy(update={"open_interest_date": None}) if e.kind == "quote" else e
                for e in data.events
            )
        }
    )
    missing = job.model_copy(
        update={"requests": (request.model_copy(update={"dataset_id": changed.dataset_id}),)}
    )
    assert options_research(changed, missing)["candidates"][0]["status"] == "rejected"
    with pytest.raises(ValueError, match="defaults to deny"):
        options_research(data, job.model_copy(update={"risk_limits": None}))
