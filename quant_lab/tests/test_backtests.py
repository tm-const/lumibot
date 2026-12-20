"""Offline point-in-time research qualification with deterministic synthetic fixtures."""

from datetime import timedelta

import numpy as np
import pytest
from pydantic import ValidationError

from quant_lab.backtests.cli import Experiment, evaluate_experiment, synthetic_demo
from quant_lab.backtests.examples import (
    example_dataset,
    example_order,
    example_orders,
    example_policy,
)
from quant_lab.backtests.metrics import (
    EquityPoint,
    MetricConfig,
    TradeOutcome,
    correlations,
    performance,
)
from quant_lab.backtests.replay import (
    Replay,
    ResearchLeg,
    ResearchOrder,
    atomic_package_fill,
    run_backtest,
)
from quant_lab.backtests.storage import ResearchStore
from quant_lab.backtests.validation import (
    LabeledSample,
    MonteCarloConfig,
    chronological_folds,
    monte_carlo,
    walk_forward,
)
from quant_lab.data.processing.history import (
    HistoricalCache,
    HistoricalDataset,
    HistoricalEvent,
    LocalHistoricalProvider,
)
from quant_lab.data.storage.local import MarketStore
from quant_lab.execution.demo import SIM_TIME, example_intent, example_limits, synthetic_market
from quant_lab.execution.domain import AccountState, PortfolioState
from quant_lab.models.regime_detection.rules import RegimeConfig, classify
from quant_lab.risk.engine import RiskEngine
from quant_lab.strategies.registry import StrategyRegistry
from quant_lab.strategies.selection import (
    ScoreRule,
    ScoringConfig,
    ScoringEvidence,
    SelectionCandidate,
    recommend,
    score_components,
)


@pytest.fixture(scope="module")
def history():
    return example_dataset()


def test_history_normalization_revision_and_future_observation(history):
    data, times = history
    old = next(
        e
        for e in data.events
        if e.kind == "quote" and e.symbol == "ALTX" and e.event_time == times[0]
    )
    correction = old.model_copy(
        update={"available_at": times[2], "values": {**old.values, "ask": 99.0}}
    )
    changed = data.model_copy(update={"events": (*data.events, correction)})
    assert changed.view(times[1]).latest("quote", "ALTX").values["ask"] != 99
    assert changed.view(times[2]).series("quote", "ALTX")[0].values["ask"] == 99
    assert all(
        e.available_at <= times[1] and e.event_time <= times[1]
        for e in changed.view(times[1]).events
    )
    with pytest.raises(ValidationError):
        HistoricalEvent.model_validate(
            {**old.model_dump(), "available_at": times[0] - timedelta(seconds=1)}
        )
    with pytest.raises(ValidationError):
        HistoricalDataset.model_validate({**data.model_dump(), "events": (*data.events, old)})


def test_history_provider_and_retention_immutable_snapshot(history, tmp_path):
    data, times = history
    path = tmp_path / "history.json"
    path.write_text(data.model_dump_json())
    provider = LocalHistoricalProvider.from_json(path)
    with pytest.raises(ValueError):
        provider.load(times[1], times[0], ("ALTX",))
    with pytest.raises(ValueError):
        provider.load(times[0], times[-1], ("UNKNOWN",))
    subset = provider.load(times[0], times[2], ("ALTX",))
    assert all(e.symbol in {"ALTX", "USD"} for e in subset.events)
    market = MarketStore(tmp_path / "market.duckdb")
    try:
        cache = HistoricalCache(market)
        key = cache.put(data, now=times[-1], retention=timedelta(hours=1))
        cache.put(data, now=times[-1] + timedelta(minutes=1), retention=timedelta(days=30))
        assert cache.get(key, now=times[-1]).dataset_id == key
        assert cache.get(key, now=times[-1] + timedelta(hours=1)) is None
        cache.purge_expired(times[-1] + timedelta(hours=2))
    finally:
        market.close()


def test_point_in_time_membership_is_not_todays_survivor_list(history):
    data, times = history
    event = HistoricalEvent(
        kind="membership",
        symbol="ALTX",
        event_time=times[1],
        available_at=times[1],
        source="synthetic_fixture",
        nature="synthetic",
        values={"listed": 0},
    )
    changed = data.model_copy(update={"events": (*data.events, event)})
    assert changed.view(times[0]).eligible("ALTX")
    assert not changed.view(times[1]).eligible("ALTX")


