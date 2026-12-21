"""Phase 11 independent arithmetic/quadrature and absolute-time audit fixtures."""

import math
import random
import statistics
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError
from scipy.integrate import quad

from quant_lab.backtests.metrics import EquityPoint, MetricConfig, TradeOutcome, performance
from quant_lab.data.models import AssetClass, OptionQuote, Provenance
from quant_lab.data.processing.history import (
    HistoricalDataset,
    HistoricalEvent,
    HistoricalInstrument,
    HistoricalView,
)
from quant_lab.models.pricing.european import ModelInputs, price

NY = ZoneInfo("America/New_York")
AT = datetime(2026, 1, 2, 15, tzinfo=UTC)


def inputs(**updates):
    return ModelInputs(
        **(
            {
                "spot": 100,
                "strike": 100,
                "right": "call",
                "observed_at": AT,
                "expires_at": AT + timedelta(days=365),
                "volatility": 0.2,
                "risk_free_rate": 0.04,
                "dividend_yield": 0.01,
            }
            | updates
        )
    )


@pytest.mark.parametrize("month,day,actual_hours", [(3, 7, 47), (10, 31, 49)])
def test_option_tenor_uses_elapsed_time_across_dst(month, day, actual_hours):
    at = datetime(2026, month, day, 12, tzinfo=NY)
    end = at + timedelta(days=2)
    model = inputs(observed_at=at, expires_at=end)
    assert model.years * 365 * 24 == pytest.approx(actual_hours)
    utc_model = inputs(observed_at=at.astimezone(UTC), expires_at=end.astimezone(UTC))
    assert price(model).theoretical_value == price(utc_model).theoretical_value


def fold_history(events):
    return HistoricalDataset(
        provider="synthetic",
        license_label="synthetic audit",
        data_export_policy="synthetic_fixture",
        universe_policy="fixed_research_universe",
        created_at=datetime(2026, 11, 1, 3, tzinfo=NY),
        code_version="audit-v1",
        instruments=(
            HistoricalInstrument(
                symbol="SYNTH",
                underlying="SYNTH",
                asset_class="equity",
                available_at=datetime(2026, 10, 30, tzinfo=UTC),
                sector="synthetic",
            ),
        ),
        events=events,
    )


def fold_quote(fold):
    at = datetime(2026, 11, 1, 1, 15, fold=fold, tzinfo=NY)
    return HistoricalEvent(
        kind="quote",
        symbol="SYNTH",
        event_time=at,
        available_at=at,
        source="synthetic",
        nature="synthetic",
        values={"bid": 99, "ask": 101, "bid_size": 1, "ask_size": 1},
    )


def test_repeated_hour_cannot_leak_future_history_or_collapse_distinct_events():
    first, second = fold_quote(0), fold_quote(1)
    later_only = fold_history((second,))
    assert later_only.view(first.event_time).events == ()
    with pytest.raises(ValidationError):
        HistoricalView(
            as_of=first.event_time,
            dataset_id=later_only.dataset_id,
            instruments=later_only.instruments,
            events=(second,),
            universe_policy="fixed_research_universe",
        )
    both = fold_history((first, second))
    assert both.view(first.event_time).events == (first,)
    assert both.view(second.event_time).events == (first, second)
    assert (
        fold_history((first,)).view(second.event_time).latest("quote", "SYNTH", max_age_seconds=60)
        is None
    )


def test_quote_freshness_uses_absolute_elapsed_time_during_repeated_hour():
    first, second = fold_quote(0).event_time, fold_quote(1).event_time
    quote = OptionQuote(
        symbol="SYNTH",
        bid=1,
        ask=1.1,
        bid_size=1,
        ask_size=1,
        provenance=Provenance(
            source="synthetic",
            feed="synthetic",
            asset_class=AssetClass.OPTION,
            event_time=first,
            received_at=first,
            nature=("synthetic",),
        ),
    )
    assert "stale" in quote.quality(second, 60).flags


