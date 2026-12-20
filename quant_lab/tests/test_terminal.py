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
    assert ADMIN not in response.text
    login = client.post("/api/v1/auth/login", json={"token": ADMIN})
    assert "httponly" in login.headers["set-cookie"].lower()
    assert "samesite=strict" in login.headers["set-cookie"].lower()
    client.headers["X-CSRF-Token"] = login.json()["data"]["csrf"]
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


def test_market_indicators_respect_correction_availability_and_bucket_times(bundle):
    from quant_lab.data.processing.history import HistoricalDataset
    from quant_lab.terminal.services import market_view

    data, _, _ = bundle
    bars = sorted(
        (e for e in data.events if e.kind == "bar" and e.symbol == "DEMO"),
        key=lambda e: e.event_time,
    )
    prior, later = bars[20], bars[-1]
    correction = prior.model_copy(
        update={
            "available_at": later.event_time,
            "values": {
                **prior.values,
                "close": prior.values["close"] * 1.01,
                "high": prior.values["high"] * 1.02,
            },
        }
    )
    revised = HistoricalDataset.model_validate(
        {**data.model_dump(), "events": (*data.events, correction)}
    )
    original = market_view(data, "DEMO", data.created_at, maximum_points=10)
    changed = market_view(revised, "DEMO", data.created_at, maximum_points=10)
    assert [p["at"] for p in changed["candles"]] == [p["at"] for p in changed["indicators"]]
    assert original["indicators"][:-1] == changed["indicators"][:-1]
    assert original["candles"] != changed["candles"]


def test_quantstats_benchmark_aligns_before_all_metrics_are_computed():
    import quantstats_lumi as qs

    _, _, result = daily_demo_bundle()
    benchmark = result.model_copy(update={"equity": result.equity[10:]})
    payload, _ = quantstats_report(result, benchmark)
    returns = daily_returns(result)
    overlap = returns.index.intersection(daily_returns(benchmark).index)
    assert payload["sample_count"] == len(overlap)
    assert len(payload["return_distribution"]) == len(overlap)
    assert payload["metrics"]["qs_daily_total_return"] == pytest.approx(
        qs.stats.comp(returns.loc[overlap])
    )


def test_state_binding_rotation_and_raw_export_boundaries(terminal):
    app, client = terminal
    with pytest.raises(ValueError, match="another research environment"):
        app.state.store.bind("research", "different-auth")
    for payload in (
        {"api_key": "synthetic-private-input"},
        {"quote": {"bid": 10}},
        {"events": [{"close": 100}]},
    ):
        response = client.post(
            "/api/v1/research", json={"kind": "note", "title": "blocked", "payload": payload}
        )
        assert response.status_code == 422
        assert "synthetic-private-input" not in response.text
    cookie, csrf = app.state.store.create_session("admin", "admin", 60)
    assert app.state.store.session(cookie)
    app.state.store.bind("demo", "changed-token-revision")
    assert app.state.store.session(cookie) is None


def test_body_limits_sort_validation_and_request_errors(terminal, bundle):
    app, client = terminal
    data, spec, _ = bundle
    response = client.get(
        "/api/v1/options/" + data.dataset_id,
        params={
            "underlying": "DEMO",
            "as_of": spec.timestamps[-1].isoformat(),
            "sort": "arbitrary_sql",
        },
    )
    assert response.status_code == 422
    invalid = client.get(
        "/api/v1/market/" + data.dataset_id + "/bars",
        params={"symbol": "DEMO", "as_of": "2026-12-18T15:00:00"},
    )
    assert invalid.status_code == 422


def test_api_rate_limit_preserves_static_shell_access(terminal):
    app, _ = terminal
    limited = create_app(app.state.config.model_copy(update={"requests_per_minute": 10}))
    with TestClient(limited) as client:
        for _ in range(10):
            assert client.get("/api/v1/system/health").status_code == 200
        assert client.get("/api/v1/system/health").status_code == 429
        assert client.get("/").status_code != 429
        assert client.get("/assets/nonexistent.js").status_code != 429


def test_real_background_backtest_and_sandboxed_report_generation(terminal):
    from quant_lab.terminal.services import daily_demo_bundle

    app, client = terminal
    data, spec, expected = daily_demo_bundle()
    created = client.post(
        "/api/v1/jobs",
        json={
            "operation": "backtest",
            "dataset_id": data.dataset_id,
            "experiment": spec.model_dump(mode="json"),
        },
        headers={"Idempotency-Key": "process-integration-backtest"},
    )
    assert created.status_code == 202, created.text
    key = created.json()["data"]["id"]
    assert app.state.runner.run_one()
    completed = client.get("/api/v1/jobs/" + key).json()["data"]
    assert completed["status"] == "succeeded", completed["error"]
    assert completed["result"]["performance"] == expected.performance
    report = client.post(
        "/api/v1/jobs",
        json={"operation": "report", "backtest_job_id": key},
        headers={"Idempotency-Key": "process-integration-report"},
    )
    report_id = report.json()["data"]["id"]
    assert app.state.runner.run_one()
    output = client.get("/api/v1/jobs/" + report_id).json()["data"]
    assert output["status"] == "succeeded", output["error"]
    assert output["result"]["status"] == "available"
    artifact = client.get("/api/v1/reports/artifacts/" + output["result"]["artifact_id"])
    assert artifact.status_code == 200 and len(artifact.content) > 10000
    assert "sandbox" in artifact.headers["content-security-policy"]