def test_atomic_package_all_legs_and_signed_cash():
    legs = (
        ResearchLeg(symbol="A", signed_ratio=1),
        ResearchLeg(symbol="B", signed_ratio=-2),
        ResearchLeg(symbol="C", signed_ratio=1),
    )
    assert atomic_package_fill(legs, {"A": 300, "B": 200, "C": 150}, 2, 51) == 100
    assert atomic_package_fill(legs, {"A": 300, "B": 200, "C": 150}, 2, 49) is None
    assert atomic_package_fill(legs, {"A": 100, "B": 200, "C": 150}, 2, -149) == -300


def test_repeatable_portfolio_costs_shared_capital_and_closed_trades(history):
    data, times = history
    orders = example_orders(data, times)

    def signal(view, lots):
        return [o for o in orders if o.created_at == view.as_of]

    first = run_backtest(data, example_policy(), times, signal)
    second = run_backtest(data, example_policy(), times, signal)
    assert first.model_dump_json() == second.model_dump_json()
    assert not first.open_lots and len(first.trades) == 2
    assert first.equity[-1].equity == pytest.approx(100000 + sum(t.net_pnl for t in first.trades))
    assert sum(j.get("fees", 0) for j in first.journal) == pytest.approx(2.8)
    assert len(first.exposure_history[1]["by_underlying"]) == 2
    assert set(first.exposure_history[1]["greeks_by_underlying"]) == {"DEMO", "ALTX"}
    limited = run_backtest(data, example_policy(maximum_portfolio_risk=1100), times, signal)
    assert any(j.get("reason") == "portfolio_risk_or_shared_capital_limit" for j in limited.journal)
    assert len(limited.trades) == 1


def test_no_same_event_fill_missing_next_quote_and_no_theory_fallback(history):
    data, times = history
    order = example_order(data, times[0])
    replay = Replay(data, example_policy())
    replay.step(times[0])
    assert replay.submit(order, times[0])
    assert not replay.lots
    # Remove all post-signal quotes for one leg, retaining model analytics.
    changed = data.model_copy(
        update={
            "events": tuple(
                e
                for e in data.events
                if not (
                    e.kind == "quote"
                    and e.symbol == order.legs[0].symbol
                    and e.event_time > times[0]
                )
            )
        }
    )
    result = run_backtest(
        changed, example_policy(), times, lambda v, lots: [order] if v.as_of == times[0] else []
    )
    assert not result.open_lots
    assert any(j["kind"] == "unfilled_missing_quote" for j in result.journal)
    assert not any(j["kind"] == "package_fill" for j in result.journal)


def test_research_risk_missing_policy_stale_data_and_default_nature(history):
    data, times = history
    with pytest.raises(ValueError, match="defaults to deny"):
        Replay(data, None)
    with pytest.raises(ValueError, match="opt-in"):
        Replay(data, example_policy(allow_synthetic=False))
    replay = Replay(data, example_policy(maximum_loss_per_trade=1))
    replay.step(times[0])
    assert not replay.submit(example_order(data, times[0]), times[0])
    assert replay.journal[-1]["reason"] == "trade_risk_limit"
    with pytest.raises(ValueError, match="strictly advance"):
        replay.step(times[0])
    replay = Replay(data, example_policy())
    replay.step(times[0])
    replay.submit(example_order(data, times[0]), times[0])
    replay.step(times[1])
    with pytest.raises(ValueError, match="missing_stale"):
        replay.step(times[-1] + timedelta(days=1))


