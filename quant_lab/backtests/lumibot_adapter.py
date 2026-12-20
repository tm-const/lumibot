"""Lazy LumiBot lifecycle bridge; upstream public framework is unchanged."""

import os
from datetime import timedelta


def require_offline_framework_environment():
    for name in ("PYTHON_DOTENV_DISABLED", "LUMIBOT_DISABLE_DOTENV"):
        if os.environ.get(name, "").lower() not in {"1", "true"}:
            raise RuntimeError(
                f"Research framework imports require {name}=1 to disable dotenv search"
            )


def run_with_lumibot(dataset, policy, timestamps, signal, *, output_directory):
    """Drive strict research replay from real LumiBot on_trading_iteration events.

    Framework broker is backtesting-only; all research cash/fills remain in Replay.
    No upstream submit_order or theoretical price fallback is used. Quotes/metadata
    are selected by the replay clock; the Pandas frame supplies only a session clock.
    """
    require_offline_framework_environment()
    import pandas as pd

    from lumibot.backtesting import PandasDataBacktesting
    from lumibot.entities import Asset, Data
    from lumibot.strategies import Strategy
    from quant_lab.backtests.replay import Replay

    replay = Replay(dataset, policy)
    times = tuple(timestamps)
    if not times or tuple(sorted(set(times))) != times:
        raise ValueError("Strictly ordered research timestamps required")
    # Framework minute scheduling; sub-minute events require the pure replay driver.
    if any(t.second or t.microsecond for t in times):
        raise ValueError("LumiBot bridge requires minute-aligned events")
    asset = Asset("RESEARCHCLOCK", asset_type="stock")
    index = pd.date_range(times[0], times[-1] + timedelta(minutes=1), freq="min")
    frame = pd.DataFrame(
        {"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1.0}, index=index
    )
    clock_data = {asset: Data(asset, frame, timestep="minute")}
    remaining = list(times)

    class ResearchLifecycle(Strategy):
        def initialize(self):
            self.sleeptime = "1M"
            self.set_market("NYSE")

        def on_trading_iteration(self):
            current = self.get_datetime()
            # Never consume a future observation if the framework changes cadence.
            while remaining and remaining[0] <= current:
                at = remaining.pop(0)
                view = replay.step(at)
                for order in signal(view, tuple(replay.lots.values())):
                    replay.submit(order, at)

    output_directory.mkdir(parents=True, exist_ok=True)
    ResearchLifecycle.run_backtest(
        PandasDataBacktesting,
        times[0],
        times[-1] + timedelta(minutes=1),
        pandas_data=clock_data,
        budget=policy.starting_capital,
        benchmark_asset=None,
        risk_free_rate=policy.metrics.annual_risk_free_rate,
        parameters={},
        analyze_backtest=False,
        show_plot=False,
        show_tearsheet=False,
        save_tearsheet=False,
        save_stats_file=False,
        save_logfile=False,
        show_progress_bar=False,
        quiet_logs=True,
        logfile=str(output_directory / "framework.log"),
        minutes_before_closing=0,
        minutes_before_opening=0,
    )
    if remaining:
        raise ValueError("LumiBot lifecycle did not consume every configured replay event")
    return replay.result()