def test_contract_comparison_preserves_model_assumptions_and_missing_values(terminal, bundle):
    from quant_lab.models.pricing.european import ModelInputs, price

    _, client = terminal
    data, spec, _ = bundle
    at = spec.timestamps[-1].isoformat()
    params = {
        "underlying": "DEMO",
        "as_of": at,
        "max_premium": 10,
        "moneyness": "ATM",
        "right": "call",
    }
    rows = client.get("/api/v1/options/" + data.dataset_id, params=params).json()["data"]["items"]
    assert rows and all(r["midpoint"] <= 10 and r["moneyness"] == "ATM" for r in rows)
    response = client.post(
        "/api/v1/options/" + data.dataset_id + "/compare",
        json={
            "underlying": "DEMO",
            "as_of": at,
            "symbols": [rows[0]["symbol"]],
            "risk_free_rate": 0.04,
            "dividend_yield": 0,
            "volatility": 0.3,
        },
    )
    assert response.status_code == 200, response.text
    result = response.json()["data"]["items"][0]
    expected = price(ModelInputs.model_validate(result["inputs"]))
    assert result["theoretical_price"] == expected.theoretical_value
    assert result["midpoint_minus_model"] == pytest.approx(
        rows[0]["midpoint"] - expected.theoretical_value
    )
    assert result["multiplier"] == rows[0]["multiplier"]
    assert result["volatility_source"] == "explicit_research_assumption"


def test_ranking_snapshot_retention_export_and_expiry(terminal):
    from datetime import timedelta

    from quant_lab.terminal.storage import utcnow

    app, client = terminal
    template = client.get("/api/v1/system/demo-templates").json()["data"]["ranking"]
    body = {"operation": "ranking", "request": template}
    assert (
        client.post(
            "/api/v1/jobs", json=body, headers={"Idempotency-Key": "ranking-retention-test"}
        ).status_code
        == 422
    )
    body["retention_hours"] = 1
    created = client.post(
        "/api/v1/jobs", json=body, headers={"Idempotency-Key": "ranking-retention-test"}
    )
    assert created.status_code == 202, created.text
    key = created.json()["data"]["id"]
    assert app.state.runner.run_one()
    done = client.get("/api/v1/jobs/" + key).json()["data"]
    assert done["status"] == "succeeded", done["error"]
    assert all(not c["execution_eligible"] for c in done["result"]["ranked"])
    with app.state.store.connection() as db:
        item = db.execute(
            "SELECT workspace_id FROM job_retention WHERE job_id=?", (key,)
        ).fetchone()[0]
    assert client.get("/api/v1/research/" + item + "/export").status_code == 403
    with app.state.store.connection() as db:
        db.execute(
            "UPDATE job_retention SET expires_at=? WHERE job_id=?",
            ((utcnow() - timedelta(seconds=1)).isoformat(), key),
        )
    assert client.get("/api/v1/research/" + item).status_code == 404
    expired = client.get("/api/v1/jobs/" + key).json()["data"]
    assert expired["result"] is None and expired["request"] == {} and expired["status"] == "expired"
    app.state.store.purge_expired(force=True)
    with app.state.store.connection() as db:
        assert db.execute("SELECT request,result FROM jobs WHERE id=?", (key,)).fetchone() == (
            "{}",
            None,
        )
        assert not db.execute("SELECT id FROM workspace WHERE id=?", (item,)).fetchone()


def test_cancel_wins_before_completed_result_publication_and_workloads_are_bounded(terminal):
    app, client = terminal
    wire = {
        "operation": "monte_carlo",
        "observations": [-0.01, 0.01, 0.02],
        "config": {
            "seed": 42,
            "simulations": 100000,
            "horizon": 10000,
            "block_size": 1,
            "starting_capital": 100000,
            "capital_floor": 90000,
        },
    }
    assert (
        client.post(
            "/api/v1/jobs", json=wire, headers={"Idempotency-Key": "bounded-simulation"}
        ).status_code
        == 422
    )
    wire["config"].update(simulations=10, horizon=10)
    job = client.post(
        "/api/v1/jobs", json=wire, headers={"Idempotency-Key": "cancel-at-publication"}
    ).json()["data"]
    with app.state.store.connection() as db:
        db.execute("UPDATE jobs SET status='running',cancel_requested=1 WHERE id=?", (job["id"],))
    assert not app.state.runner._finish(
        job["id"], "succeeded", {"value": 1}, None, owner="admin", operation="monte_carlo"
    )
    result = client.get("/api/v1/jobs/" + job["id"]).json()["data"]
    assert result["status"] == "canceled" and result["result"] is None