def registry_order(data, at, strategy):
    definition = next(d for d in StrategyRegistry.load().definitions if d.strategy_id == strategy)
    info = {i.symbol: i for i in data.instruments}
    front = sorted({i.contract.expiration for i in info.values() if i.contract})[0]
    expiries = sorted({i.contract.expiration for i in info.values() if i.contract})
    custom_strikes = {
        "bull_call_spread": [100, 105],
        "bear_put_spread": [95, 100],
        "bull_put_spread": [95, 100],
        "bear_call_spread": [100, 105],
        "iron_condor": [90, 95, 105, 110],
        "iron_butterfly": [90, 100, 100, 110],
        "long_butterfly": [95, 100, 105],
        "short_butterfly": [95, 100, 105],
        "long_straddle": [100, 100],
        "long_strangle": [95, 105],
        "calendar_spread": [100, 100],
        "diagonal_spread": [100, 105],
        "collar": [0, 95, 105],
    }
    strikes = custom_strikes.get(strategy, [100] * len(definition.legs))
    legs = []
    for n, leg in enumerate(definition.legs):
        if leg.asset_class == "equity":
            symbol = "DEMO"
        else:
            expiry = (
                expiries[-1]
                if leg.expiration_role == "long-dated"
                else expiries[1]
                if leg.expiration_role == "far"
                else front
            )
            symbol = next(
                i.symbol
                for i in info.values()
                if i.contract
                and i.contract.strike == strikes[n]
                and i.contract.right == leg.right
                and i.contract.expiration == expiry
            )
        legs.append(
            ResearchLeg(symbol=symbol, signed_ratio=leg.ratio * (1 if leg.side == "long" else -1))
        )
    return ResearchOrder(
        order_id=strategy,
        strategy_id=strategy,
        legs=tuple(legs),
        packages=1,
        created_at=at,
        maximum_cash_outlay_per_package=15000
        if any(leg_item.asset_class == "equity" for leg_item in definition.legs)
        or strategy == "cash_secured_put"
        else 1000,
        rationale="registry fixture",
    )


@pytest.mark.parametrize(
    "strategy",
    [
        d.strategy_id
        for d in StrategyRegistry.load().definitions
        if d.strategy_id != "delta_hedging"
    ],
)
def test_registry_strategies_replay_eligibility(history, strategy):
    data, times = history
    policy = example_policy(cross_expiry_policy="exercise_cover_at_short_expiry")
    order = registry_order(data, times[0], strategy)
    # Use the actual signed executable cash limit, never turn a credit into a debit estimate.
    view = data.view(times[0])
    info = {i.symbol: i for i in data.instruments}
    debit = sum(
        leg_item.signed_ratio
        * info[leg_item.symbol].multiplier
        * view.latest("quote", leg_item.symbol).values[
            "ask" if leg_item.signed_ratio > 0 else "bid"
        ]
        for leg_item in order.legs
    )
    order = order.model_copy(update={"maximum_cash_outlay_per_package": debit + 10})
    replay = Replay(data, policy)
    replay.step(times[0])
    assert replay.submit(order, times[0]), replay.journal[-1]
    replay.step(times[1])
    assert strategy in replay.lots, replay.journal
    assert replay.lots[strategy].reserve >= 0


def test_expiry_cash_equivalent_and_physical_delivery(history):
    data, times = history
    order = registry_order(data, times[0], "long_call").model_copy(
        update={"maximum_cash_outlay_per_package": 1000}
    )
    inst = next(i for i in data.instruments if i.symbol == order.legs[0].symbol)
    expiry = inst.expires_at
    settle = HistoricalEvent(
        kind="settlement",
        symbol="DEMO",
        event_time=expiry,
        available_at=expiry,
        source="synthetic_fixture",
        nature="synthetic",
        values={"spot": 110},
    )
    quote = HistoricalEvent(
        kind="quote",
        symbol="DEMO",
        event_time=expiry,
        available_at=expiry,
        source="synthetic_fixture",
        nature="synthetic",
        values={"bid": 109.99, "ask": 110.01, "bid_size": 10000, "ask_size": 10000},
    )
    changed = data.model_copy(
        update={"events": (*data.events, settle, quote), "created_at": expiry}
    )
    replay = Replay(changed, example_policy())
    replay.step(times[0])
    replay.submit(order, times[0])
    replay.step(times[1])
    replay.step(expiry)
    assert not replay.lots and len(replay.trades) == 1
    assert replay.cash == pytest.approx(100000 + replay.trades[0].net_pnl)
    physical = Replay(changed, example_policy(settlement="physical"))
    physical.step(times[0])
    physical.submit(order, times[0])
    physical.step(times[1])
    physical.step(expiry)
    assert physical.lots[order.order_id].remaining == (
        ResearchLeg(symbol="DEMO", signed_ratio=100),
    )
    missing = changed.model_copy(
        update={"events": tuple(e for e in changed.events if e.kind != "settlement")}
    )
    failed = Replay(missing, example_policy())
    failed.step(times[0])
    failed.submit(order, times[0])
    failed.step(times[1])
    with pytest.raises(ValueError, match="settlement"):
        failed.step(expiry)


