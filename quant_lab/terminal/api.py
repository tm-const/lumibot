"""Versioned authenticated research API. No execution or arbitrary-code endpoints."""

import asyncio
import json
import time
from contextlib import asynccontextmanager
from datetime import date
from importlib.metadata import version
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AwareDatetime
from starlette.middleware.trustedhost import TrustedHostMiddleware

from quant_lab.backtests.replay import BacktestResult
from quant_lab.data.scanner import ScanFilters, scan
from quant_lab.models.pricing.european import price
from quant_lab.models.regime_detection.rules import classify
from quant_lab.risk.engine import RiskEngine
from quant_lab.strategies.construction import RULES
from quant_lab.strategies.registry import StrategyRegistry
from quant_lab.terminal.config import TerminalConfig
from quant_lab.terminal.reporting import quantstats_report
from quant_lab.terminal.schemas import (
    BuildRequest,
    ContractComparison,
    DatasetUpload,
    Envelope,
    LoginRequest,
    PricingRequest,
    RegimeRequest,
    RiskRequest,
    ScenarioRequest,
    WorkspaceInput,
)
from quant_lab.terminal.security import (
    COOKIE,
    RateLimiter,
    authorize,
    check_origin,
    match_login,
    principal,
)
from quant_lab.terminal.services import (
    build_strategy,
    compare_contracts,
    dataset_summary,
    market_view,
    option_rows,
    overview,
    scenario,
    seed_demo,
)
from quant_lab.terminal.storage import TerminalStore

CAPABILITIES = [
    {
        "id": "quantitative",
        "status": "partial",
        "detail": "Bounded PIT features/statistics, classical JSON models and allocation; "
        "research extra required; genuine forward/AI qualification remains pending",
    },
    {
        "id": "market",
        "status": "available",
        "detail": "Loaded equity/ETF historical datasets; no automatic provider requests",
    },
    {
        "id": "options",
        "status": "available",
        "detail": "Existing chain models, filters, quotes, Greeks and explicit-input pricing",
    },
    {
        "id": "builder",
        "status": "available",
        "detail": "Ten qualified proposal builders; all registry entries remain draft",
    },
    {
        "id": "backtests",
        "status": "available",
        "detail": "Phase 5 replay and LumiBot lifecycle; no new backtester",
    },
    {
        "id": "paper",
        "status": "disabled",
        "detail": "No order submission; paper account is not mixed with research results",
    },
    {
        "id": "macro",
        "status": "blocked",
        "detail": "Macro release/vintage data is not configured",
    },
    {
        "id": "ai",
        "status": "blocked",
        "detail": "Research AI needs a qualified tool policy and evidence adapter",
    },
    {
        "id": "surface_interpolation",
        "status": "unsupported",
        "detail": "Observed IV points only; no interpolated/extrapolated surface engine",
    },
]


