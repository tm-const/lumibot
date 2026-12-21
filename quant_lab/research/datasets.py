"""Point-in-time features and separate retrospective labels; no fills or imputation."""

from datetime import timedelta
from importlib.metadata import version
from importlib.resources import files
from math import floor
from typing import Literal

import numpy as np
from pydantic import AwareDatetime, Field, model_validator

from quant_lab.data.models import Record
from quant_lab.data.processing.history import HistoricalDataset
from quant_lab.execution.domain import fingerprint
from quant_lab.models.regime_detection.rules import RegimeConfig, classify
from quant_lab.risk.market import session

FeatureID = Literal[
    "return_1",
    "log_return_1",
    "close",
    "volume",
    "trend_fraction",
    "momentum",
    "rsi",
    "atr",
    "realized_volatility",
    "drawdown",
    "volume_ratio",
    "iv",
    "iv_rank",
    "iv_percentile",
    "spread",
    "delta",
    "gamma",
    "theta",
    "vega",
    "rho",
    "open_interest",
    "dte",
]


class FeatureDefinition(Record):
    feature_id: FeatureID
    version: str = "pit-features-1"
    methodology: str
    required_inputs: tuple[str, ...]
    minimum_observations: int
    normalization: str = "none; preprocessing belongs to the training-only pipeline"
    missing_policy: str = "null with reason; never silently imputed"


def feature_registry():
    direct = {
        "return_1": ("last completed close / prior close - 1", ("bar",), 2),
        "log_return_1": ("log(last completed close / prior close)", ("bar",), 2),
        "close": ("latest completed raw close; no execution claim", ("bar",), 1),
        "volume": ("volume of latest completed bar", ("bar",), 1),
        "spread": ("fresh underlying ask minus bid per share", ("quote",), 0),
        "dte": ("selected contract expiry date minus decision date", ("contract",), 0),
    }
    for name in (
        "trend_fraction",
        "momentum",
        "rsi",
        "atr",
        "realized_volatility",
        "drawdown",
        "volume_ratio",
        "iv",
        "iv_rank",
        "iv_percentile",
    ):
        direct[name] = (
            "existing regime rules: " + name,
            ("bar", "iv") if name.startswith("iv") else ("bar",),
            41,
        )
    for name in ("delta", "gamma", "theta", "vega", "rho"):
        direct[name] = ("fresh explicitly dated normalized contract analytic; " + name, ("iv",), 0)
    direct["open_interest"] = ("dated contract open interest from fresh quote", ("quote",), 0)
    return tuple(
        FeatureDefinition(
            feature_id=k, methodology=v[0], required_inputs=v[1], minimum_observations=v[2]
        )
        for k, v in direct.items()
    )


class FeatureConfig(Record):
    symbol: str = Field(min_length=1, max_length=40)
    timestamps: tuple[AwareDatetime, ...] = Field(min_length=1, max_length=500)
    features: tuple[FeatureID, ...] = Field(min_length=1, max_length=20)
    interval_seconds: Literal[60, 86400]
    periods_per_year: float = Field(gt=0, le=1000000)
    maximum_bar_age_seconds: float = Field(gt=0, le=604800)
    maximum_quote_age_seconds: float = Field(gt=0, le=120)
    option_symbol: str | None = Field(default=None, max_length=80)
    calendar: Literal["XNYS"] = "XNYS"
    currency: Literal["USD"] = "USD"
    adjustment: Literal["raw_reject_corporate_actions"] = "raw_reject_corporate_actions"

    @model_validator(mode="after")
    def clock(self):
        if tuple(sorted(set(self.timestamps))) != self.timestamps:
            raise ValueError("Feature decision times must be strictly ordered")
        if len(set(self.features)) != len(self.features):
            raise ValueError("Duplicate feature identifiers")
        return self


class FeatureRow(Record):
    at: AwareDatetime
    feature_available_at: AwareDatetime | None
    values: tuple[float | None, ...]
    flags: tuple[str, ...]

    @model_validator(mode="after")
    def available(self):
        if self.feature_available_at and self.feature_available_at > self.at:
            raise ValueError("Future information cannot enter features")
        return self