def test_calendar_requires_separate_path_policy_and_no_same_expiry_bound(history):
    data, times = history
    order = registry_order(data, times[0], "calendar_spread")
    replay = Replay(data, example_policy())
    replay.step(times[0])
    assert not replay.submit(order, times[0])
    assert replay.journal[-1]["reason"] == "cross_expiry_risk_policy_missing"


def test_metric_formulas_and_undefined_cases():
    cfg = MetricConfig(
        periods_per_year=252,
        annual_risk_free_rate=0,
        minimum_returns=3,
        minimum_annualization_days=0,
    )
    points = tuple(
        EquityPoint(at=SIM_TIME + timedelta(days=n), equity=v, capital_used=50, gross_exposure=50)
        for n, v in enumerate([100, 110, 99, 108.9])
    )
    trades = (
        TradeOutcome(opened_at=SIM_TIME, closed_at=points[-1].at, net_pnl=10),
        TradeOutcome(opened_at=SIM_TIME, closed_at=points[-1].at, net_pnl=-5),
    )
    report = performance(points, trades, cfg)
    m = report.metrics
    assert m["total_return"] == pytest.approx(0.089)
    assert m["maximum_drawdown"] == pytest.approx(0.1)
    assert m["profit_factor"] == 2 and m["win_rate"] == 0.5 and m["expected_value_per_trade"] == 2.5
    assert m["portfolio_volatility"] == pytest.approx(
        np.std([0.1, -0.1, 0.1], ddof=1) * np.sqrt(252)
    )
    assert m["value_at_risk"] <= m["conditional_value_at_risk"]
    flat = tuple(p.model_copy(update={"equity": 100}) for p in points)
    empty = performance(flat, (), cfg)
    assert empty.metrics["sharpe"] is None and empty.metrics["calmar"] is None
    assert empty.metrics["win_rate"] is None
    assert correlations({"A": (0.1, 0.2, 0.3), "B": (0.2, 0.4, 0.6)})["A"]["B"] == pytest.approx(1)


def test_regime_no_future_input_and_missing_iv(history):
    data, times = history
    result = classify(data.view(times[0]), "DEMO")
    assert result.at == times[0] and "unknown" not in result.labels
    future = HistoricalEvent(
        kind="bar",
        bar_interval_seconds=86400,
        symbol="DEMO",
        event_time=times[-1] + timedelta(days=1),
        available_at=times[-1] + timedelta(days=1),
        source="synthetic_fixture",
        nature="synthetic",
        values={"open": 1000, "high": 1001, "low": 999, "close": 1000, "volume": 100000},
    )
    modified = data.model_copy(
        update={"events": (*data.events, future), "created_at": future.available_at}
    )
    later = classify(modified.view(times[0]), "DEMO")
    assert later.indicators == result.indicators and later.labels == result.labels
    assert classify(data.view(times[0]), "UNKNOWN").labels == ("unknown",)
    assert classify(data.view(times[-1] + timedelta(days=10)), "DEMO").quality == ("stale_history",)
    no_iv = data.model_copy(update={"events": tuple(e for e in data.events if e.kind != "iv")})
    assert "iv_unavailable" in classify(no_iv.view(times[0]), "DEMO").quality


def scoring_config():
    return ScoringConfig(
        version="test-1",
        rules={
            "regime": ScoreRule(weight=1, low=0, high=1, preference="higher"),
            "risk_adjusted_return": ScoreRule(weight=2, low=-1, high=3, preference="higher"),
            "drawdown": ScoreRule(weight=1, low=0, high=0.5, preference="lower"),
        },
        minimum_score=0,
        minimum_historical_trades=3,
        maximum_evidence_age_seconds=86400,
    )


