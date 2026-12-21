"""Observed-time volatility diagnostics; no forecasting or surface fitting."""

from datetime import date, datetime
from typing import Literal, Protocol

import numpy as np
from pydantic import AwareDatetime, Field

from quant_lab.data.models import Candle, Record
from quant_lab.utils.time import utc_instant


class RealizedVolatility(Record):
    underlying: str
    timeframe: str
    adjustment: str
    source: str
    feed: str
    window_start: AwareDatetime
    window_end: AwareDatetime
    latest_input_available_at: AwareDatetime
    observed_at: AwareDatetime
    periods_per_year: float
    sample_count: int
    period_volatility: float
    annualized_volatility: float
    convention: str = "sample standard deviation of log returns; ddof=1"


def realized_volatility(
    candles: tuple[Candle, ...], as_of: datetime, periods_per_year: float
) -> RealizedVolatility:
    if as_of.tzinfo is None or not np.isfinite(periods_per_year) or periods_per_year <= 0:
        raise ValueError("Require aware as_of and explicit positive annualization")
    if len(candles) < 3:
        raise ValueError("At least three price observations are required")
    identities = {
        (c.symbol, c.timeframe, c.adjustment, c.provenance.source, c.provenance.feed)
        for c in candles
    }
    times = [c.provenance.event_time for c in candles]
    if any(t is None for t in times):
        raise ValueError("Volatility inputs require event timestamps")
    absolute_times = [utc_instant(t) for t in times]
    if len(identities) != 1 or any(
        a >= b for a, b in zip(absolute_times, absolute_times[1:], strict=False)
    ):
        raise ValueError("Require one ordered series without duplicate event times")
    cutoff = utc_instant(as_of)
    if any(
        utc_instant(c.provenance.received_at) > cutoff
        or utc_instant(c.provenance.event_time) > cutoff
        for c in candles
    ):
        raise ValueError("Future or unavailable volatility inputs")
    returns = np.diff(np.log([c.close for c in candles]))
    std = float(np.std(returns, ddof=1))
    return RealizedVolatility(
        underlying=candles[0].symbol,
        timeframe=candles[0].timeframe,
        adjustment=candles[0].adjustment,
        source=candles[0].provenance.source,
        feed=candles[0].provenance.feed,
        window_start=times[0],
        window_end=times[-1],
        latest_input_available_at=max((c.provenance.received_at for c in candles), key=utc_instant),
        observed_at=as_of,
        periods_per_year=periods_per_year,
        sample_count=len(returns),
        period_volatility=std,
        annualized_volatility=std * np.sqrt(periods_per_year),
    )


class VolatilityPoint(Record):
    underlying: str
    expiration: date
    strike: float = Field(gt=0)
    right: Literal["call", "put"]
    volatility: float = Field(gt=0)
    observed_at: AwareDatetime
    available_at: AwareDatetime
    source: str


def _validate_points(points: tuple[VolatilityPoint, ...], as_of: datetime) -> None:
    if not points or as_of.tzinfo is None:
        raise ValueError("Require observations and aware as_of")
    if any(
        utc_instant(p.observed_at) > utc_instant(as_of)
        or utc_instant(p.available_at) > utc_instant(as_of)
        or p.expiration < as_of.date()
        for p in points
    ):
        raise ValueError("Future, unavailable or expired volatility observation")


def term_structure(
    points: tuple[VolatilityPoint, ...], as_of: datetime
) -> tuple[VolatilityPoint, ...]:
    _validate_points(points, as_of)
    if len({(p.underlying, p.strike, p.right, p.source) for p in points}) != 1:
        raise ValueError("Compare term structure at fixed strike/right/source/underlying")
    if len({p.expiration for p in points}) != len(points):
        raise ValueError("Duplicate expiry")
    return tuple(sorted(points, key=lambda p: p.expiration))


def skew(points: tuple[VolatilityPoint, ...], as_of: datetime) -> tuple[VolatilityPoint, ...]:
    _validate_points(points, as_of)
    if len({(p.underlying, p.expiration, p.right, p.source) for p in points}) != 1:
        raise ValueError("Compare skew at fixed expiry/right/source/underlying")
    if len({p.strike for p in points}) != len(points):
        raise ValueError("Duplicate strike")
    return tuple(sorted(points, key=lambda p: p.strike))


def implied_realized_spread(
    point: VolatilityPoint, realized: RealizedVolatility, as_of: datetime
) -> float:
    _validate_points((point,), as_of)
    if realized.observed_at > as_of or realized.underlying != point.underlying:
        raise ValueError("Unavailable realized volatility")
    return point.volatility - realized.annualized_volatility


class SkewSummary(Record):
    points: tuple[VolatilityPoint, ...]
    high_minus_low_iv: float
    adjacent_iv_per_strike_unit: tuple[float, ...]
    observed_at: AwareDatetime


def skew_summary(points: tuple[VolatilityPoint, ...], as_of: datetime) -> SkewSummary:
    ordered = skew(points, as_of)
    if len(ordered) < 2:
        raise ValueError("At least two distinct strikes are required for skew slopes")
    return SkewSummary(
        points=ordered,
        high_minus_low_iv=ordered[-1].volatility - ordered[0].volatility,
        adjacent_iv_per_strike_unit=tuple(
            (b.volatility - a.volatility) / (b.strike - a.strike)
            for a, b in zip(ordered, ordered[1:], strict=False)
        ),
        observed_at=as_of,
    )


class VolatilityModel(Protocol):
    """Extension boundary for ARCH/GARCH, SVI, SABR, stochastic vol and regime models."""

    family: Literal["arch", "garch", "svi", "sabr", "stochastic", "regime"]

    def fit(self, observations: tuple[VolatilityPoint, ...], as_of: datetime) -> object: ...
