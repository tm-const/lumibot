"""Deterministic adversarial checks for research data, estimators and constraints."""

from datetime import date, timedelta

import numpy as np
import pytest
from pydantic import ValidationError

from quant_lab.data.processing.history import (
    HistoricalDataset,
    HistoricalEvent,
    HistoricalInstrument,
)
from quant_lab.research.datasets import (
    FeatureConfig,
    FeatureFrame,
    LabelConfig,
    build_features,
    build_labels,
    feature_registry,
)
from quant_lab.risk.market import session


@pytest.fixture(scope="module")
def research_history():
    times, day = [], date(2025, 1, 2)
    while len(times) < 180:
        close = session(day)[1]
        if close:
            times.append(close)
        day += timedelta(days=1)
    rng = np.random.default_rng(917)
    prices = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.012, len(times))))
    events = tuple(
        HistoricalEvent(
            kind="bar",
            symbol="SYNTH",
            event_time=at,
            available_at=at,
            source="synthetic_research_fixture",
            nature="synthetic",
            values={"open": p, "high": p + 1, "low": p - 1, "close": p, "volume": 1000 + n},
            bar_interval_seconds=86400,
        )
        for n, (at, p) in enumerate(zip(times, prices, strict=True))
    )
    data = HistoricalDataset(
        provider="synthetic_fixture",
        license_label="synthetic test only",
        data_export_policy="synthetic_fixture",
        instruments=(
            HistoricalInstrument(
                symbol="SYNTH",
                underlying="SYNTH",
                asset_class="equity",
                available_at=times[0],
            ),
        ),
        events=events,
        universe_policy="fixed_research_universe",
        created_at=times[-1],
        code_version="synthetic-fixture-1",
    )
    return data, tuple(times)


def feature_config(times, **kwargs):
    return FeatureConfig(
        symbol="SYNTH",
        timestamps=times,
        features=("return_1", "close", "volume"),
        interval_seconds=86400,
        periods_per_year=252,
        maximum_bar_age_seconds=86400,
        maximum_quote_age_seconds=60,
        **kwargs,
    )


def label_config(at, **kwargs):
    return LabelConfig(
        target="net_return",
        horizon_bars=2,
        execution_delay_bars=1,
        round_trip_cost_bps=10,
        round_trip_slippage_bps=20,
        as_of=at,
        **kwargs,
    )


def test_feature_availability_revisions_and_missing_data(research_history):
    data, times = research_history
    config = feature_config(times[:4])
    frame = build_features(data, config)
    original = data.events[2]
    revised = original.model_copy(
        update={
            "available_at": times[4],
            "values": {**original.values, "close": original.values["close"] + 0.5},
        }
    )
    changed = data.model_copy(update={"events": (*data.events, revised)})
    assert build_features(changed, config).rows == frame.rows
    assert frame.rows[0].values[0] is None
    assert all(r.feature_available_at <= r.at for r in frame.rows)
    assert frame.dataset_id != changed.dataset_id
    with pytest.raises(ValidationError, match="Future information"):
        type(frame.rows[0]).model_validate(
            {
                **frame.rows[0].model_dump(),
                "feature_available_at": times[-1],
            }
        )
    with pytest.raises(ValidationError, match="schema"):
        FeatureFrame.model_validate({**frame.model_dump(), "rows": frame.rows[:1]})
    assert len({d.feature_id for d in feature_registry()}) == len(feature_registry())


def test_features_reject_split_gaps_and_ineligible_membership(research_history):
    data, times = research_history
    action = HistoricalEvent(
        kind="split",
        symbol="SYNTH",
        event_time=times[2],
        available_at=times[2],
        source="fixture",
        nature="synthetic",
        values={"ratio": 2},
    )
    split = data.model_copy(update={"events": (*data.events, action)})
    row = build_features(split, feature_config((times[2],))).rows[0]
    assert row.values == (None, None, None)
    assert "unadjusted_corporate_action" in row.flags
    gap = data.model_copy(update={"events": data.events[:1] + data.events[2:]})
    assert (
        "missing_or_misaligned_bar"
        in build_features(gap, feature_config((times[2],))).rows[0].flags
    )
    pit = data.model_copy(update={"universe_policy": "point_in_time_membership"})
    assert build_features(pit, feature_config((times[2],))).rows[0].values == (None, None, None)


