"""Explicit sample requirements and annualization for research performance."""

import numpy as np
from pydantic import AwareDatetime, Field, model_validator

from quant_lab.data.models import Record
from quant_lab.utils.time import elapsed_seconds, utc_instant


class EquityPoint(Record):
    at: AwareDatetime
    equity: float = Field(gt=0)
    capital_used: float = Field(ge=0)
    gross_exposure: float = Field(ge=0)


class PerformanceReport(Record):
    metrics: dict[str, float | None]
    sample_count: int
    trade_count: int
    periods_per_year: float
    risk_free_rate: float
    undefined: dict[str, str]
    convention: str = "simple period returns; sample ddof=1; ACT/365.25 CAGR; empirical loss VaR"


class MetricConfig(Record):
    periods_per_year: float = Field(gt=0)
    annual_risk_free_rate: float = Field(gt=-1)
    tail_probability: float = Field(default=0.05, gt=0, lt=0.5)
    minimum_returns: int = Field(default=30, ge=2)
    minimum_annualization_days: float = Field(default=30, ge=0)


class TradeOutcome(Record):
    opened_at: AwareDatetime
    closed_at: AwareDatetime
    net_pnl: float
    strategy_id: str | None = None
    lot_id: str | None = None

    @model_validator(mode="after")
    def ordered(self):
        if utc_instant(self.closed_at) < utc_instant(self.opened_at):
            raise ValueError("Trade closes before entry")
        return self


def performance(
    points: tuple[EquityPoint, ...], trades: tuple[TradeOutcome, ...], cfg: MetricConfig
):
    if len(points) < 2 or any(
        utc_instant(a.at) >= utc_instant(b.at) for a, b in zip(points, points[1:], strict=False)
    ):
        raise ValueError("At least two strictly ordered positive equity observations required")
    if any(utc_instant(t.closed_at) > utc_instant(points[-1].at) for t in trades):
        raise ValueError("Unavailable future trade results")
    values = np.array([p.equity for p in points])
    returns = np.diff(values) / values[:-1]
    n, annual = len(returns), cfg.periods_per_year
    elapsed_years = elapsed_seconds(points[-1].at, points[0].at) / (365.25 * 86400)
    rf = (1 + cfg.annual_risk_free_rate) ** (1 / annual) - 1
    excess = returns - rf
    drawdowns = 1 - values / np.maximum.accumulate(values)
    max_dd = float(np.max(drawdowns))
    pnl = np.array([t.net_pnl for t in trades])
    wins, losses = pnl[pnl > 0], pnl[pnl < 0]
    metrics = {
        "total_return": float(values[-1] / values[0] - 1),
        "annualized_return": None,
        "cagr": None,
        "maximum_drawdown": max_dd,
        "sharpe": None,
        "sortino": None,
        "calmar": None,
        "portfolio_volatility": None,
        "value_at_risk": None,
        "conditional_value_at_risk": None,
        "profit_factor": float(wins.sum() / -losses.sum()) if len(losses) else None,
        "win_rate": float(len(wins) / len(pnl)) if len(pnl) else None,
        "average_winning_trade": float(wins.mean()) if len(wins) else None,
        "average_losing_trade": float(losses.mean()) if len(losses) else None,
        "expected_value_per_trade": float(pnl.mean()) if len(pnl) else None,
        "trades_per_year": None,
        "capital_utilization": float(np.mean([p.capital_used / p.equity for p in points[:-1]])),
        "exposure_adjusted_return": None,
    }
    enough_time = elapsed_years * 365.25 >= cfg.minimum_annualization_days
    if enough_time and n >= cfg.minimum_returns:
        metrics["annualized_return"] = float(np.mean(returns) * annual)
        with np.errstate(over="ignore"):
            metrics["cagr"] = float(np.expm1(np.log(values[-1] / values[0]) / elapsed_years))
        metrics["trades_per_year"] = len(pnl) / elapsed_years
        std = float(np.std(returns, ddof=1))
        downside = float(np.sqrt(np.mean(np.minimum(excess, 0) ** 2)))
        metrics["portfolio_volatility"] = std * np.sqrt(annual)
        metrics["sharpe"] = float(excess.mean() / std * np.sqrt(annual)) if std > 1e-14 else None
        metrics["sortino"] = float(excess.mean() / downside * np.sqrt(annual)) if downside else None
        loss = -returns
        var = float(np.quantile(loss, 1 - cfg.tail_probability, method="linear"))
        metrics["value_at_risk"] = var
        metrics["conditional_value_at_risk"] = float(loss[loss >= var].mean())
    metrics["calmar"] = metrics["cagr"] / max_dd if max_dd and metrics["cagr"] is not None else None
    exposure = float(np.mean([p.gross_exposure / p.equity for p in points[:-1]]))
    if exposure:
        metrics["exposure_adjusted_return"] = metrics["total_return"] / exposure
    for positive, name in [(True, "consecutive_wins"), (False, "consecutive_losses")]:
        longest = current = 0
        for trade in pnl:
            match = trade > 0 if positive else trade < 0
            current = current + 1 if match else 0
            longest = max(longest, current)
        metrics[name] = float(longest)
    undefined = {
        k: "insufficient observations or zero denominator" for k, v in metrics.items() if v is None
    }
    # Never serialize overflow/NaN as an apparently valid metric.
    for k, v in metrics.items():
        if v is not None and not np.isfinite(v):
            metrics[k] = None
            undefined[k] = "numeric range exceeded"
    return PerformanceReport(
        metrics=metrics,
        sample_count=n,
        trade_count=len(trades),
        periods_per_year=annual,
        risk_free_rate=cfg.annual_risk_free_rate,
        undefined=undefined,
    )


def correlations(series: dict[str, tuple[float, ...]]):
    if not series or len({len(v) for v in series.values()}) != 1:
        raise ValueError("Require aligned common-timestamp return series")
    keys = sorted(series)
    return {
        a: {
            b: (
                float(np.corrcoef(series[a], series[b])[0, 1])
                if len(series[a]) >= 3 and np.std(series[a]) > 0 and np.std(series[b]) > 0
                else None
            )
            for b in keys
        }
        for a in keys
    }
