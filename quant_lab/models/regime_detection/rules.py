"""Deterministic overlapping regimes; strength is not a probability of future returns."""

import numpy as np
from pydantic import AwareDatetime, Field, model_validator

from quant_lab.data.models import Record
from quant_lab.data.processing.history import HistoricalView


class RegimeConfig(Record):
    version: str = "rules-1.0"
    bar_interval_seconds: float = Field(default=86400, gt=0)
    fast_window: int = Field(default=10, ge=2)
    slow_window: int = Field(default=30, ge=3)
    volatility_window: int = Field(default=10, ge=2)
    percentile_window: int = Field(default=30, ge=3)
    periods_per_year: float = Field(default=252, gt=0)
    trend_threshold: float = Field(default=0.01, gt=0)
    expansion_ratio: float = Field(default=1.25, gt=1)
    stress_volume_ratio: float = Field(default=2, gt=1)
    stress_atr_fraction: float = Field(default=0.04, gt=0)
    near_iv_symbol: str | None = None
    far_iv_symbol: str | None = None
    minimum_iv_samples: int = Field(default=10, ge=2)
    maximum_iv_age_seconds: float = Field(default=345600, gt=0)
    maximum_bar_age_seconds: float = Field(default=345600, gt=0)

    @model_validator(mode="after")
    def windows(self):
        if self.fast_window >= self.slow_window:
            raise ValueError("Fast window must precede slow window")
        if (self.near_iv_symbol is None) != (self.far_iv_symbol is None):
            raise ValueError("Both near and far IV instruments are required")
        return self


class RegimeResult(Record):
    at: AwareDatetime
    symbol: str
    labels: tuple[str, ...]
    strength: dict[str, float]
    indicators: dict[str, float | None]
    quality: tuple[str, ...]
    explanation: tuple[str, ...]
    ruleset_version: str
    dataset_id: str
    latest_available_at: AwareDatetime | None