def test_label_delay_costs_missing_outcomes_and_no_feature_leakage(research_history):
    data, times = research_history
    frame = build_features(data, feature_config((times[1], times[-1])))
    labels = build_labels(data, frame, label_config(times[-1]))
    first, last = labels["rows"]
    expected = data.events[4].values["close"] / data.events[2].values["close"] - 1 - 0.003
    assert first["value"] == pytest.approx(expected)
    assert first["entry_at"] == times[2].isoformat().replace("+00:00", "Z")
    assert last["value"] is None and "missing_future_outcome" in last["flags"]
    assert labels["execution_eligible"] is False
    # An absent entry bar must never shift the target to the next observed session.
    gap = data.model_copy(update={"events": data.events[:2] + data.events[3:]})
    gframe = build_features(gap, feature_config((times[1],)))
    assert build_labels(gap, gframe, label_config(times[-1]))["rows"][0]["value"] is None
    with pytest.raises(ValueError, match="same immutable dataset"):
        build_labels(gap, frame, label_config(times[-1]))


def test_existing_regime_indicators_used_with_explicit_warmup(research_history):
    data, times = research_history
    config = feature_config((times[20], times[50])).model_copy(
        update={
            "features": ("rsi", "realized_volatility", "iv", "delta"),
        }
    )
    rows = build_features(data, config).rows
    assert rows[0].values == (None, None, None, None)
    assert 0 <= rows[1].values[0] <= 100 and rows[1].values[1] > 0
    assert rows[1].values[2:] == (None, None)


def test_statistics_known_slope_block_bootstrap_and_null():
    from quant_lab.research.statistics import StatisticalRequest, statistical_research

    rng = np.random.default_rng(19)
    x = rng.normal(size=160)
    y = 2 + 3 * x + rng.normal(0, 0.05, len(x))
    q = StatisticalRequest(x=tuple(x), y=tuple(y), seed=12, block_length=5, hac_lags=3)
    report = statistical_research(q)
    assert report["paired"]["ols_hac"]["coefficients"][1] == pytest.approx(3, abs=0.03)
    assert report == statistical_research(q)
    assert all(t["holm_p_value"] >= t["p_value"] for t in report["tests"])
    null = StatisticalRequest(
        x=tuple(x), y=tuple(rng.normal(size=len(x))), seed=1, block_length=5, hac_lags=3
    )
    assert abs(statistical_research(null)["paired"]["pearson"]) < 0.2
    with pytest.raises(ValidationError):
        StatisticalRequest(x=(1.0,) * 40, seed=0, block_length=4, hac_lags=2)


def test_factor_missing_outcomes_remain_visible(research_history):
    from quant_lab.research.factors import FactorObservation, FactorRequest, factor_research

    _, times = research_history
    rows = tuple(
        FactorObservation(
            symbol=f"ASSET{i}",
            at=times[2],
            available_at=times[2],
            value=i,
            future_return=i / 100,
            outcome_available_at=times[3],
        )
        for i in range(4)
    )
    q = FactorRequest(
        observations=rows,
        evaluation_as_of=times[4],
        universe_policy="synthetic fixed research universe",
        methodology="fixture",
    )
    report = factor_research(q)["periods"][0]
    assert report["rank_information_coefficient"] == pytest.approx(1)
    missing = rows[-1].model_copy(update={"future_return": None, "outcome_available_at": None})
    report = factor_research(q.model_copy(update={"observations": (*rows[:-1], missing)}))[
        "periods"
    ][0]
    assert report["information_coefficient"] is None
    assert report["missing_or_unavailable_outcomes"] == 1


