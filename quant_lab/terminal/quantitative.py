"""Quantitative terminal adapters and model review. No model-provider or broker calls."""

from typing import Literal
from uuid import uuid4

from fastapi import HTTPException, Request
from pydantic import Field

from quant_lab.data.models import Record
from quant_lab.data.scanner import ScanFilters, scan
from quant_lab.models.forecasting.classical import LinearArtifact, ModelSpec
from quant_lab.research.datasets import FeatureConfig, LabelConfig, feature_registry
from quant_lab.research.ml import MLPlan, ResearchSplit
from quant_lab.terminal.schemas import (
    AllocationJob,
    DiscoveryJob,
    DriftJob,
    FactorJob,
    FeatureJob,
    MLJob,
    OptionsComparisonJob,
    StatisticsJob,
    StressJob,
    TemporalJob,
)
from quant_lab.terminal.security import authorize
from quant_lab.terminal.services import build_strategy
from quant_lab.terminal.storage import utcnow


def options_research(data, job):
    if job.risk_limits is None:
        raise ValueError("Options comparison risk defaults to deny")
    limits = job.risk_limits
    results = []
    for request in job.requests:
        if request.dataset_id != data.dataset_id:
            raise ValueError("Options candidates must use the owned immutable dataset")
        result = {"configuration": request.model_dump(mode="json"), "reasons": []}
        try:
            analysis = build_strategy(data, request)
            proposal = analysis["construction"]["proposal"]
            if proposal is None or analysis["payoff"] is None:
                raise ValueError("construction_unavailable")
            root = proposal["underlying"]
            view = data.view(request.as_of)
            chain = view.option_chain(root)
            filtered = scan(
                chain,
                ScanFilters(
                    underlying=root,
                    min_open_interest=max(
                        job.minimum_open_interest, limits.minimum_open_interest or 0
                    ),
                    min_volume=max(job.minimum_volume, limits.minimum_volume or 0),
                    max_spread_fraction=job.maximum_spread_fraction,
                    max_spread=limits.maximum_spread,
                    max_quote_age=min(120, limits.maximum_quote_age),
                ),
                request.as_of,
            )
            accepted = {r.contract.symbol for r in filtered.chain.observations}
            for leg in proposal["legs"]:
                symbol = leg["observation"]["contract"]["symbol"]
                quote = view.latest("quote", symbol)
                if symbol not in accepted or quote is None:
                    result["reasons"].append("unavailable_or_illiquid_contract")
                elif (
                    quote.volume_date != request.as_of.date()
                    or quote.open_interest_date != request.as_of.date()
                ):
                    result["reasons"].append("liquidity_measurement_not_current_session")
            maximum_loss = analysis["payoff"]["maximum_loss"]
            if maximum_loss is None or maximum_loss > limits.maximum_loss_per_trade:
                result["reasons"].append("unbounded_or_excessive_loss")
            if request.quantity > limits.maximum_contract_quantity:
                result["reasons"].append("contract_quantity_limit")
            result.update(
                analysis=analysis, status="rejected" if result["reasons"] else "research_comparison"
            )
        except ValueError:
            result.update(status="rejected", reasons=["construction_or_data_unavailable"])
        results.append(result)
    return {
        "candidates": results,
        "execution_eligible": False,
        "warnings": [
            "Comparisons use existing scanner, builder, ask/bid payoff and European model",
            "Current-session OI/volume required; theory never substitutes missing quotes",
            "No POP/expected-value claim without a qualified outcome distribution",
            "Research comparison status is not independent portfolio risk approval",
        ],
    }


def research_templates(data, symbol):
    times = tuple(
        e.event_time
        for e in data.view(data.created_at).series("bar", symbol, bar_interval_seconds=86400)
    )[-500:]
    if len(times) < 65:
        raise HTTPException(
            409, "Select an equity/ETF history with at least 65 completed daily bars"
        )
    features = FeatureConfig(
        symbol=symbol,
        timestamps=times[1:-2],
        features=("return_1", "close", "volume"),
        interval_seconds=86400,
        periods_per_year=252,
        maximum_bar_age_seconds=86400,
        maximum_quote_age_seconds=60,
    )
    label = LabelConfig(
        target="net_return",
        horizon_bars=1,
        execution_delay_bars=1,
        round_trip_cost_bps=10,
        round_trip_slippage_bps=5,
        as_of=data.created_at,
    )
    n = len(times)
    plan = MLPlan(
        hypothesis="Compare delayed daily return models with a training-mean baseline",
        features=features,
        label=label,
        split=ResearchSplit(
            training_end=times[int(n * 0.45)],
            validation_end=times[int(n * 0.65)],
            calibration_end=times[int(n * 0.8)],
            test_end=times[-2],
            purge_seconds=0,
            embargo_seconds=0,
        ),
        candidates=(ModelSpec(kind="ridge", alpha=1), ModelSpec(kind="linear")),
        maximum_trials=2,
        seed=42,
        minimum_training_samples=20,
        minimum_evaluation_samples=5,
    )
    return {
        "features": FeatureJob(
            operation="features", dataset_id=data.dataset_id, config=features, label=label
        ),
        "model_training": MLJob(operation="model_training", dataset_id=data.dataset_id, plan=plan),
        "statistics": StatisticsJob(
            operation="statistics",
            dataset_id=data.dataset_id,
            features=features.model_copy(update={"features": ("return_1",)}),
            seed=42,
            block_length=5,
            hac_lags=3,
        ),
    }