class FeatureFrame(Record):
    dataset_id: str
    config: FeatureConfig
    rows: tuple[FeatureRow, ...]
    implementation: dict
    universe_policy: str
    data_export_policy: str
    warnings: tuple[str, ...]

    @model_validator(mode="after")
    def aligned(self):
        if tuple(r.at for r in self.rows) != self.config.timestamps or any(
            len(r.values) != len(self.config.features) for r in self.rows
        ):
            raise ValueError("Feature rows must match the declared clock and schema")
        return self

    @property
    def frame_id(self):
        return fingerprint(self)


class LabelConfig(Record):
    target: Literal["net_return", "direction", "future_volatility", "maximum_drawdown"]
    horizon_bars: int = Field(ge=1, le=252, strict=True)
    execution_delay_bars: int = Field(ge=1, le=20, strict=True)
    round_trip_cost_bps: float = Field(ge=0, le=1000)
    round_trip_slippage_bps: float = Field(ge=0, le=1000)
    as_of: AwareDatetime


class LabelRow(Record):
    at: AwareDatetime
    entry_at: AwareDatetime | None
    label_end: AwareDatetime | None
    label_available_at: AwareDatetime | None
    expected_label_end: AwareDatetime
    value: float | None
    flags: tuple[str, ...]


def research_identity():
    root = files("quant_lab")
    sources = {
        path: root.joinpath(path).read_text()
        for path in (
            "utils/time.py",
            "research/datasets.py",
            "data/processing/history.py",
            "models/regime_detection/rules.py",
        )
    }
    return {
        "implementation_id": fingerprint(sources),
        "versions": {name: version(name) for name in ("numpy", "pandas", "scipy", "pydantic")},
    }


def _continuous(rows, interval):
    """Regular NYSE completed bars only; a missing session is not a zero return."""
    for row in rows:
        opened, closed = session(row.event_time.date())
        if closed is None:
            return False
        if interval == 86400 and row.event_time != closed:
            return False
        if interval == 60 and not opened < row.event_time <= closed:
            return False
    for a, b in zip(rows, rows[1:], strict=False):
        if interval == 60 and a.event_time.date() == b.event_time.date():
            if (b.event_time - a.event_time).total_seconds() != interval:
                return False
        else:
            day = a.event_time.date() + timedelta(days=1)
            while session(day)[1] is None:
                day += timedelta(days=1)
            if b.event_time.date() != day:
                return False
            if interval == 60:
                if a.event_time != session(a.event_time.date())[1]:
                    return False
                if b.event_time != session(day)[0] + timedelta(seconds=60):
                    return False
    return True


def _actions(view, symbol, start, end):
    return any(
        e.symbol == symbol and e.kind in {"split", "dividend"} and start <= e.event_time <= end
        for e in view.events
    )


def _next_bar(at, interval):
    day = at.date()
    while True:
        opened, closed = session(day)
        if closed is not None and at < closed:
            if interval == 86400:
                return closed
            step = max(1, floor((at - opened).total_seconds() / 60) + 1)
            candidate = opened + timedelta(minutes=step)
            if candidate <= closed:
                return candidate
        day += timedelta(days=1)