def test_temporal_forecast_and_regime_training_isolation(research_history):
    from quant_lab.research.regimes import RegimeObservation, RegimeStudy, compare_regimes
    from quant_lab.research.statistics import ForecastRequest, temporal_baselines

    _, times = research_history
    rng = np.random.default_rng(62)
    returns = rng.normal(0, 0.01, 120)
    report = temporal_baselines(
        ForecastRequest(
            returns=tuple(returns[:70]), ar_lags=2, steps=3, ewma_decay=0.94, periods_per_year=252
        )
    )
    assert len(report["forecast"]) == len(report["conditional_normal_ci95"]) == 3
    rows = tuple(
        RegimeObservation(at=t, available_at=t, simple_return=r)
        for t, r in zip(times[:120], returns, strict=True)
    )
    q = RegimeStudy(observations=rows, training_observations=70, window=10, clusters=2, seed=17)
    first = compare_regimes(q)
    changed = tuple(
        r.model_copy(update={"simple_return": r.simple_return * 5}) if i >= 70 else r
        for i, r in enumerate(rows)
    )
    second = compare_regimes(q.model_copy(update={"observations": changed}))
    assert first["centers_training_units"] == second["centers_training_units"]
    assert first["training_transition_frequencies"] == second["training_transition_frequencies"]
    assert first["rows"][60]["evaluation"] == "training_fit"
    assert first["rows"][61]["evaluation"] == "filtered_out_of_sample"


def ml_plan(times, **updates):
    from quant_lab.models.forecasting.classical import ModelSpec
    from quant_lab.research.ml import MLPlan, ResearchSplit

    plan = MLPlan(
        hypothesis="Synthetic one-day return research, with no profitability claim",
        features=feature_config(times[41:174]),
        label=label_config(times[-1]).model_copy(update={"horizon_bars": 1}),
        split=ResearchSplit(
            training_end=times[90],
            validation_end=times[120],
            calibration_end=times[145],
            test_end=times[174],
            purge_seconds=0,
            embargo_seconds=0,
        ),
        candidates=(ModelSpec(kind="ridge", alpha=0.1), ModelSpec(kind="linear")),
        maximum_trials=2,
        seed=51,
    )
    return type(plan).model_validate({**plan.model_dump(), **updates})


def test_ml_training_scaler_purge_and_untouched_holdout(research_history):
    from quant_lab.models.forecasting.classical import LinearArtifact, predict_json
    from quant_lab.research.ml import prepare_partitions, run_ml

    data, times = research_history
    plan = ml_plan(times)
    frame, _, parts, counts = prepare_partitions(data, plan)
    report = run_ml(data, plan)
    assert report["out_of_sample"] is None and len(counts) == 3
    assert all(r.at < plan.split.calibration_end for r in frame.rows)
    assert max(r.available_at for r in parts[0]) < plan.split.training_end
    artifact = LinearArtifact.model_validate(report["artifact"])
    assert artifact.mean == pytest.approx(np.mean([r.features for r in parts[0]], axis=0))
    assert artifact.checksum == report["artifact_checksum"]
    assert counts[0]["purged_labels"] == 2
    # Deliberately contaminate final-test values and remove final-test outcomes.
    changed = data.model_copy(
        update={"events": tuple(e for e in data.events if e.event_time < times[145])}
    )
    second = run_ml(changed, plan)
    assert second["artifact"] == report["artifact"]
    assert second["selected_trial"] == report["selected_trial"]
    assert predict_json(artifact, [parts[1][0].features]).shape == (1,)
    assert report["robustness"]["passed"] is False
    with pytest.raises(ValueError, match="finite inputs"):
        predict_json(artifact, [[float("nan")] * len(artifact.feature_ids)])