class ModelReview(Record):
    state: Literal[
        "evaluated",
        "rejected",
        "approved_internal_simulation",
        "approved_paper_testing",
        "archived",
    ]
    note: str = Field(min_length=1, max_length=2000)


def load_model(store, model_id, user):
    model = store.job(model_id, user)
    result = model.get("result")
    if (
        model["operation"] != "model_training"
        or model["status"] != "succeeded"
        or not result
        or "artifact" not in result
    ):
        raise HTTPException(409, "A retained evaluated model artifact is required")
    artifact = LinearArtifact.model_validate(result["artifact"])
    if artifact.checksum != result["artifact_checksum"]:
        raise HTTPException(409, "Model artifact failed integrity verification")
    return model


def install_quantitative(app, envelope):
    from quant_lab.terminal.jobs import create_job

    def submit(body, request):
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

    @app.get("/api/v1/features")
    def definitions(request: Request):
        authorize(request)
        return envelope(request, feature_registry())

    @app.get("/api/v1/features/templates/{dataset_id}")
    def templates(dataset_id: str, symbol: str, request: Request):
        data = app.state.store.dataset(dataset_id, authorize(request))
        return envelope(request, research_templates(data, symbol))

    @app.post("/api/v1/features", status_code=202)
    def features(body: FeatureJob, request: Request):
        return submit(body, request)

    @app.post("/api/v1/models", status_code=202)
    def train(body: MLJob, request: Request):
        return submit(body, request)

    @app.post("/api/v1/statistics", status_code=202)
    def statistics(body: StatisticsJob, request: Request):
        return submit(body, request)

    @app.post("/api/v1/factors", status_code=202)
    def factors(body: FactorJob, request: Request):
        return submit(body, request)

    @app.post("/api/v1/optimization", status_code=202)
    def optimization(body: DiscoveryJob, request: Request):
        return submit(body, request)

    @app.post("/api/v1/portfolio-optimization", status_code=202)
    def allocation(body: AllocationJob, request: Request):
        return submit(body, request)

    @app.post("/api/v1/options/research", status_code=202)
    def options(body: OptionsComparisonJob, request: Request):
        return submit(body, request)

    @app.post("/api/v1/stress-tests", status_code=202)
    def stress(body: StressJob, request: Request):
        return submit(body, request)

    @app.post("/api/v1/models/temporal", status_code=202)
    def temporal(body: TemporalJob, request: Request):
        return submit(body, request)

    @app.post("/api/v1/model-monitoring", status_code=202)
    def monitor(body: DriftJob, request: Request):
        return submit(body, request)

    @app.get("/api/v1/experiments")
    def experiments(request: Request):
        user = authorize(request)
        with app.state.store.connection() as db:
            rows = db.execute(
                "SELECT id,operation,status,created_at FROM jobs WHERE "
                "(owner=? OR ?='admin') AND operation IN "
                "('model_training','strategy_discovery','statistics','portfolio_optimization',"
                "'factor_research','features','temporal_research','model_monitoring','options_research',"
                "'stress_research') ORDER BY created_at DESC LIMIT 100",
                (user["user_id"], user["role"]),
            ).fetchall()
        return envelope(
            request,
            [dict(zip(("id", "operation", "status", "created_at"), r, strict=True)) for r in rows],
        )

    @app.get("/api/v1/models")
    def models(request: Request):
        user = authorize(request)
        with app.state.store.connection() as db:
            rows = db.execute(
                "SELECT j.id,j.status,j.created_at,r.state,r.reviewer,r.at "
                "FROM jobs j LEFT JOIN model_reviews r ON r.job_id=j.id "
                "WHERE j.operation='model_training' AND (j.owner=? OR ?='admin') "
                "ORDER BY j.created_at DESC LIMIT 100",
                (user["user_id"], user["role"]),
            ).fetchall()
        result = []
        for key, status, created, reviewed, reviewer, at in rows:
            job = app.state.store.job(key, user)
            state = "training" if status == "running" else "experimental"
            if job["status"] in {"expired", "failed", "canceled", "interrupted", "timed_out"}:
                state = job["status"]
            elif status == "succeeded":
                state = reviewed or (job["result"] or {}).get("state", "rejected")
            result.append(
                {
                    "id": key,
                    "state": state,
                    "created_at": created,
                    "reviewer": reviewer,
                    "reviewed_at": at,
                }
            )
        return envelope(request, result)

    @app.get("/api/v1/models/{model_id}")
    def model(model_id: str, request: Request):
        return envelope(request, load_model(app.state.store, model_id, authorize(request)))

    @app.post("/api/v1/models/{model_id}/review")
    def review(model_id: str, body: ModelReview, request: Request):
        user = authorize(request, write=True, admin=True)
        load_model(app.state.store, model_id, user)
        if body.state.startswith("approved"):
            raise HTTPException(
                409,
                "Independent strategy replay/risk qualification is absent; "
                "Phase 7 paper execution and Phase 8 agent qualification remain incomplete",
            )
        with app.state.store.connection() as db:
            at = utcnow().isoformat()
            db.execute(
                "INSERT INTO model_review_events VALUES(?,?,?,?,?,?)",
                (uuid4().hex, model_id, body.state, user["user_id"], at, body.note),
            )
            db.execute(
                "INSERT INTO model_reviews VALUES(?,?,?,?,?) ON CONFLICT(job_id) "
                "DO UPDATE SET state=excluded.state,reviewer=excluded.reviewer,"
                "at=excluded.at,note=excluded.note",
                (model_id, body.state, user["user_id"], at, body.note),
            )
        return envelope(request, {"id": model_id, "state": body.state, "execution_eligible": False})