def build_features(data: HistoricalDataset, config: FeatureConfig):
    data = HistoricalDataset.model_validate_json(data.model_dump_json())
    config = FeatureConfig.model_validate_json(config.model_dump_json())
    if config.timestamps[-1] > data.created_at or len(data.events) > 30000:
        raise ValueError("Feature clock exceeds snapshot or bounded dataset envelope")
    declared = {i.symbol: i for i in data.instruments}
    if config.symbol not in declared or declared[config.symbol].asset_class != "equity":
        raise ValueError("Initial feature research requires an explicit equity/ETF history")
    definitions = {d.feature_id: d for d in feature_registry()}
    lookback = max(definitions[f].minimum_observations for f in config.features)
    rows = []
    regime_config = RegimeConfig(
        bar_interval_seconds=config.interval_seconds,
        periods_per_year=config.periods_per_year,
        maximum_bar_age_seconds=config.maximum_bar_age_seconds,
    )
    regime_features = {
        "trend_fraction",
        "momentum",
        "rsi",
        "atr",
        "realized_volatility",
        "drawdown",
        "volume_ratio",
        "iv",
        "iv_rank",
        "iv_percentile",
    }
    for at in config.timestamps:
        view = data.view(at)
        bars = view.series("bar", config.symbol, bar_interval_seconds=config.interval_seconds)
        flags, used, values = [], [], {}
        metadata_times = [i.available_at for i in view.instruments if i.symbol == config.symbol]
        membership = view.latest("membership", config.symbol)
        if view.universe_policy == "point_in_time_membership" and membership:
            metadata_times.append(membership.available_at)
        eligible = view.eligible(config.symbol)
        if not eligible:
            flags.append("ineligible_at_decision")
        window = bars if "drawdown" in config.features else bars[-max(lookback, 2) :]
        usable = bool(bars) and eligible
        if bars:
            if (at - bars[-1].event_time).total_seconds() > config.maximum_bar_age_seconds:
                flags.append("stale_history")
                usable = False
            if not _continuous(window, config.interval_seconds):
                flags.append("missing_or_misaligned_bar")
                usable = False
            if _actions(view, config.symbol, window[0].event_time, at):
                flags.append("unadjusted_corporate_action")
                usable = False
        else:
            flags.append("missing_history")
        if usable:
            used.extend(window)
            values.update(close=bars[-1].values["close"], volume=bars[-1].values["volume"])
            if len(bars) >= 2:
                ratio = bars[-1].values["close"] / bars[-2].values["close"]
                values.update(return_1=ratio - 1, log_return_1=float(np.log(ratio)))
            if regime_features.intersection(config.features):
                result = classify(view, config.symbol, regime_config)
                values.update(result.indicators)
                used.extend(view.series("iv", config.symbol))
                flags.extend(result.quality)
        quote = view.latest(
            "quote", config.symbol, max_age_seconds=config.maximum_quote_age_seconds
        )
        if eligible and quote and "spread" in config.features:
            values["spread"] = quote.values["ask"] - quote.values["bid"]
            used.append(quote)
        if config.option_symbol and eligible:
            instrument = next(
                (i for i in view.instruments if i.symbol == config.option_symbol), None
            )
            if (
                instrument is None
                or instrument.contract is None
                or instrument.underlying != config.symbol
            ):
                flags.append("missing_or_mismatched_option")
            elif at < instrument.expires_at:
                metadata_times.append(instrument.available_at)
                values["dte"] = (instrument.contract.expiration - at.date()).days
                analytic = view.latest(
                    "iv", config.option_symbol, max_age_seconds=config.maximum_quote_age_seconds
                )
                if analytic:
                    values.update(
                        {
                            key: analytic.values.get(key)
                            for key in ("delta", "gamma", "theta", "vega", "rho")
                        }
                    )
                    used.append(analytic)
                option_quote = view.latest(
                    "quote", config.option_symbol, max_age_seconds=config.maximum_quote_age_seconds
                )
                if (
                    option_quote
                    and option_quote.open_interest_date is not None
                    and option_quote.open_interest_date == at.date()
                ):
                    values["open_interest"] = option_quote.values.get("open_interest")
                    used.append(option_quote)
        selected = tuple(values.get(feature) for feature in config.features)
        flags.extend(
            "unavailable:" + feature
            for feature, value in zip(config.features, selected, strict=True)
            if value is None
        )
        rows.append(
            FeatureRow(
                at=at,
                feature_available_at=max(
                    [e.available_at for e in used] + metadata_times, default=None
                ),
                values=selected,
                flags=tuple(dict.fromkeys(flags)),
            )
        )
    return FeatureFrame(
        dataset_id=data.dataset_id,
        config=config,
        rows=tuple(rows),
        implementation=research_identity(),
        universe_policy=data.universe_policy,
        data_export_policy=data.data_export_policy,
        warnings=(
            "Raw completed-bar features; no filling or currency conversion",
            "Fixed universes may be survivorship-biased",
            "Missing values and delisted outcomes require explicit treatment",
        ),
    )


