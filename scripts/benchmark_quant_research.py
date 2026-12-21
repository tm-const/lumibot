"""Small synthetic CPU benchmark; no provider, brokerage or model-service calls."""

import json
import platform
import resource
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from pydantic import SecretStr

from quant_lab.backtests.validation import MonteCarloConfig, monte_carlo
from quant_lab.data.processing.history import HistoricalDataset
from quant_lab.execution.demo import example_limits
from quant_lab.models.forecasting.classical import LinearArtifact, predict_json
from quant_lab.research.allocation import AllocationRequest, allocate
from quant_lab.research.datasets import build_features
from quant_lab.research.ml import run_ml
from quant_lab.research.provenance import quantitative_identity
from quant_lab.terminal.config import TerminalConfig
from quant_lab.terminal.jobs import JobRunner, create_job
from quant_lab.terminal.quantitative import research_templates
from quant_lab.terminal.services import daily_demo_bundle
from quant_lab.terminal.storage import TerminalStore


def measure(function):
    start = time.perf_counter()
    result = function()
    return result, (time.perf_counter() - start) * 1000


def main():
    # Existing framework adapter enforces both dotenv-disabling flags.
    data, _, _ = daily_demo_bundle()
    templates = research_templates(data, "DEMO")
    payload = data.model_dump_json()
    _, load_ms = measure(lambda: HistoricalDataset.model_validate_json(payload))
    frame, feature_ms = measure(lambda: build_features(data, templates["features"].config))
    plan = templates["model_training"].plan.model_copy(update={"evaluate_test": True})
    model, model_ms = measure(lambda: run_ml(data, plan))
    artifact = LinearArtifact.model_validate(model["artifact"])
    matrix = np.array([frame.rows[-1].values])
    _, inference_ms = measure(lambda: [predict_json(artifact, matrix) for _ in range(1000)])
    bars = data.view(data.created_at).series("bar", "DEMO", bar_interval_seconds=86400)
    returns = tuple(
        b.values["close"] / a.values["close"] - 1 for a, b in zip(bars, bars[1:], strict=False)
    )
    mc_config = MonteCarloConfig(
        seed=42,
        simulations=1000,
        horizon=50,
        block_size=5,
        starting_capital=100000,
        capital_floor=90000,
    )
    _, simulation_ms = measure(lambda: monte_carlo(returns, mc_config))
    times = tuple(b.event_time for b in bars[:40])
    x = np.tile([-0.01, -0.01, 0.01, 0.01], 10)
    y = np.tile([-0.02, 0.02, -0.02, 0.02], 10)
    allocation = AllocationRequest(
        symbols=("SYNTHETIC_A", "SYNTHETIC_B"),
        returns=tuple(zip(x, y, strict=True)),
        observation_times=times,
        availability_times=times,
        training_end=bars[40].event_time,
        sectors=("synthetic_a", "synthetic_b"),
        sector_caps={"synthetic_a": 1, "synthetic_b": 1},
        previous_weights=(0.5, 0.5),
        minimum_weights=(0, 0),
        maximum_weights=(1, 1),
        liquidity_caps=(1, 1),
        invested_fraction=1,
        maximum_turnover=2,
        capital=100,
        existing_reserved_risk=0,
        risk_limits=example_limits().model_copy(update={"minimum_buying_power": 0}),
        method="minimum_variance",
        covariance_shrinkage=0,
        risk_aversion=1,
        transaction_cost_bps=0,
        cvar_confidence=0.95,
    )
    allocated, allocation_ms = measure(lambda: allocate(allocation))
    with tempfile.TemporaryDirectory(prefix="quant-benchmark-") as directory:
        config = TerminalConfig(
            state_dir=Path(directory),
            origin="http://localhost",
            environment="demo",
            admin_token=SecretStr("synthetic-benchmark-access-token-only"),
            worker_enabled=False,
        )
        store = TerminalStore(Path(directory))
        store.bind("demo", "synthetic-benchmark")
        store.add_dataset(
            data,
            owner="admin",
            shared=False,
            environment="demo",
            retention_hours=1,
            title="Synthetic benchmark dataset",
        )
        user = {"user_id": "admin", "role": "admin"}
        created = create_job(
            store, config, user, templates["model_training"], "synthetic-benchmark-job"
        )
        runner = JobRunner(store, config)
        _, worker_ms = measure(runner.run_one)
        worker_job = store.job(created["id"], user)
        if worker_job["status"] != "succeeded":
            raise RuntimeError("Synthetic worker benchmark did not complete")
        worker_metrics = worker_job["result"]["worker_metrics"]
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    report = {
        "synthetic_only": True,
        "execution_eligible": False,
        "hardware": {
            "architecture": platform.machine(),
            "os": platform.system(),
            "python": platform.python_version(),
        },
        "implementation": quantitative_identity(),
        "methodology": (
            "One local CPU run; per-operation first-use imports and caches may contribute; "
            "worker includes spawn/import; not a capacity SLA"
        ),
        "dataset": {
            "events": len(data.events),
            "daily_bars": len(bars),
            "feature_rows": len(frame.rows),
            "features": len(frame.config.features),
            "serialized_bytes": len(payload.encode()),
        },
        "timings_ms": {
            "historical_json_load": load_ms,
            "pit_feature_generation": feature_ms,
            "model_pipeline_including_features": model_ms,
            "inference_one_row_mean_1000_calls": inference_ms / 1000,
            "allocation": allocation_ms,
            "block_bootstrap_1000x50": simulation_ms,
            "spawned_model_job": worker_ms,
        },
        "peak_resident_bytes": peak * (1 if sys.platform == "darwin" else 1024),
        "worker_metrics": worker_metrics,
        "model_artifact_bytes": len(artifact.model_dump_json().encode()),
        "model_result_bytes": len(json.dumps(model).encode()),
        "synthetic_model_comparison": {
            "baseline_validation": model["baseline_validation"],
            "trials": model["trials"],
            "out_of_sample": model["out_of_sample"],
            "robustness": model["robustness"],
        },
        "allocation": allocated["weights"],
        "limitations": [
            "Small synthetic data, not market evidence or large-universe qualification",
            "Sustained utilization, concurrent load, broker interference and GPU not benchmarked",
        ],
    }
    destination = Path("artifacts/phase9")
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "benchmark.json").write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {
                "timings_ms": report["timings_ms"],
                "worker_metrics": worker_metrics,
                "artifact_bytes": report["model_artifact_bytes"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
