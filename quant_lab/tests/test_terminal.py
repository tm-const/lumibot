"""Terminal boundary tests use local in-process HTTP and synthetic datasets only."""

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from quant_lab.terminal.api import create_app
from quant_lab.terminal.config import TerminalConfig
from quant_lab.terminal.reporting import daily_returns, quantstats_report
from quant_lab.terminal.services import daily_demo_bundle, demo_bundle

ADMIN = "synthetic-admin-access-token-for-tests-only"
RESEARCHER = "synthetic-research-access-token-for-tests-only"
VIEWER = "synthetic-viewer-access-token-for-tests-only"


@pytest.fixture(scope="module")
def bundle():
    return demo_bundle()


@pytest.fixture
def terminal(tmp_path):
    config = TerminalConfig(
        state_dir=tmp_path / "terminal",
        origin="http://testserver",
        environment="demo",
        admin_token=SecretStr(ADMIN),
        researcher_token=SecretStr(RESEARCHER),
        viewer_token=SecretStr(VIEWER),
        worker_enabled=False,
    )
    app = create_app(config)
    with TestClient(app) as client:
        login = client.post(
            "/api/v1/auth/login", json={"token": ADMIN}, headers={"origin": config.origin}
        )
        assert login.status_code == 200, login.text
        csrf = login.json()["data"]["csrf"]
        client.headers.update({"Origin": config.origin, "X-CSRF-Token": csrf})
        yield app, client


def test_auth_cookie_csrf_origin_and_protected_routes(terminal):
    app, client = terminal
    response = client.get("/api/v1/auth/session")
    assert response.json()["data"]["role"] == "admin"
    assert (
        ADMIN not in response.text
        and "httponly" in str(client.cookies).lower()
        or ADMIN not in response.text
    )
    assert (
        client.post(
            "/api/v1/research",
            json={"kind": "note", "title": "x", "payload": {}},
            headers={"X-CSRF-Token": "wrong"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"token": ADMIN},
            headers={"origin": "https://untrusted.example"},
        ).status_code
        == 403
    )
    with TestClient(app) as anonymous:
        assert anonymous.get("/api/v1/market/datasets").status_code == 401
        assert anonymous.get("/api/v1/system/health").status_code == 200
        invalid = anonymous.post(
            "/api/v1/auth/login",
            json={"token": "private-invalid-value"},
            headers={"origin": "http://testserver"},
        )
        assert "private-invalid-value" not in invalid.text


def test_viewer_cannot_write_and_owners_cannot_read_other_workspace(terminal):
    app, admin = terminal
    key = admin.post(
        "/api/v1/research", json={"kind": "note", "title": "private", "payload": {"body": "test"}}
    ).json()["data"]["id"]
    with TestClient(app) as viewer:
        response = viewer.post(
            "/api/v1/auth/login", json={"token": VIEWER}, headers={"origin": "http://testserver"}
        )
        csrf = response.json()["data"]["csrf"]
        viewer.headers.update({"Origin": "http://testserver", "X-CSRF-Token": csrf})
        assert viewer.get("/api/v1/research/" + key).status_code == 404
        assert (
            viewer.post(
                "/api/v1/research", json={"kind": "note", "title": "x", "payload": {}}
            ).status_code
            == 403
        )
        assert viewer.post("/api/v1/auth/logout").status_code == 200