def build_labels(data: HistoricalDataset, frame: FeatureFrame, config: LabelConfig):
    data = HistoricalDataset.model_validate_json(data.model_dump_json())
    frame = FeatureFrame.model_validate_json(frame.model_dump_json())
    config = LabelConfig.model_validate_json(config.model_dump_json())
    if data.dataset_id != frame.dataset_id or config.as_of > data.created_at:
        raise ValueError("Labels require the same immutable dataset and a covered cutoff")
    if config.as_of < frame.config.timestamps[-1]:
        raise ValueError("Outcome cutoff must not precede feature decisions")
    view = data.view(config.as_of)
    bars = view.series(
        "bar", frame.config.symbol, bar_interval_seconds=frame.config.interval_seconds
    )
    result = []
    for row in frame.rows:
        future = [e for e in bars if e.event_time > row.at]
        index = config.execution_delay_bars - 1
        window = future[index : index + config.horizon_bars + 1]
        expected_entry = row.at
        for _ in range(config.execution_delay_bars):
            expected_entry = _next_bar(expected_entry, frame.config.interval_seconds)
        expected_end = expected_entry
        for _ in range(config.horizon_bars):
            expected_end = _next_bar(expected_end, frame.config.interval_seconds)
        anchor = [e for e in bars if e.event_time <= row.at]
        flags = []
        if expected_end > config.as_of:
            flags.append("outcome_extends_cutoff")
        if len(window) != config.horizon_bars + 1:
            flags.append("missing_future_outcome")
        elif (
            window[0].event_time != expected_entry
            or window[-1].event_time != expected_end
            or not anchor
            or not _continuous(
                [anchor[-1]] + future[: index + config.horizon_bars + 1],
                frame.config.interval_seconds,
            )
        ):
            flags.append("missing_or_misaligned_outcome")
        elif _actions(view, frame.config.symbol, window[0].event_time, window[-1].event_time):
            flags.append("unadjusted_corporate_action")
        if "ineligible_at_decision" in row.flags:
            flags.append("ineligible_at_decision")
        value = None
        if not flags:
            prices = np.asarray([e.values["close"] for e in window])
            net = float(
                prices[-1] / prices[0]
                - 1
                - (config.round_trip_cost_bps + config.round_trip_slippage_bps) / 10000
            )
            if config.target == "net_return":
                value = net
            elif config.target == "direction":
                value = float(net > 0)
            elif config.target == "maximum_drawdown":
                value = float(np.max(1 - prices / np.maximum.accumulate(prices)))
            elif len(prices) >= 3:
                value = float(
                    np.std(np.diff(np.log(prices)), ddof=1) * np.sqrt(frame.config.periods_per_year)
                )
            else:
                flags.append("insufficient_volatility_horizon")
        complete = len(window) == config.horizon_bars + 1
        result.append(
            LabelRow(
                at=row.at,
                entry_at=window[0].event_time if window else None,
                label_end=window[-1].event_time if complete else None,
                label_available_at=max(e.available_at for e in window) if complete else None,
                expected_label_end=expected_end,
                value=value,
                flags=tuple(flags),
            )
        )
    return {
        "dataset_id": data.dataset_id,
        "feature_frame_id": frame.frame_id,
        "config": config.model_dump(mode="json"),
        "rows": [row.model_dump(mode="json") for row in result],
        "methodology": "Retrospective next-completed-bar close proxy; not executable fills",
        "cost_convention": "round-trip cost/slippage basis points deducted once from simple return",
        "execution_eligible": False,
    }


def feature_summary(frame: FeatureFrame):
    columns = []
    for index, name in enumerate(frame.config.features):
        values = [r.values[index] for r in frame.rows if r.values[index] is not None]
        columns.append(
            {
                "feature": name,
                "observations": len(frame.rows),
                "missing": len(frame.rows) - len(values),
                "mean": float(np.mean(values)) if values else None,
                "std": float(np.std(values, ddof=1)) if len(values) > 1 else None,
                "minimum": min(values) if values else None,
                "maximum": max(values) if values else None,
            }
        )
    return {
        "columns": columns,
        "methodology": "Available-value summaries; missing counts retained; no imputation",
    }