@pytest.mark.parametrize("risk_free", [0, 0.03])
def test_hand_calculated_metrics_and_quantstats_reference(risk_free):
    # Exactly one ACT/365.25 year; three period returns +10%, -20%, +25%.
    values = (100, 110, 88, 110)
    points = tuple(
        EquityPoint(
            at=AT + timedelta(days=121.75 * i), equity=v, capital_used=v / 2, gross_exposure=v * 2
        )
        for i, v in enumerate(values)
    )
    trades = tuple(
        TradeOutcome(opened_at=AT, closed_at=points[-1].at, net_pnl=v) for v in (20, -10, 0, 5, -5)
    )
    cfg = MetricConfig(
        periods_per_year=3,
        annual_risk_free_rate=risk_free,
        tail_probability=0.25,
        minimum_returns=2,
        minimum_annualization_days=0,
    )
    result = performance(points, trades, cfg).metrics
    returns = (0.1, -0.2, 0.25)
    excess = tuple(r - ((1 + risk_free) ** (1 / 3) - 1) for r in returns)
    expected = {
        "total_return": 0.1,
        "annualized_return": 0.15,
        "cagr": 0.1,
        "maximum_drawdown": 0.2,
        "calmar": 0.5,
        "portfolio_volatility": statistics.stdev(returns) * math.sqrt(3),
        "sharpe": statistics.mean(excess) / statistics.stdev(returns) * math.sqrt(3),
        "sortino": statistics.mean(excess)
        / math.sqrt(sum(min(r, 0) ** 2 for r in excess) / 3)
        * math.sqrt(3),
        "value_at_risk": 0.05,
        "conditional_value_at_risk": 0.2,
        "profit_factor": 5 / 3,
        "win_rate": 0.4,
        "average_winning_trade": 12.5,
        "average_losing_trade": -7.5,
        "expected_value_per_trade": 2,
        "capital_utilization": 0.5,
        "exposure_adjusted_return": 0.05,
        "trades_per_year": 5,
        "consecutive_wins": 1,
        "consecutive_losses": 1,
    }
    assert result == pytest.approx(expected, abs=1e-12)
    if risk_free == 0:
        import pandas as pd
        import quantstats_lumi as qs

        series = pd.Series(returns, index=pd.date_range("2026-01-02", periods=3, freq="D"))
        assert result["sharpe"] == pytest.approx(qs.stats.sharpe(series, periods=3))
        assert result["sortino"] == pytest.approx(qs.stats.sortino(series, periods=3))
        assert result["total_return"] == pytest.approx(qs.stats.comp(series))
        assert result["maximum_drawdown"] == pytest.approx(-qs.stats.max_drawdown(series))


def test_cagr_and_trade_ordering_use_instants_across_dst_fold():
    start = datetime(2026, 11, 1, 1, 15, fold=0, tzinfo=NY)
    end = datetime(2026, 11, 1, 1, 45, fold=1, tzinfo=NY)
    points = tuple(
        EquityPoint(at=t, equity=v, capital_used=0, gross_exposure=0)
        for t, v in [(start, 100), (start + timedelta(minutes=15), 100.00001), (end, 100.00002)]
    )
    cfg = MetricConfig(
        periods_per_year=2, annual_risk_free_rate=0, minimum_returns=2, minimum_annualization_days=0
    )
    expected = (100.00002 / 100) ** (365.25 * 86400 / 5400) - 1
    assert performance(points, (), cfg).metrics["cagr"] == pytest.approx(expected)
    with pytest.raises(ValidationError):
        TradeOutcome(opened_at=end, closed_at=start + timedelta(minutes=40), net_pnl=0)


@pytest.mark.parametrize("right", ["call", "put"])
@pytest.mark.parametrize(
    "spot,strike,vol,rate,yield_,days",
    [
        (100, 100, 0.25, 0.03, 0.01, 365),
        (130, 100, 0.2, -0.02, 0.06, 730),
        (70, 100, 0.35, 0.08, 0, 15),
        (400, 100, 0.01, 0, 0, 365),
        (25, 100, 0.01, 0.03, 0.01, 365),
        (100, 100, 0.0001, 0, 0, 1),
        (100, 101, 1.5, 0.01, 0.02, 0.25),
        (100, 100, 0.3, 0.02, 0.01, 3650),
    ],
)
def test_bsm_price_matches_independent_discounted_payoff_quadrature(
    right, spot, strike, vol, rate, yield_, days
):
    # Numerical risk-neutral expectation, independent of the engine's normal-CDF formula.
    t = days / 365
    threshold = (math.log(strike / spot) - (rate - yield_ - vol * vol / 2) * t) / (
        vol * math.sqrt(t)
    )
    direction = 1 if right == "call" else -1

    def integrand(z):
        terminal = spot * math.exp((rate - yield_ - vol * vol / 2) * t + vol * math.sqrt(t) * z)
        return (
            max(0, direction * (terminal - strike)) * math.exp(-z * z / 2) / math.sqrt(2 * math.pi)
        )

    lower, upper = (max(-12, threshold), 12) if right == "call" else (-12, min(12, threshold))
    reference = (
        math.exp(-rate * t) * quad(integrand, lower, upper, epsabs=1e-10)[0] if lower < upper else 0
    )
    value = price(
        inputs(
            spot=spot,
            strike=strike,
            right=right,
            volatility=vol,
            risk_free_rate=rate,
            dividend_yield=yield_,
            expires_at=AT + timedelta(days=days),
        )
    )
    assert value.theoretical_value == pytest.approx(reference, rel=1e-8, abs=1e-9)
    assert value.extrinsic_value == pytest.approx(value.theoretical_value - value.intrinsic_value)
    assert "European" in value.warnings[0]


def test_scanner_rejects_chain_from_later_repeated_hour():
    from quant_lab.data.scanner import ScanFilters, scan
    from quant_lab.strategies.demo import synthetic_chain

    chain = synthetic_chain()
    later = fold_quote(1).event_time
    future = chain.model_copy(
        update={"provenance": chain.provenance.model_copy(update={"received_at": later})}
    )
    with pytest.raises(ValueError, match="unavailable"):
        scan(future, ScanFilters(), fold_quote(0).event_time)