def classify(view: HistoricalView, symbol: str, cfg: RegimeConfig | None = None):
    cfg = cfg or RegimeConfig()
    rows = view.series("bar", symbol, bar_interval_seconds=cfg.bar_interval_seconds)
    minimum = max(
        cfg.slow_window,
        cfg.volatility_window + cfg.percentile_window + 1,
        2 * cfg.volatility_window + 1,
        15,
    )
    bad = []
    if len(rows) < minimum:
        bad.append("insufficient_data")
    if rows and (view.as_of - rows[-1].event_time).total_seconds() > cfg.maximum_bar_age_seconds:
        bad.append("stale_history")
    if bad:
        return RegimeResult(
            at=view.as_of,
            symbol=symbol,
            labels=("unknown",),
            strength={"unknown": 0},
            indicators={},
            quality=tuple(bad),
            explanation=tuple(bad),
            ruleset_version=cfg.version,
            dataset_id=view.dataset_id,
            latest_available_at=max((r.available_at for r in rows), default=None),
        )
    closes = np.array([r.values["close"] for r in rows])
    high = np.array([r.values["high"] for r in rows])
    low = np.array([r.values["low"] for r in rows])
    volumes = np.array([r.values["volume"] for r in rows])
    returns = np.diff(np.log(closes))
    w = cfg.volatility_window
    rv = float(np.std(returns[-w:], ddof=1) * np.sqrt(cfg.periods_per_year))
    prior = float(np.std(returns[-2 * w : -w], ddof=1) * np.sqrt(cfg.periods_per_year))
    history = np.array(
        [
            np.std(returns[i - w : i], ddof=1) * np.sqrt(cfg.periods_per_year)
            for i in range(w, len(returns) + 1)
        ]
    )[-cfg.percentile_window :]
    # Midrank convention handles a flat series without calling it a high-vol regime.
    percentile = float((np.sum(history < rv) + 0.5 * np.sum(history == rv)) / len(history))
    fast, slow = float(closes[-cfg.fast_window :].mean()), float(closes[-cfg.slow_window :].mean())
    trend = fast / slow - 1
    true_ranges = np.maximum(
        high[1:] - low[1:], np.maximum(abs(high[1:] - closes[:-1]), abs(low[1:] - closes[:-1]))
    )
    atr = float(true_ranges[-14:].mean())
    changes = np.diff(closes[-15:])
    gain, loss = np.maximum(changes, 0).mean(), -np.minimum(changes, 0).mean()
    rsi = float(100 - 100 / (1 + gain / loss)) if loss else (100.0 if gain else 50.0)
    baseline_volume = float(volumes[-cfg.slow_window : -1].mean())
    volume_ratio = float(volumes[-1] / baseline_volume) if baseline_volume else None
    ivs = view.series("iv", symbol)
    iv = (
        ivs[-1].values["value"]
        if ivs and (view.as_of - ivs[-1].event_time).total_seconds() <= cfg.maximum_iv_age_seconds
        else None
    )
    past_iv = [e.values["value"] for e in ivs]
    iv_range = max(past_iv) - min(past_iv) if past_iv else 0
    enough_iv = len(past_iv) >= cfg.minimum_iv_samples and iv is not None
    iv_rank = (iv - min(past_iv)) / iv_range if iv_range and enough_iv else None
    iv_percentile = sum(v <= iv for v in past_iv) / len(past_iv) if enough_iv else None
    term_slope = None
    if cfg.near_iv_symbol:
        info = {i.symbol: i for i in view.instruments}
        near, far = info.get(cfg.near_iv_symbol), info.get(cfg.far_iv_symbol)
        if (
            near
            and far
            and near.contract
            and far.contract
            and near.underlying == far.underlying == symbol
            and near.contract.right == far.contract.right
            and near.contract.strike == far.contract.strike
            and view.as_of < near.expires_at < far.expires_at
        ):
            a = view.latest("iv", near.symbol, max_age_seconds=cfg.maximum_iv_age_seconds)
            b = view.latest("iv", far.symbol, max_age_seconds=cfg.maximum_iv_age_seconds)
            if a and b:
                term_slope = b.values["value"] - a.values["value"]
    indicators = {
        "sma_fast": fast,
        "sma_slow": slow,
        "trend_fraction": trend,
        "atr": atr,
        "rsi": rsi,
        "realized_volatility": rv,
        "historical_volatility_percentile": percentile,
        "volatility_ratio": rv / prior if prior > 1e-14 else None,
        "momentum": float(closes[-1] / closes[-cfg.fast_window] - 1),
        "drawdown": float(1 - closes[-1] / np.max(closes)),
        "volume_ratio": volume_ratio,
        "iv": iv,
        "iv_rank": iv_rank,
        "iv_percentile": iv_percentile,
        "iv_term_slope": term_slope,
    }
    trend_label = (
        "bullish_trend"
        if trend > cfg.trend_threshold
        else "bearish_trend"
        if trend < -cfg.trend_threshold
        else "sideways"
    )
    labels = [trend_label]
    strengths = {
        trend_label: min(1.0, abs(trend) / cfg.trend_threshold)
        if trend_label != "sideways"
        else max(0.0, 1 - abs(trend) / cfg.trend_threshold)
    }
    if rv < 1e-14 or percentile <= 0.2:
        labels.append("low_volatility")
        strengths["low_volatility"] = 1 - percentile
    elif percentile >= 0.8:
        labels.append("high_volatility")
        strengths["high_volatility"] = percentile
    if prior > 1e-14:
        if rv / prior >= cfg.expansion_ratio:
            labels.append("volatility_expansion")
            strengths["volatility_expansion"] = min(1, rv / prior - 1)
        elif rv / prior <= 1 / cfg.expansion_ratio:
            labels.append("volatility_contraction")
            strengths["volatility_contraction"] = 1 - rv / prior
    if (
        volume_ratio is not None
        and volume_ratio >= cfg.stress_volume_ratio
        and atr / closes[-1] >= cfg.stress_atr_fraction
    ):
        labels.append("liquidity_stress")
        strengths["liquidity_stress"] = min(1, volume_ratio / cfg.stress_volume_ratio - 1)
    quality = ("iv_unavailable",) if iv is None else ()
    if any(e.nature != "observed" for e in rows):
        quality += ("synthetic_or_model_history",)
    return RegimeResult(
        at=view.as_of,
        symbol=symbol,
        labels=tuple(labels),
        strength=strengths,
        indicators=indicators,
        quality=quality,
        explanation=(
            f"SMA relative spread {trend:.6f}; RV percentile {percentile:.3f}",
            "Deterministic rule strength; not forecast probability",
        ),
        ruleset_version=cfg.version,
        dataset_id=view.dataset_id,
        latest_available_at=max(e.available_at for e in (*rows, *ivs)),
    )