def test_scoring_explained_normalization_missing_and_risk_gate(history):
    cfg = scoring_config()
    score = score_components({"regime": 1, "risk_adjusted_return": 3, "drawdown": 0}, cfg)
    assert (
        score["score"] == 100
        and sum(v["contribution"] for v in score["components"].values()) == 100
    )
    assert score_components({}, cfg)["score"] is None
    data, times = history
    market = synthetic_market()
    intent = example_intent(market)
    evidence = ScoringEvidence(
        available_at=SIM_TIME,
        window_end=SIM_TIME,
        dataset_id="synthetic_past",
        historical_trade_count=10,
        components={"risk_adjusted_return": 1, "drawdown": 0.1},
        historical_summary={"return": 0.05},
        assumptions=("fixture; no profitability evidence",),
    )
    candidate = SelectionCandidate(intent=intent, evidence=evidence)
    account = AccountState(
        account_key="research",
        environment="synthetic_offline",
        observed_at=SIM_TIME,
        equity=100000,
        cash=100000,
        buying_power=100000,
        options_buying_power=100000,
        day_start_equity=100000,
        high_water_equity=100000,
        external_flows_since_day_start=0,
        trading_blocked=False,
        options_trading_level=3,
    )
    portfolio = PortfolioState(
        account_key="research",
        environment="synthetic_offline",
        observed_at=SIM_TIME,
        lots=(),
        pending=(),
        broker_positions=(),
        reconciled=True,
    )
    regime = classify(data.view(SIM_TIME), "DEMO")
    allowed = recommend(
        (candidate,),
        regime,
        account,
        portfolio,
        {"DEMO": market},
        RiskEngine(example_limits()),
        cfg,
        SIM_TIME,
    )
    assert len(allowed["ranked"]) == 1 and not allowed["ranked"][0]["execution_eligible"]
    denied = recommend(
        (candidate,), regime, account, portfolio, {"DEMO": market}, RiskEngine(None), cfg, SIM_TIME
    )
    assert denied["decision"] == "no_trade"
    future = candidate.model_copy(
        update={
            "evidence": evidence.model_copy(
                update={"available_at": SIM_TIME + timedelta(seconds=1)}
            )
        }
    )
    assert (
        recommend(
            (future,),
            regime,
            account,
            portfolio,
            {"DEMO": market},
            RiskEngine(example_limits()),
            cfg,
            SIM_TIME,
        )["decision"]
        == "no_trade"
    )


def test_walk_forward_purges_labels_and_never_fits_test_data():
    samples = tuple(
        LabeledSample(
            at=SIM_TIME + timedelta(days=n),
            label_end=SIM_TIME + timedelta(days=n + 1),
            available_at=SIM_TIME + timedelta(days=n + 1),
            features=(float(n),),
            target=0.01 * n,
        )
        for n in range(50)
    )
    folds = chronological_folds(
        SIM_TIME,
        training=timedelta(days=20),
        validation=timedelta(days=10),
        testing=timedelta(days=10),
        step=timedelta(days=10),
        count=2,
        expanding=True,
        embargo=timedelta(days=1),
        purge=timedelta(days=1),
    )
    fitted = []

    def fit(train, parameters):
        fitted.append(tuple(s.features[0] for s in train))
        return parameters["scale"]

    def evaluate(model, rows):
        return float(np.mean([s.target for s in rows])) * model

    results = walk_forward(samples, folds, {"scale": (1.0, 2.0)}, fit, evaluate)
    assert results[0]["parameters"] == {"scale": 2.0}
    assert max(fitted[0]) < 18 and max(fitted[-1]) < 28
    altered = tuple(
        s.model_copy(update={"target": -999.0}) if s.at >= folds[0].validation_end else s
        for s in samples
    )
    changed = walk_forward(altered, folds[:1], {"scale": (1.0, 2.0)}, fit, evaluate)
    assert changed[0]["parameters"] == results[0]["parameters"]
    assert changed[0]["out_of_sample"]["score"] != results[0]["out_of_sample"]["score"]


