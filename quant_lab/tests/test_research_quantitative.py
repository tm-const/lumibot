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