def test_risk_approval_ttl_is_absolute_even_when_clock_crosses_dst_fold(book):
    from quant_lab.execution.demo import example_limits
    from quant_lab.risk.engine import RiskEngine

    ledger, _, _, market, intent = book
    now = datetime(2026, 11, 1, 1, 59, 59, tzinfo=NY)
    limits = example_limits()
    result = RiskEngine(limits).assess(intent, ledger.account(), ledger.portfolio(now), market, now)
    actual = (result.expires_at.astimezone(UTC) - now.astimezone(UTC)).total_seconds()
    assert actual == limits.approval_ttl_seconds
    assert not result.approved  # A stale synthetic market remains denied.


pytest_plugins = ["quant_lab.tests.test_risk_execution"]


def test_log_volatility_preserves_ordered_instants_through_repeated_hour():
    from quant_lab.data.models import Candle
    from quant_lab.models.volatility.analytics import realized_volatility

    stamps = (
        datetime(2026, 11, 1, 1, 0, tzinfo=NY),
        datetime(2026, 11, 1, 1, 30, tzinfo=NY),
        datetime(2026, 11, 1, 1, 0, fold=1, tzinfo=NY),
        datetime(2026, 11, 1, 1, 30, fold=1, tzinfo=NY),
    )
    values = (100, 110, 99, 108.9)
    candles = tuple(
        Candle(
            symbol="SYNTH",
            timeframe="30Min",
            open=v,
            high=v,
            low=v,
            close=v,
            volume=1,
            provenance=Provenance(
                source="synthetic",
                feed="synthetic",
                asset_class=AssetClass.EQUITY,
                event_time=t,
                received_at=t,
                nature=("synthetic",),
            ),
        )
        for t, v in zip(stamps, values, strict=True)
    )
    result = realized_volatility(candles, stamps[-1], 252)
    logs = tuple(math.log(b / a) for a, b in zip(values, values[1:], strict=False))
    assert result.period_volatility == pytest.approx(statistics.stdev(logs))
    assert result.annualized_volatility == pytest.approx(statistics.stdev(logs) * math.sqrt(252))
    assert result.window_start.isoformat() == stamps[0].isoformat()
    assert result.window_end.isoformat() == stamps[-1].isoformat()
    missing = (
        candles[0].model_copy(
            update={"provenance": candles[0].provenance.model_copy(update={"event_time": None})}
        ),
        *candles[1:],
    )
    with pytest.raises(ValueError, match="timestamp"):
        realized_volatility(missing, stamps[-1], 252)


def test_statistics_descriptives_and_slope_match_independent_sample_moments():
    from quant_lab.research.statistics import StatisticalRequest, statistical_research

    rng = random.Random(19)
    x = tuple(rng.gauss(0, 1) for _ in range(60))
    y = tuple(1 + 2 * v + 0.1 * rng.gauss(0, 1) for v in x)
    result = statistical_research(
        StatisticalRequest(x=x, y=y, seed=7, block_length=4, hac_lags=2, bootstrap_samples=100)
    )
    slope = statistics.covariance(x, y) / statistics.variance(x)
    intercept = statistics.mean(y) - slope * statistics.mean(x)
    assert result["descriptive"]["mean"] == pytest.approx(statistics.mean(x))
    assert result["descriptive"]["std"] == pytest.approx(statistics.stdev(x))
    assert result["paired"]["ols_hac"]["coefficients"] == pytest.approx([intercept, slope])
    assert result["execution_eligible"] is False


def test_volatility_curve_rejects_future_observation_in_repeated_hour():
    from quant_lab.models.volatility.analytics import VolatilityPoint, term_structure

    point = VolatilityPoint(
        underlying="SYNTH",
        expiration=AT.date().replace(year=2027),
        strike=100,
        right="call",
        volatility=0.2,
        observed_at=fold_quote(1).event_time,
        available_at=fold_quote(1).event_time,
        source="synthetic",
    )
    with pytest.raises(ValueError, match="Future"):
        term_structure((point,), fold_quote(0).event_time)


@pytest.mark.parametrize(
    "module_name,function_name,key",
    [
        ("quant_lab.backtests.provenance", "implementation_identity", "implementation_id"),
        ("quant_lab.research.provenance", "quantitative_identity", "source_id"),
        ("quant_lab.research.datasets", "research_identity", "implementation_id"),
        ("quant_lab.research.ml", "ml_identity", "source_id"),
    ],
)
def test_reproducibility_identity_includes_absolute_clock_implementation(
    monkeypatch, module_name, function_name, key
):
    import importlib

    module = importlib.import_module(module_name)
    original = module.files
    function = getattr(module, function_name)
    before = function()[key]

    class Source:
        def __init__(self, path):
            self.path = path

        def read_text(self):
            value = original("quant_lab").joinpath(self.path).read_text()
            return (
                value + "\n# synthetic changed clock implementation\n"
                if self.path == "utils/time.py"
                else value
            )

    class Root:
        def joinpath(self, path):
            return Source(path)

    monkeypatch.setattr(
        module, "files", lambda package: Root() if package == "quant_lab" else original(package)
    )
    assert function()[key] != before