@pytest.mark.parametrize("method", ["block_bootstrap_returns", "resample_trade_pnl"])
def test_monte_carlo_seed_reproducibility_tail_order_and_adverse_shocks(method):
    cfg = MonteCarloConfig(
        seed=123,
        simulations=100,
        horizon=20,
        block_size=3,
        starting_capital=100000,
        capital_floor=90000,
        method=method,
    )
    values = (-0.03, 0.02, 0.01, -0.02, 0.04, 0.01)
    first = monte_carlo(values, cfg)
    assert first == monte_carlo(values, cfg)
    assert first != monte_carlo(values, cfg.model_copy(update={"seed": 124}))
    assert list(first["terminal_capital"].values()) == sorted(first["terminal_capital"].values())
    adverse = monte_carlo(values, cfg, adverse_return_shock=-0.2)
    assert adverse["terminal_capital"]["P50"] < first["terminal_capital"]["P50"]
    assert adverse["capital_breach_probability"] >= first["capital_breach_probability"]


def test_persistence_exports_and_no_credentials(history, tmp_path):
    data, times = history
    result = run_backtest(data, example_policy(), times, lambda v, lots: [])
    market = MarketStore(tmp_path / "research.duckdb")
    try:
        store = ResearchStore(market)
        key = store.put(
            "backtest",
            result.model_dump(mode="json"),
            dataset_ids=(data.dataset_id,),
            code_version=data.code_version,
            now=times[-1],
            export_policy="synthetic_fixture",
        )
        assert key == store.put(
            "backtest",
            result.model_dump(mode="json"),
            dataset_ids=(data.dataset_id,),
            code_version=data.code_version,
            now=times[-1],
            export_policy="synthetic_fixture",
        )
        store.export(key, tmp_path / "result.json")
        store.export(key, tmp_path / "result.csv")
        assert store.get(key)["payload"]["run_id"] == result.run_id
        assert (tmp_path / "result.csv").read_text().startswith("report_id,path,value_json")
        with pytest.raises(ValueError, match="Credential"):
            store.put(
                "regime", {"api_key": "fixture"}, dataset_ids=("d",), code_version="v", now=times[0]
            )
        with pytest.raises(ValueError, match="Raw history"):
            store.put("regime", {"events": []}, dataset_ids=("d",), code_version="v", now=times[0])
    finally:
        market.close()


def test_complete_synthetic_demo(tmp_path):
    result = synthetic_demo(tmp_path / "demo")
    assert result["synthetic"] and result["closed_trades"] == 2 and not result["risk_rejections"]


def test_real_lumibot_lifecycle_matches_strict_replay(history, tmp_path):
    data, times = history
    spec = Experiment(policy=example_policy(), timestamps=times, orders=example_orders(data, times))
    expected = evaluate_experiment(data, spec)
    actual = evaluate_experiment(
        data, spec, driver="lumibot", output_directory=tmp_path / "framework"
    )
    assert actual.run_id == expected.run_id
    assert actual.equity == expected.equity and actual.trades == expected.trades


def test_explicit_exercise_and_calendar_cover_are_separate_paths(history):
    data, times = history
    order = registry_order(data, times[0], "calendar_spread")
    event = HistoricalEvent(
        kind="assignment",
        symbol=order.legs[0].symbol,
        event_time=times[2],
        available_at=times[2],
        source="synthetic_fixture",
        nature="synthetic",
        values={"spot": 110, "contracts": 1},
    )
    changed = data.model_copy(update={"events": (*data.events, event)})
    replay = Replay(
        changed,
        example_policy(
            early_assignment="provided_events_only",
            cross_expiry_policy="exercise_cover_at_short_expiry",
        ),
    )
    replay.step(times[0])
    assert replay.submit(order, times[0])
    replay.step(times[1])
    replay.step(times[2])
    assert not replay.lots and len(replay.trades) == 1
    exercises = [j for j in replay.journal if j["kind"] == "expiry_or_cover_exercise"]
    assert len(exercises) == 2 and any(j["mandatory_cover"] for j in exercises)
    assert replay.trades[0].net_pnl == pytest.approx(
        -sum(
            j.get("cash_outlay", 0) + j.get("fees", 0)
            for j in replay.journal
            if j["kind"] == "package_fill"
        )
        - 1.3
    )