def test_ml_final_test_calibration_and_missing_input_denial(research_history):
    from quant_lab.models.forecasting.classical import ModelSpec
    from quant_lab.research.ml import run_ml

    data, times = research_history
    plan = ml_plan(times, evaluate_test=True)
    report = run_ml(data, plan)
    assert report["out_of_sample"]["candidate"]["samples"] >= 20
    assert report["artifact"]["residual_radius"] >= 0
    assert report["execution_eligible"] is False
    classification = plan.model_copy(
        update={
            "label": plan.label.model_copy(update={"target": "direction"}),
            "candidates": (ModelSpec(kind="logistic"),),
        }
    )
    calibrated = run_ml(data, classification)
    assert calibrated["artifact"]["calibration"] is not None
    assert 0 <= calibrated["out_of_sample"]["candidate"]["brier"] <= 1
    assert all(0 <= p <= 1 for p in calibrated["out_of_sample"]["predictions"])
    missing = data.model_copy(
        update={"events": tuple(e for e in data.events if e.event_time != times[65])}
    )
    with pytest.raises(ValueError, match="Incomplete"):
        run_ml(missing, plan)


def test_safe_artifact_matches_sklearn_and_rejects_shape():
    from sklearn.linear_model import Ridge
    from sklearn.preprocessing import StandardScaler

    from quant_lab.models.forecasting.classical import (
        LinearArtifact,
        ModelSpec,
        fit_linear,
        predict_json,
    )

    rng = np.random.default_rng(77)
    x = rng.normal(size=(50, 3))
    y = 3 * x[:, 0] - x[:, 1] + 0.1 * rng.normal(size=50)
    artifact = fit_linear(
        x, y, ("a", "b", "c"), "fixture", ModelSpec(kind="ridge", alpha=2), "regression", 7
    )
    scaler = StandardScaler().fit(x)
    native = Ridge(alpha=2).fit(scaler.transform(x), y)
    assert predict_json(artifact, x) == pytest.approx(native.predict(scaler.transform(x)))
    with pytest.raises(ValidationError, match="shape"):
        LinearArtifact.model_validate({**artifact.model_dump(), "coefficients": [1]})


def allocation_request(times, **updates):
    from quant_lab.execution.demo import example_limits
    from quant_lab.research.allocation import AllocationRequest

    # Orthogonal centered columns give a known diagonal covariance ratio 1:4.
    x = np.tile([-0.01, -0.01, 0.01, 0.01], 10)
    y = np.tile([-0.02, 0.02, -0.02, 0.02], 10)
    request = AllocationRequest(
        symbols=("ONE", "TWO"),
        returns=tuple(zip(x, y, strict=True)),
        observation_times=times[:40],
        availability_times=times[:40],
        training_end=times[40],
        sectors=("a", "b"),
        sector_caps={"a": 1, "b": 1},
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
    return AllocationRequest.model_validate({**request.model_dump(), **updates})


def test_allocation_analytical_solution_and_hard_constraints(research_history):
    from quant_lab.research.allocation import allocate

    _, times = research_history
    q = allocation_request(times)
    result = allocate(q)
    assert result["weights"]["ONE"] == pytest.approx(0.8, abs=0.001)
    assert result["weights"]["TWO"] == pytest.approx(0.2, abs=0.001)
    assert not result["constraint_violations"]
    constrained = allocate(q.model_copy(update={"maximum_weights": (0.6, 0.9)}))
    assert constrained["weights"]["ONE"] <= 0.600001
    cvar = allocate(q.model_copy(update={"method": "cvar", "maximum_turnover": 0.2}))
    assert cvar["turnover"] <= 0.200001
    assert cvar["execution_eligible"] is False
    with pytest.raises(ValueError, match="defaults to deny"):
        allocate(q.model_copy(update={"risk_limits": None}))
    with pytest.raises(ValueError, match="No allocation"):
        allocate(q.model_copy(update={"maximum_turnover": 0, "maximum_weights": (0.4, 1)}))
    with pytest.raises(ValidationError, match="training cutoff"):
        allocation_request(times, training_end=times[10])
