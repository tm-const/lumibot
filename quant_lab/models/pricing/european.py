"""European BSM research valuation with explicit continuous-dividend assumptions."""

import math
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator
from scipy.optimize import brentq
from scipy.special import ndtr

from quant_lab.data.models import Record
from quant_lab.utils.time import elapsed_seconds


class ModelInputs(Record):
    spot: float = Field(gt=0)
    strike: float = Field(gt=0)
    right: Literal["call", "put"]
    observed_at: AwareDatetime
    expires_at: AwareDatetime
    volatility: float = Field(ge=0, le=10)
    risk_free_rate: float = Field(ge=-1, le=1)
    dividend_yield: float = Field(ge=-1, le=1)

    @model_validator(mode="after")
    def dates(self):
        if not 0 <= self.years <= 100:
            raise ValueError("Expiry must be at or after observation and within 100 ACT/365 years")
        return self

    @property
    def years(self) -> float:
        return elapsed_seconds(self.expires_at, self.observed_at) / (365 * 86400)


class GreekExposure(Record):
    """Per share or scaled dollar exposure; delta is not restricted after aggregation.

    Delta: price change/$ spot; gamma: delta change/$ spot; theta: price/day;
    vega and rho: price per +1 percentage point of vol and annual rate.
    """

    delta: float
    gamma: float
    theta: float
    vega: float
    rho: float

    def scaled(self, units: float) -> "GreekExposure":
        return GreekExposure(**{k: v * units for k, v in self.model_dump().items()})


def sum_greeks(values) -> GreekExposure:
    totals = dict.fromkeys(GreekExposure.model_fields, 0.0)
    for value in values:
        for key in totals:
            totals[key] += getattr(value, key)
    return GreekExposure(**totals)


class ModelValue(Record):
    model: Literal["european_bsm"] = "european_bsm"
    source: Literal["local_model"] = "local_model"
    theoretical_value: float
    intrinsic_value: float
    extrinsic_value: float
    greeks: GreekExposure | None
    inputs: ModelInputs
    warnings: tuple[str, ...]


def intrinsic(spot: float, strike: float, right: str) -> float:
    if not all(math.isfinite(x) and x >= 0 for x in (spot, strike)):
        raise ValueError("Intrinsic requires finite nonnegative prices")
    if right not in {"call", "put"}:
        raise ValueError("Unknown option right")
    return max(0.0, spot - strike if right == "call" else strike - spot)


def price(inputs: ModelInputs) -> ModelValue:
    s, k, t, sigma = inputs.spot, inputs.strike, inputs.years, inputs.volatility
    r, q = inputs.risk_free_rate, inputs.dividend_yield
    direction = 1 if inputs.right == "call" else -1
    immediate = intrinsic(s, k, inputs.right)
    warnings = [
        "European valuation; not exact American value or an executable quote",
        "Continuous dividend yield; discrete cash dividends and assignment are excluded",
    ]
    greeks = None
    if t == 0:
        value = immediate
        warnings.append("At expiry: Greeks are undefined at the payoff kink and omitted")
    elif sigma == 0:
        value = max(0.0, direction * (s * math.exp(-q * t) - k * math.exp(-r * t)))
        warnings.append("Zero-volatility deterministic limit; Greeks omitted")
    else:
        root_t = math.sqrt(t)
        d1 = (math.log(s / k) + (r - q + sigma * sigma / 2) * t) / (sigma * root_t)
        d2 = d1 - sigma * root_t
        ds, dk = math.exp(-q * t), math.exp(-r * t)
        density = math.exp(-d1 * d1 / 2) / math.sqrt(2 * math.pi)
        n1, n2 = float(ndtr(direction * d1)), float(ndtr(direction * d2))
        value = direction * (s * ds * n1 - k * dk * n2)
        theta_year = (
            -s * ds * density * sigma / (2 * root_t)
            - direction * r * k * dk * n2
            + direction * q * s * ds * n1
        )
        greeks = GreekExposure(
            delta=direction * ds * n1,
            gamma=ds * density / (s * sigma * root_t),
            theta=theta_year / 365,
            vega=s * ds * density * root_t * 0.01,
            rho=direction * k * t * dk * n2 * 0.01,
        )
    if value < immediate:
        warnings.append("European extrinsic below immediate intrinsic; not an American price bound")
    return ModelValue(
        theoretical_value=value,
        intrinsic_value=immediate,
        extrinsic_value=value - immediate,
        greeks=greeks,
        inputs=inputs,
        warnings=tuple(warnings),
    )


class IVResult(Record):
    volatility: float | None
    status: Literal[
        "converged",
        "zero_volatility_boundary",
        "outside_price_bounds",
        "outside_volatility_bracket",
        "nonconverged",
    ]
    iterations: int = 0
    price_error: float | None = None


def implied_volatility(
    target: float,
    inputs: ModelInputs,
    *,
    lower: float = 1e-8,
    upper: float = 5,
    tolerance: float = 1e-8,
    max_iterations: int = 100,
) -> IVResult:
    if (
        not math.isfinite(target)
        or target < 0
        or inputs.years <= 0
        or not 0 < lower < upper <= 10
        or not math.isfinite(tolerance)
        or tolerance <= 0
        or not isinstance(max_iterations, int)
        or max_iterations < 1
    ):
        raise ValueError("Invalid IV inputs, expiry, bracket or solver controls")
    t = inputs.years
    discounted_s = inputs.spot * math.exp(-inputs.dividend_yield * t)
    discounted_k = inputs.strike * math.exp(-inputs.risk_free_rate * t)
    floor = max(
        0.0, discounted_s - discounted_k if inputs.right == "call" else discounted_k - discounted_s
    )
    ceiling = discounted_s if inputs.right == "call" else discounted_k
    if target < floor - tolerance or target >= ceiling:
        return IVResult(volatility=None, status="outside_price_bounds")
    if abs(target - floor) <= tolerance:
        return IVResult(volatility=0, status="zero_volatility_boundary", price_error=floor - target)

    def objective(vol):
        return price(inputs.model_copy(update={"volatility": vol})).theoretical_value - target

    if objective(lower) * objective(upper) > 0:
        return IVResult(volatility=None, status="outside_volatility_bracket")
    try:
        root, result = brentq(
            objective,
            lower,
            upper,
            xtol=tolerance,
            maxiter=max_iterations,
            full_output=True,
            disp=False,
        )
    except (ValueError, RuntimeError):
        return IVResult(volatility=None, status="nonconverged")
    if not result.converged:
        return IVResult(volatility=None, status="nonconverged")
    return IVResult(
        volatility=root,
        status="converged",
        iterations=max(0, result.iterations),
        price_error=objective(root),
    )