def test_dividends_splits_and_adjusted_option_rejection(history):
    data, times = history
    order = ResearchOrder(
        order_id="stock",
        strategy_id="equity",
        packages=10,
        created_at=times[0],
        legs=(ResearchLeg(symbol="ALTX", signed_ratio=1),),
        maximum_cash_outlay_per_package=51,
        rationale="corporate action fixture",
    )
    dividend = HistoricalEvent(
        kind="dividend",
        symbol="ALTX",
        event_time=times[2],
        available_at=times[2],
        source="synthetic_fixture",
        nature="synthetic",
        values={"amount": 1},
    )
    split = HistoricalEvent(
        kind="split",
        symbol="ALTX",
        event_time=times[3],
        available_at=times[3],
        source="synthetic_fixture",
        nature="synthetic",
        values={"ratio": 2},
    )
    adjusted = []
    for event in data.events:
        if event.kind == "quote" and event.symbol == "ALTX" and event.event_time >= times[3]:
            values = dict(event.values)
            values["bid"] /= 2
            values["ask"] /= 2
            event = event.model_copy(update={"values": values})
        adjusted.append(event)
    changed = data.model_copy(update={"events": (*adjusted, dividend, split)})
    replay = Replay(changed, example_policy())
    replay.step(times[0])
    replay.submit(order, times[0])
    replay.step(times[1])
    prior = replay.cash
    replay.step(times[2])
    assert replay.cash == prior + 10
    replay.step(times[3])
    assert replay.lots["stock"].remaining[0].signed_ratio == 2
    assert replay.cash == prior + 10
    split_options = split.model_copy(update={"symbol": "DEMO"})
    changed = data.model_copy(update={"events": (*data.events, split_options)})
    failed = Replay(changed, example_policy())
    failed.step(times[0])
    failed.submit(example_order(data, times[0]), times[0])
    failed.step(times[1])
    with pytest.raises(ValueError, match="adjusted_deliverables"):
        failed.step(times[3])


def test_halt_prevents_new_exposure_and_allows_identified_close(history):
    data, times = history
    replay = Replay(data, example_policy())
    order = example_order(data, times[0])
    replay.step(times[0])
    replay.submit(order, times[0])
    replay.step(times[1])
    replay.halted = True
    close = ResearchOrder(
        order_id="risk-close",
        strategy_id=order.strategy_id,
        legs=order.legs,
        packages=1,
        created_at=times[1],
        action="close",
        target=order.order_id,
        maximum_cash_outlay_per_package=0,
        rationale="identified reduction while halted",
    )
    assert replay.submit(close, times[1])
    replay.step(times[2])
    assert not replay.lots
    another = example_order(data, times[2], identity="blocked")
    assert not replay.submit(another, times[2])


def test_pending_cancel_releases_reservations(history):
    data, times = history
    replay = Replay(data, example_policy())
    replay.step(times[0])
    order = example_order(data, times[0])
    replay.submit(order, times[0])
    assert replay.points[0].capital_used > 0
    replay.cancel(order.order_id, times[0], reason="research operator cancel")
    assert replay.points[0].capital_used == 0 and not replay.pending


def test_missing_dated_liquidity_and_historical_chain_reuse(history):
    data, times = history
    chain = data.view(times[0]).option_chain("DEMO")
    assert chain.observations and chain.underlying_price.price == 100
    assert all(r.volume_date == times[0].date() for r in chain.observations)
    changed = data.model_copy(
        update={
            "events": tuple(
                e.model_copy(update={"open_interest_date": None}) if e.kind == "quote" else e
                for e in data.events
            )
        }
    )
    replay = Replay(changed, example_policy(minimum_open_interest=10))
    replay.step(times[0])
    assert not replay.submit(example_order(changed, times[0]), times[0])
    assert replay.journal[-1]["reason"] == "missing_or_stale_open_interest_date"


def test_local_only_report_and_raw_provider_export_denied(history, tmp_path):
    data, times = history
    result = run_backtest(data, example_policy(), times, lambda view, lots: [])
    market = MarketStore(tmp_path / "denied.duckdb")
    try:
        store = ResearchStore(market)
        key = store.put(
            "backtest",
            result.model_dump(mode="json"),
            dataset_ids=(data.dataset_id,),
            code_version=data.code_version,
            now=times[-1],
        )
        with pytest.raises(ValueError, match="permission"):
            store.export(key, tmp_path / "blocked.json")
        assert not (tmp_path / "blocked.json").exists()
    finally:
        market.close()