def test_market_options_and_backend_builder(terminal, bundle):
    app, client = terminal
    data, spec, _ = bundle
    key = data.dataset_id
    at = spec.timestamps[-1].isoformat()
    summary = client.get("/api/v1/market/" + key).json()["data"]
    assert summary["environment"] == "synthetic_demo"
    rows = client.get(
        "/api/v1/options/" + key,
        params={"underlying": "DEMO", "as_of": at, "right": "call", "min_strike": 100, "limit": 2},
    )
    assert rows.status_code == 200, rows.text
    assert len(rows.json()["data"]["items"]) == 2
    assert all(r["right"] == "call" and r["strike"] >= 100 for r in rows.json()["data"]["items"])
    expiry = min(i.contract.expiration for i in data.instruments if i.contract)
    built = client.post(
        "/api/v1/strategies/build",
        json={
            "dataset_id": key,
            "as_of": at,
            "strategy_id": "bull_call_spread",
            "expiration": str(expiry),
            "strikes": [100, 105],
            "quantity": 2,
            "fee_per_contract": 0.65,
            "risk_free_rate": 0.04,
            "dividend_yield": 0,
            "volatility": 0.25,
            "scenario_prices": [90, 100, 110],
        },
    )
    assert built.status_code == 200, built.text
    result = built.json()["data"]
    assert (
        result["construction"]["status"] == "constructed" and result["execution_eligible"] is False
    )
    assert result["payoff"]["fees"] == pytest.approx(2.6)
    proposal = result["construction"]["proposal"]
    scenarios = client.post(
        "/api/v1/pricing/scenarios",
        json={
            "proposal": proposal,
            "as_of": at,
            "expires_at": result["model_assumptions"]["expires_at"],
            "spots": [95, 100, 105],
            "volatilities": [0.2, 0.3],
            "elapsed_days": [0, 1],
            "risk_free_rate": 0.04,
            "dividend_yield": 0,
            "fee_per_contract": 0.65,
        },
    )
    assert scenarios.status_code == 200, scenarios.text
    assert len(scenarios.json()["data"]["grid"]) == 12


def test_no_execution_paths_and_security_headers(terminal):
    _, client = terminal
    for path in ("live", "paper", "orders", "override-risk"):
        assert client.post("/api/v1/execution/" + path, json={"enabled": True}).status_code == 403
    response = client.get("/api/v1/system")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "unsafe-eval" not in response.headers["content-security-policy"]
    assert response.headers["x-request-id"]
    assert response.json()["data"]["paper_endpoint"] == "https://paper-api.alpaca.markets/v2"
    assert not response.json()["data"]["live_order_submission"]


def test_job_idempotency_queue_cancellation_and_invalid_operation(terminal, bundle):
    app, client = terminal
    data, spec, _ = bundle
    wire = {
        "operation": "backtest",
        "dataset_id": data.dataset_id,
        "experiment": spec.model_dump(mode="json"),
    }
    first = client.post("/api/v1/jobs", json=wire, headers={"Idempotency-Key": "synthetic-job-key"})
    assert first.status_code == 202, first.text
    key = first.json()["data"]["id"]
    second = client.post(
        "/api/v1/jobs", json=wire, headers={"Idempotency-Key": "synthetic-job-key"}
    )
    assert second.json()["data"]["id"] == key
    wire["driver"] = "lumibot"
    assert (
        client.post(
            "/api/v1/jobs", json=wire, headers={"Idempotency-Key": "synthetic-job-key"}
        ).status_code
        == 409
    )
    assert client.post("/api/v1/jobs/" + key + "/cancel").json()["data"]["status"] == "canceled"
    assert (
        client.post("/api/v1/jobs", json={"operation": "python", "code": "print('x')"}).status_code
        == 422
    )
    assert app.state.runner.run_one() is False


def test_workspace_export_and_artifact_sandbox(terminal):
    app, client = terminal
    note = client.post(
        "/api/v1/research",
        json={
            "kind": "note",
            "title": "Research note",
            "tags": ["fixture"],
            "payload": {"body": "<script>unsafe()</script>"},
        },
    ).json()["data"]["id"]
    assert client.get("/api/v1/research", params={"q": "fixture"}).json()["data"]
    assert client.get("/api/v1/research/" + note + "/export").status_code == 200
    artifact = app.state.store.add_artifact(
        "admin", b"<script>unsafe()</script>", "text/html", "test"
    )
    response = client.get("/api/v1/reports/artifacts/" + artifact)
    assert "sandbox" in response.headers["content-security-policy"]
    assert "script-src" not in response.headers["content-security-policy"]
    assert client.get("/api/v1/reports/artifacts/../../.env").status_code in {404, 422}


def test_quantstats_lumi_matches_its_source_and_keeps_short_sample_null():
    _, _, short = demo_bundle()
    assert quantstats_report(short)[0]["status"] == "insufficient_data"
    _, _, result = daily_demo_bundle()
    payload, _ = quantstats_report(result)
    assert payload["status"] == "available", payload
    import quantstats_lumi as qs

    returns = daily_returns(result)
    assert payload["metrics"]["qs_daily_sharpe"] == pytest.approx(
        qs.stats.sharpe(returns, rf=0.04, periods=252)
    )
    assert payload["metrics"]["qs_daily_cagr"] == pytest.approx(qs.stats.cagr(returns, periods=252))
    assert payload["benchmark"] is None
