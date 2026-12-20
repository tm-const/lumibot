"""QuantStats Lumi adapter with named daily conventions and isolated HTML artifacts."""

import contextlib
import io
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from quant_lab.backtests.replay import BacktestResult


def daily_returns(result: BacktestResult):
    series = pd.Series(
        [p.equity for p in result.equity], index=pd.DatetimeIndex([p.at for p in result.equity])
    )
    # Calendar-day last observed equity; missing days are not padded or forward-filled.
    daily = series.groupby(series.index.tz_convert("America/New_York").date).last()
    daily.index = pd.to_datetime(daily.index)
    return daily.pct_change(fill_method=None).dropna()


def quantstats_report(
    result: BacktestResult, benchmark: BacktestResult | None = None, *, html=False
):
    returns = daily_returns(result)
    if len(returns) < 30 or (returns.index[-1] - returns.index[0]).days < 30:
        return {
            "status": "insufficient_data",
            "source": "quantstats_lumi 1.1.6",
            "minimum_daily_returns": 30,
            "sample_count": len(returns),
            "metrics": {},
            "message": "At least 30 observed daily returns spanning 30 days are required",
        }, None
    import quantstats_lumi as qs

    benchmark_returns = daily_returns(benchmark) if benchmark else None
    if benchmark_returns is not None:
        overlap = returns.index.intersection(benchmark_returns.index)
        if len(overlap) < 30 or (overlap[-1] - overlap[0]).days < 30:
            raise ValueError(
                "Benchmark requires 30 aligned observed daily returns spanning 30 days"
            )
        returns = returns.loc[overlap]
        benchmark_returns = benchmark_returns.loc[overlap]
    rf = result.config.metrics.annual_risk_free_rate
    metrics = {
        "qs_daily_total_return": float(qs.stats.comp(returns)),
        "qs_daily_cagr": float(qs.stats.cagr(returns, periods=252)),
        "qs_daily_sharpe": float(qs.stats.sharpe(returns, rf=rf, periods=252)),
        "qs_daily_sortino": float(qs.stats.sortino(returns, rf=rf, periods=252)),
        "qs_daily_maximum_drawdown": float(qs.stats.max_drawdown(returns)),
        "qs_daily_volatility": float(qs.stats.volatility(returns, periods=252)),
        "qs_daily_calmar": float(qs.stats.calmar(returns, periods=252)),
    }
    metrics = {k: v if np.isfinite(v) else None for k, v in metrics.items()}
    dd = qs.stats.to_drawdown_series(returns)
    details = qs.stats.drawdown_details(dd)
    monthly = qs.stats.monthly_returns(returns, prepare_returns=False)
    rolling_sharpe = qs.stats.rolling_sharpe(
        returns, rf=rf, rolling_period=30, periods_per_year=252, prepare_returns=False
    )
    rolling_vol = qs.stats.rolling_volatility(
        returns, rolling_period=30, periods_per_year=252, prepare_returns=False
    )

    def points(series):
        return [
            {
                "at": t.isoformat() + "Z",
                "value": float(v) if pd.notna(v) and np.isfinite(v) else None,
            }
            for t, v in series.items()
        ]

    payload = {
        "status": "available",
        "source": "quantstats_lumi 1.1.6",
        "metrics": metrics,
        "sample_count": len(returns),
        "periods_per_year": 252,
        "annual_risk_free_rate": rf,
        "conventions": "Daily observed equity; QS 252-period convention; separate research metrics",
        "monthly_returns": monthly.where(pd.notna(monthly), None).to_dict(orient="index"),
        "annual_returns": {
            str(k): float(v) for k, v in qs.utils.aggregate_returns(returns, "year").items()
        },
        "rolling_sharpe": points(rolling_sharpe),
        "rolling_volatility": points(rolling_vol),
        "drawdown": points(dd),
        "drawdown_duration_days": float(details["days"].max()) if not details.empty else 0,
        "benchmark": points(benchmark_returns) if benchmark_returns is not None else None,
        "benchmark_assumption": "explicit aligned backtest"
        if benchmark
        else "none; no benchmark download",
        "return_distribution": [float(v) for v in returns],
    }
    content = None
    if html:
        with tempfile.TemporaryDirectory(prefix="quant-report-") as temp:
            path = Path(temp) / "tearsheet.html"
            # Library diagnostics can contain backend details; never return them as API errors.
            with (
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                qs.reports.html(
                    returns,
                    benchmark=benchmark_returns,
                    rf=rf,
                    periods_per_year=252,
                    output=str(path),
                    title="Quant research report — " + result.config.version,
                    match_dates=True,
                    download_filename="research-report.html",
                )
            content = path.read_bytes()
    return payload, content