def test_short_sample_annualization_and_import_guard(history, monkeypatch):
    data, times = history
    result = run_backtest(data, example_policy(), times, lambda view, lots: [])
    assert result.performance["metrics"]["cagr"] is None
    assert result.performance["metrics"]["sharpe"] is None
    monkeypatch.delenv("LUMIBOT_DISABLE_DOTENV", raising=False)
    with pytest.raises(RuntimeError, match="dotenv"):
        atomic_package_fill((ResearchLeg(symbol="X", signed_ratio=1),), {"X": 1}, 1, 2)


@pytest.mark.parametrize(
    "mode,expected",
    [
        ("bull", "bullish_trend"),
        ("bear", "bearish_trend"),
        ("flat", "sideways"),
        ("low", "low_volatility"),
        ("expand", "volatility_expansion"),
        ("contract", "volatility_contraction"),
        ("stress", "liquidity_stress"),
    ],
)
def test_regime_deterministic_rule_families(history, mode, expected):
    data, times = history
    rng = np.random.default_rng(91)
    returns = rng.normal(0, 0.003, 100)
    if mode == "bull":
        returns = np.full(100, 0.003)
    if mode == "bear":
        returns = np.full(100, -0.003)
    if mode in {"flat", "low"}:
        returns = np.zeros(100)
    if mode == "expand":
        returns[-10:] = np.array([-0.04, 0.04] * 5)
    if mode == "contract":
        returns[-20:-10] = np.array([-0.04, 0.04] * 5)
        returns[-10:] = np.array([-0.001, 0.001] * 5)
    closes = 100 * np.cumprod(1 + returns)
    events = []
    for n, close in enumerate(closes):
        at = times[0] - timedelta(days=100 - n)
        width = close * 0.1 if mode == "stress" and n >= 86 else close * 0.003
        volume = 1000000 if mode == "stress" and n == 99 else 100000
        events.append(
            HistoricalEvent(
                kind="bar",
                bar_interval_seconds=86400,
                symbol="DEMO",
                event_time=at,
                available_at=at,
                source="synthetic_fixture",
                nature="synthetic",
                values={
                    "open": close,
                    "close": close,
                    "high": close + width,
                    "low": close - width,
                    "volume": volume,
                },
            )
        )
    changed = data.model_copy(update={"events": tuple(events)})
    result = classify(changed.view(times[0]), "DEMO")
    assert expected in result.labels, result.indicators
    assert all(0 <= v <= 1 for v in result.strength.values())


def test_term_structure_is_optional_observed_and_timestamped(history):
    data, times = history
    options = sorted(
        (
            i
            for i in data.instruments
            if i.contract and i.contract.right == "call" and i.contract.strike == 100
        ),
        key=lambda i: i.expires_at,
    )
    cfg = RegimeConfig(near_iv_symbol=options[0].symbol, far_iv_symbol=options[1].symbol)
    events = tuple(
        e.model_copy(update={"values": {**e.values, "value": 0.35}})
        if e.kind == "iv" and e.symbol == options[1].symbol
        else e
        for e in data.events
    )
    changed = data.model_copy(update={"events": events})
    result = classify(changed.view(times[0]), "DEMO", cfg)
    assert result.indicators["iv_term_slope"] == pytest.approx(0.10)


def test_future_contract_measurements_cannot_enter_earlier_metadata(history):
    from quant_lab.data.processing.history import HistoricalInstrument

    data, _ = history
    option = next(i for i in data.instruments if i.contract)
    metadata = option.contract.metadata.model_copy(
        update={
            "open_interest": 100,
            "open_interest_date": option.available_at.date() + timedelta(days=1),
        }
    )
    contract = option.contract.model_copy(update={"metadata": metadata})
    with pytest.raises(ValidationError, match="dated contract"):
        HistoricalInstrument.model_validate_json(
            option.model_copy(update={"contract": contract}).model_dump_json()
        )