def create_app(config: TerminalConfig):
    # Explicit factory owns I/O. Importing the module never opens databases/clients.
    store = TerminalStore(config.state_dir)
    from quant_lab.execution.domain import fingerprint

    store.bind(
        config.environment,
        fingerprint(
            [
                secret.get_secret_value() if secret else None
                for secret in (config.admin_token, config.researcher_token, config.viewer_token)
            ]
        ),
    )
    store.purge_expired(force=True)
    if config.environment == "demo":
        seed_demo(store)

    @asynccontextmanager
    async def lifespan(app):
        from quant_lab.terminal.jobs import JobRunner

        runner = JobRunner(store, config)
        app.state.runner = runner
        try:
            if config.worker_enabled:
                runner.start()
            yield
        finally:
            try:
                runner.close()
            finally:
                app.state.operations.close()

    package_version = version("quant-platform-lab")
    app = FastAPI(
        title="Quant Research Terminal",
        version=package_version,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.config = config
    app.state.store = store
    limiter = RateLimiter()
    latencies = []
    from urllib.parse import urlsplit

    host = urlsplit(config.origin).hostname
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[host])

    @app.middleware("http")
    async def boundary(request, call_next):
        request.state.request_id = uuid4().hex
        request.state.user_id = "anonymous"
        started = time.perf_counter()
        try:
            async with asyncio.timeout(config.request_timeout_seconds):
                ip = request.client.host if request.client else "local"
                # API pacing excludes the login shell and its hashed assets.
                if request.url.path.startswith("/api/"):
                    limiter.check("http:" + ip, config.requests_per_minute)
                if request.method not in {"GET", "HEAD", "OPTIONS"}:
                    body = bytearray()
                    async for chunk in request.stream():
                        if len(body) + len(chunk) > config.maximum_body_bytes:
                            raise HTTPException(413, "Request exceeds the configured size limit")
                        body.extend(chunk)
                    request._body = bytes(body)
                response = await call_next(request)
        except TimeoutError:
            response = JSONResponse(
                {
                    "error": {"code": 504, "message": "Request deadline exceeded"},
                    "request_id": request.state.request_id,
                },
                status_code=504,
            )
        except HTTPException as exc:
            response = JSONResponse(
                {
                    "error": {"code": exc.status_code, "message": exc.detail},
                    "request_id": request.state.request_id,
                },
                status_code=exc.status_code,
            )
        except Exception:
            response = JSONResponse(
                {
                    "error": {"code": 500, "message": "Research service failed"},
                    "request_id": request.state.request_id,
                },
                status_code=500,
            )
        elapsed = (time.perf_counter() - started) * 1000
        latencies.append(elapsed)
        if len(latencies) > 500:
            del latencies[:-500]
        route = request.scope.get("route")
        if request.url.path.startswith("/api/"):
            try:
                store.audit(
                    request.state.user_id,
                    getattr(route, "name", "unknown_route"),
                    "api",
                    request.state.request_id,
                    str(response.status_code),
                )
            except Exception:
                # An unavailable audit store cannot yield a successful operation response.
                response = JSONResponse(
                    {
                        "error": {"code": 503, "message": "Operational storage unavailable"},
                        "request_id": request.state.request_id,
                    },
                    status_code=503,
                )
        response.headers.update(
            {
                "X-Request-ID": request.state.request_id,
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
                "X-Frame-Options": "SAMEORIGIN",
                "Cache-Control": "no-store",
                "Server-Timing": f"api;dur={elapsed:.3f}",
            }
        )
        if request.url.path.startswith("/assets/") and response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        if "Content-Security-Policy" not in response.headers:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; "
                "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; "
                "connect-src 'self'; object-src 'none'; base-uri 'none'; "
                "frame-src 'self'; frame-ancestors 'self'"
            )
        if request.url.path.startswith("/api/"):
            app.state.operations.request(
                request.state.request_id,
                getattr(route, "name", "unknown_route"),
                response.status_code,
                elapsed,
            )
        return response

    def envelope(request, data):
        return Envelope(
            data=data, request_id=request.state.request_id, environment=config.environment
        )

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        return JSONResponse(
            {
                "error": {"code": exc.status_code, "message": exc.detail},
                "request_id": request.state.request_id,
            },
            status_code=exc.status_code,
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        # Never echo raw values, token bodies or exception contexts.
        # Extra-field locations contain attacker-controlled dictionary keys.
        fields = sorted(
            {
                str(e["loc"][0])
                if e["loc"] and e["loc"][0] in {"body", "query", "path", "header", "cookie"}
                else "request"
                for e in exc.errors()
            }
        )
        return JSONResponse(
            {
                "error": {
                    "code": 422,
                    "message": "Check the typed request fields",
                    "fields": fields,
                },
                "request_id": request.state.request_id,
            },
            status_code=422,
        )

    @app.exception_handler(KeyError)
    async def missing(request, exc):
        return JSONResponse(
            {
                "error": {"code": 404, "message": "Resource is unavailable in this workspace"},
                "request_id": request.state.request_id,
            },
            status_code=404,
        )

    @app.exception_handler(ValueError)
    async def invalid_research(request, exc):
        return JSONResponse(
            {
                "error": {"code": 422, "message": "Research inputs are invalid or unavailable"},
                "request_id": request.state.request_id,
            },
            status_code=422,
        )

    @app.exception_handler(Exception)
    async def internal(request, exc):
        return JSONResponse(
            {
                "error": {
                    "code": 500,
                    "message": "Research service failed; retain the request identifier",
                },
                "request_id": request.state.request_id,
            },
            status_code=500,
        )

    @app.post("/api/v1/auth/login", response_model=Envelope)
    def login(body: LoginRequest, request: Request, response: Response):
        check_origin(request)
        limiter.check("login:" + (request.client.host if request.client else "local"), 10)
        user_id, role = match_login(config, body.token.get_secret_value())
        cookie, csrf = store.create_session(user_id, role, config.session_seconds)
        response.set_cookie(
            COOKIE,
            cookie,
            max_age=config.session_seconds,
            httponly=True,
            secure=config.cookie_secure,
            samesite="strict",
            path="/",
        )
        request.state.user_id = user_id
        return envelope(request, {"user_id": user_id, "role": role, "csrf": csrf})

    @app.get("/api/v1/auth/session", response_model=Envelope)
    def session(request: Request):
        return envelope(request, authorize(request))

    @app.post("/api/v1/auth/logout", response_model=Envelope)
    def logout(request: Request, response: Response):
        # Viewers can terminate their own session, despite having no research-write permission.
        user = principal(request)
        check_origin(request)
        import hmac

        if not hmac.compare_digest(request.headers.get("x-csrf-token", ""), user["csrf"]):
            raise HTTPException(403, "Invalid session CSRF token")
        store.logout(request.cookies.get(COOKIE, ""))
        response.delete_cookie(COOKIE, path="/")
        return envelope(request, {"signed_out": True})

    @app.get("/api/v1/system/health", response_model=Envelope)
    def health(request: Request):
        return envelope(request, {"status": "ok"})

    @app.get("/api/v1/system", response_model=Envelope)
    def system(request: Request):
        authorize(request)
        with store.connection() as db:
            queue = dict(db.execute("SELECT status,count(*) FROM jobs GROUP BY status").fetchall())
        return envelope(
            request,
            {
                "version": package_version,
                "lumibot": version("lumibot"),
                "quantstats_lumi": version("quantstats-lumi"),
                "database": "ok",
                "queue": queue,
                "worker": "running"
                if hasattr(app.state, "runner") and app.state.runner.running
                else "stopped",
                "capabilities": CAPABILITIES,
                "api_latency_ms": latencies[-100:],
                "live_order_submission": False,
                "paper_order_submission": False,
                "paper_endpoint": "https://paper-api.alpaca.markets/v2",
            },
        )

    @app.get("/api/v1/system/openapi")
    def openapi(request: Request):
        authorize(request)
        return app.openapi()

    @app.get("/api/v1/system/providers", response_model=Envelope)
    def providers(request: Request):
        authorize(request)
        return envelope(
            request,
            [
                {"id": "local_history", "status": "available", "network": "none"},
                {
                    "id": "alpaca",
                    "status": "not_connected_in_terminal",
                    "stocks_feed": "iex",
                    "options_feed": "indicative",
                    "note": "Read-only adapter available; connection is operator-managed",
                },
                {
                    "id": "databento",
                    "status": "not_connected",
                    "note": "Optional; paid use requires separate authorization",
                },
            ],
        )

    @app.get("/api/v1/market/datasets", response_model=Envelope)
    def datasets(request: Request):
        return envelope(request, store.datasets(authorize(request)))

    @app.post("/api/v1/market/datasets", response_model=Envelope)
    def upload(body: DatasetUpload, request: Request):
        user = authorize(request, write=True, admin=True)
        key = store.add_dataset(
            body.dataset,
            owner=user["user_id"],
            shared=body.shared,
            environment=config.environment,
            retention_hours=body.retention_hours,
            title=body.title,
        )
        return envelope(request, {"dataset_id": key})

    @app.get("/api/v1/market/{dataset_id}", response_model=Envelope)
    def market_summary(dataset_id: str, request: Request):
        return envelope(request, dataset_summary(store.dataset(dataset_id, authorize(request))))

    @app.get("/api/v1/market/{dataset_id}/symbols", response_model=Envelope)
    def symbols(
        dataset_id: str,
        request: Request,
        q: str = "",
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=200),
    ):
        data = store.dataset(dataset_id, authorize(request))
        result = [
            i.model_dump(mode="json") for i in data.instruments if q.upper() in i.symbol.upper()
        ]
        return envelope(request, {"items": result[offset : offset + limit], "total": len(result)})

    @app.get("/api/v1/market/{dataset_id}/bars", response_model=Envelope)
    def bars(
        dataset_id: str,
        request: Request,
        symbol: str,
        as_of: AwareDatetime,
        interval: int = 86400,
        maximum_points: int = Query(400, ge=20, le=1000),
    ):
        data = store.dataset(dataset_id, authorize(request))
        return envelope(
            request,
            market_view(data, symbol, as_of, interval=interval, maximum_points=maximum_points),
        )

    @app.get("/api/v1/options/{dataset_id}", response_model=Envelope)
    def options(
        dataset_id: str,
        request: Request,
        underlying: str,
        as_of: AwareDatetime,
        expiration: str | None = None,
        expiration_start: date | None = None,
        expiration_end: date | None = None,
        right: Literal["call", "put"] | None = None,
        min_strike: float | None = None,
        max_strike: float | None = None,
        min_oi: float | None = None,
        min_volume: float | None = None,
        min_iv: float | None = None,
        max_iv: float | None = None,
        moneyness: Literal["ATM", "ITM", "OTM"] | None = None,
        min_premium: float | None = Query(None, ge=0),
        max_premium: float | None = Query(None, ge=0),
        max_spread: float | None = None,
        min_delta: float | None = None,
        max_delta: float | None = None,
        sort: str = "strike",
        descending: bool = False,
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=200),
    ):
        data = store.dataset(dataset_id, authorize(request))
        _, rows = option_rows(data, underlying, as_of)
        rows = [
            r
            for r in rows
            if (expiration is None or r["expiration"] == expiration)
            and (expiration_start is None or r["expiration"] >= expiration_start.isoformat())
            and (expiration_end is None or r["expiration"] <= expiration_end.isoformat())
            and (right is None or r["right"] == right)
            and (min_strike is None or r["strike"] >= min_strike)
            and (max_strike is None or r["strike"] <= max_strike)
            and (min_oi is None or r["open_interest"] is not None and r["open_interest"] >= min_oi)
            and (min_volume is None or r["volume"] is not None and r["volume"] >= min_volume)
            and (min_iv is None or r["iv"] is not None and r["iv"] >= min_iv)
            and (max_iv is None or r["iv"] is not None and r["iv"] <= max_iv)
            and (moneyness is None or r["moneyness"] == moneyness)
            and (max_spread is None or r["spread"] is not None and r["spread"] <= max_spread)
            and (min_premium is None or r["midpoint"] is not None and r["midpoint"] >= min_premium)
            and (max_premium is None or r["midpoint"] is not None and r["midpoint"] <= max_premium)
            and (
                min_delta is None
                or r["greeks"]
                and r["greeks"]["delta"] is not None
                and r["greeks"]["delta"] >= min_delta
            )
            and (
                max_delta is None
                or r["greeks"]
                and r["greeks"]["delta"] is not None
                and r["greeks"]["delta"] <= max_delta
            )
        ]
        if sort not in {
            "strike",
            "expiration",
            "iv",
            "volume",
            "open_interest",
            "spread",
            "dte",
            "midpoint",
        }:
            raise HTTPException(422, "Unsupported sort column")
        known = [r for r in rows if r[sort] is not None]
        missing = [r for r in rows if r[sort] is None]
        rows = sorted(known, key=lambda r: (r[sort], r["symbol"]), reverse=descending) + missing
        return envelope(
            request,
            {
                "items": rows[offset : offset + limit],
                "total": len(rows),
                "as_of": as_of.isoformat(),
                "note": "Midpoints are research marks; missing trades stay null",
            },
        )

    @app.post("/api/v1/options/{dataset_id}/compare", response_model=Envelope)
    def comparison(dataset_id: str, body: ContractComparison, request: Request):
        data = store.dataset(dataset_id, authorize(request, write=True))
        return envelope(request, compare_contracts(data, body))

    @app.post("/api/v1/pricing", response_model=Envelope)
    def pricing(body: PricingRequest, request: Request):
        authorize(request, write=True)
        value = price(body.inputs)
        return envelope(
            request,
            {
                "value": value.model_dump(mode="json"),
                "scaled_greeks": value.greeks.scaled(
                    body.multiplier * body.signed_contracts
                ).model_dump(mode="json")
                if value.greeks
                else None,
                "currency": "USD",
                "valuation": "European research estimate; no execution authority",
            },
        )

    @app.get("/api/v1/strategies", response_model=Envelope)
    def strategies(request: Request):
        authorize(request)
        return envelope(
            request,
            [
                {**d.model_dump(mode="json"), "proposal_builder": d.strategy_id in RULES}
                for d in StrategyRegistry.load().definitions
            ],
        )

    @app.post("/api/v1/strategies/build", response_model=Envelope)
    def builder(body: BuildRequest, request: Request):
        user = authorize(request, write=True)
        return envelope(request, build_strategy(store.dataset(body.dataset_id, user), body))

    @app.post("/api/v1/pricing/scenarios", response_model=Envelope)
    def scenarios(body: ScenarioRequest, request: Request):
        authorize(request, write=True)
        return envelope(request, scenario(body))

    @app.post("/api/v1/regimes", response_model=Envelope)
    def regimes(body: RegimeRequest, request: Request):
        user = authorize(request, write=True)
        data = store.dataset(body.dataset_id, user)
        return envelope(
            request,
            classify(data.view(body.as_of), body.symbol, body.config).model_dump(mode="json"),
        )

    @app.get("/api/v1/scanner/{dataset_id}", response_model=Envelope)
    def scanner(
        dataset_id: str,
        request: Request,
        underlying: str,
        as_of: AwareDatetime,
        min_oi: int | None = None,
        min_volume: int | None = None,
    ):
        data = store.dataset(dataset_id, authorize(request))
        chain = data.view(as_of).option_chain(underlying)
        result = scan(chain, ScanFilters(min_open_interest=min_oi, min_volume=min_volume), as_of)
        return envelope(
            request,
            {
                "eligible_symbols": [r.contract.symbol for r in result.chain.observations],
                "rejected": result.rejected,
                "research_only": True,
                "execution_eligible": False,
            },
        )

    @app.post("/api/v1/risk/assess", response_model=Envelope)
    def risk(body: RiskRequest, request: Request):
        authorize(request, write=True)
        return envelope(
            request,
            RiskEngine(body.limits)
            .assess(body.intent, body.account, body.portfolio, body.market, body.as_of)
            .model_dump(mode="json"),
        )

    @app.get("/api/v1/research", response_model=Envelope)
    def library(
        request: Request,
        q: str = "",
        kind: str | None = None,
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=100),
    ):
        return envelope(
            request, store.items(authorize(request), query=q, kind=kind, offset=offset, limit=limit)
        )

    @app.post("/api/v1/research", response_model=Envelope)
    def save(body: WorkspaceInput, request: Request):
        user = authorize(request, write=True)
        from quant_lab.backtests.storage import _check

        _check(body.payload)

        def raw_history(value):
            if isinstance(value, dict):
                return any(
                    key in {"quote", "quotes", "observations", "events"} or raw_history(item)
                    for key, item in value.items()
                )
            return isinstance(value, list) and any(raw_history(item) for item in value)

        if raw_history(body.payload):
            raise HTTPException(422, "Store raw history through the licensed dataset importer")
        if len(json.dumps(body.payload)) > 1_000_000:
            raise HTTPException(413, "Saved item is too large")
        key = store.save_item(user, body.kind, body.title, body.tags, body.payload)
        return envelope(request, {"id": key})

    @app.get("/api/v1/system/demo-templates", response_model=Envelope)
    def demo_templates(request: Request):
        authorize(request)
        if config.environment != "demo":
            raise HTTPException(404, "Synthetic templates exist only in the demo environment")
        from quant_lab.backtests.examples import example_validation_requests
        from quant_lab.terminal.services import demo_bundle

        rank, walk, mc = example_validation_requests(demo_bundle()[2])
        return envelope(
            request,
            {
                "synthetic": True,
                "ranking": rank.model_dump(mode="json"),
                "walk_forward": walk.model_dump(mode="json"),
                "monte_carlo": mc,
                "warning": "Synthetic fixtures; dates and outcomes are not observed evidence",
            },
        )

    @app.get("/api/v1/research/{item_id}", response_model=Envelope)
    def item(item_id: str, request: Request):
        return envelope(request, store.item(item_id, authorize(request)))

    @app.post("/api/v1/research/{item_id}/archive", response_model=Envelope)
    def archive(item_id: str, request: Request, archived: bool = True):
        store.archive(item_id, authorize(request, write=True), archived)
        return envelope(request, {"archived": archived})

    @app.get("/api/v1/portfolio/{item_id}", response_model=Envelope)
    def portfolio(item_id: str, request: Request):
        result = BacktestResult.model_validate(store.item(item_id, authorize(request))["payload"])
        return envelope(request, overview(result))

    @app.get("/api/v1/reports/{item_id}/metrics", response_model=Envelope)
    def reporting_metrics(item_id: str, request: Request):
        result = BacktestResult.model_validate(store.item(item_id, authorize(request))["payload"])
        return envelope(request, quantstats_report(result)[0])

    @app.get("/api/v1/reports/artifacts/{artifact_id}")
    def artifact(artifact_id: str, request: Request):
        content, mime, _ = store.artifact(artifact_id, authorize(request))
        headers = {
            "Content-Security-Policy": (
                "sandbox; default-src 'none'; img-src data:; "
                "style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
            ),
            "Content-Disposition": "inline; filename=research-report.html",
        }
        return Response(content, media_type=mime, headers=headers)

    @app.get("/api/v1/research/{item_id}/export")
    def export(item_id: str, request: Request, format: str = "json"):
        user = authorize(request)
        item = store.item(item_id, user)
        if store.check_retained_item(item_id):
            raise HTTPException(403, "Retained research snapshots cannot be exported")
        if item["kind"] == "research":
            result = BacktestResult.model_validate(item["payload"])
            if result.data_export_policy == "local_only":
                raise HTTPException(403, "Dataset export permission is absent")
        from quant_lab.backtests.storage import _check

        _check(item["payload"])
        if format == "json":
            return Response(
                json.dumps(item, indent=2),
                media_type="application/json",
                headers={"Content-Disposition": "attachment; filename=research.json"},
            )
        if format != "csv":
            raise HTTPException(422, "Choose JSON or CSV")
        import csv
        import io

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["field", "value_json"])
        for key, value in item["payload"].items():
            writer.writerow([key, json.dumps(value)])
        return Response(
            output.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=research.csv"},
        )

    @app.api_route("/api/v1/execution/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
    def prohibited(path: str, request: Request):
        authorize(request)
        raise HTTPException(403, "Broker submission is disabled; this is a research terminal")

    from quant_lab.terminal.jobs import install_job_routes

    install_job_routes(app, envelope)
    from quant_lab.terminal.testing import install_testing

    install_testing(app, envelope)
    from quant_lab.terminal.research_ai import install_research

    install_research(app, envelope)
    from quant_lab.terminal.quantitative import install_quantitative

    install_quantitative(app, envelope)
    from quant_lab.operations.scheduling import install_schedules

    install_schedules(app, envelope)
    from quant_lab.operations.monitoring import install_operations

    install_operations(app, envelope)
    if config.frontend_dir.is_dir():
        assets = config.frontend_dir / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/third-party-notices.txt", include_in_schema=False)
        def notices():
            return FileResponse(
                config.frontend_dir / "third-party-notices.txt", media_type="text/plain"
            )

        @app.get("/{path:path}", include_in_schema=False)
        def frontend(path: str):
            if path.startswith("api/"):
                raise HTTPException(404, "API route does not exist")
            return FileResponse(config.frontend_dir / "index.html")

    return app
