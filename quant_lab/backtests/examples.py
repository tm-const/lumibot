"""Explicit synthetic fixtures, never historical market observations or efficacy evidence."""

import math
from datetime import timedelta

import pandas_market_calendars as mcal

from quant_lab.backtests.metrics import MetricConfig
from quant_lab.backtests.replay import ReplayPolicy, ResearchLeg, ResearchOrder
from quant_lab.data.processing.history import (
    HistoricalDataset,
    HistoricalEvent,
    HistoricalInstrument,
)
from quant_lab.execution.demo import SIM_TIME, synthetic_market
from quant_lab.models.pricing.european import ModelInputs, price
from quant_lab.risk.market import session


def example_dataset():
    now = SIM_TIME - timedelta(days=3)  # Past NYSE session for framework clock validation.
    market = synthetic_market(now)
    times = tuple(now + timedelta(minutes=i) for i in range(5))
    earliest = now - timedelta(days=150)
    instruments = [
        HistoricalInstrument(
            symbol="DEMO",
            underlying="DEMO",
            asset_class="equity",
            available_at=earliest,
            sector="synthetic_sector_a",
        ),
        HistoricalInstrument(
            symbol="ALTX",
            underlying="ALTX",
            asset_class="equity",
            available_at=earliest,
            sector="synthetic_sector_b",
        ),
    ]
    for row in market.chain.observations:
        for days in (0, 35, 364):
            expiry = row.contract.expiration + timedelta(days=days)
            while session(expiry)[1] is None:
                expiry += timedelta(days=1)
            symbol = (
                f"DEMO{expiry:%y%m%d}{row.contract.right[0].upper()}"
                f"{int(row.contract.strike * 1000):08d}"
            )
            stamp = row.contract.provenance.model_copy(
                update={"event_time": earliest, "received_at": earliest}
            )
            contract = row.contract.model_copy(
                update={
                    "symbol": symbol,
                    "expiration": expiry,
                    "provenance": stamp,
                    "metadata": row.contract.metadata.model_copy(
                        update={"open_interest": None, "open_interest_date": None}
                    ),
                }
            )
            instruments.append(
                HistoricalInstrument(
                    symbol=symbol,
                    asset_class="option",
                    underlying="DEMO",
                    available_at=earliest,
                    sector="synthetic_sector_a",
                    contract=contract,
                    expires_at=session(expiry)[1],
                )
            )
    events = []

    def add(kind, symbol, at, values):
        events.append(
            HistoricalEvent(
                kind=kind,
                symbol=symbol,
                event_time=at,
                available_at=at,
                source="synthetic_fixture",
                nature="synthetic",
                values=values,
                bar_interval_seconds=(60 if at in times else 86400) if kind == "bar" else None,
                volume_date=at.date() if kind == "quote" else None,
                open_interest_date=at.date() if kind == "quote" else None,
            )
        )

    for i in instruments:
        add("membership", i.symbol, earliest, {"listed": 1})
    sessions = mcal.get_calendar("NYSE").schedule(
        start_date=now.date() - timedelta(days=110), end_date=now.date() - timedelta(days=1)
    )
    for n, (_, row) in enumerate(sessions.iterrows()):
        at = row["market_close"].to_pydatetime()
        close = 90 + 0.11 * n + math.sin(n * 0.8)
        add(
            "bar",
            "DEMO",
            at,
            {
                "open": close,
                "high": close + 0.5,
                "low": close - 0.5,
                "close": close,
                "volume": 100000 + n,
            },
        )
        add("iv", "DEMO", at, {"value": 0.25 + 0.01 * math.sin(n / 5)})
        add("rate", "USD", at, {"value": 0.04})
    for n, at in enumerate(times):
        for inst in instruments:
            spot = 100 + n * 0.1 if inst.underlying == "DEMO" else 50 + n * 0.05
            if inst.contract:
                model = price(
                    ModelInputs(
                        spot=spot,
                        strike=inst.contract.strike,
                        right=inst.contract.right,
                        observed_at=at,
                        expires_at=inst.expires_at,
                        volatility=0.25,
                        risk_free_rate=0.04,
                        dividend_yield=0,
                    )
                )
                mid = model.theoretical_value
                analytics = {"value": 0.25, **model.greeks.model_dump()}
                add("iv", inst.symbol, at, analytics)
                half = min(0.03, mid * 0.05)
                bid, ask = max(0.001, mid - half), max(0.002, mid + half)
            else:
                bid, ask = spot - 0.01, spot + 0.01
                add(
                    "bar",
                    inst.symbol,
                    at,
                    {
                        "open": spot,
                        "high": spot + 0.1,
                        "low": spot - 0.1,
                        "close": spot,
                        "volume": 100000,
                    },
                )
            add(
                "quote",
                inst.symbol,
                at,
                {
                    "bid": bid,
                    "ask": ask,
                    "bid_size": 10000,
                    "ask_size": 10000,
                    "volume": 5000,
                    "open_interest": 1000,
                },
            )
    return HistoricalDataset(
        provider="synthetic_fixture",
        license_label="synthetic_research_fixture",
        data_export_policy="synthetic_fixture",
        instruments=tuple(instruments),
        events=tuple(events),
        universe_policy="point_in_time_membership",
        created_at=times[-1],
        code_version="quant-platform-lab-0.5.0",
    ), times


def example_policy(**overrides):
    values = dict(
        starting_capital=100000,
        fee_per_contract=0.65,
        fee_per_share=0.005,
        slippage_per_unit=0.01,
        maximum_quote_age_seconds=120,
        maximum_spread_fraction=1,
        maximum_loss_per_trade=20000,
        maximum_portfolio_risk=50000,
        maximum_positions=5,
        maximum_underlying_fraction=0.5,
        maximum_sector_fraction=0.6,
        maximum_drawdown_fraction=0.2,
        minimum_cash=1000,
        settlement="cash_equivalent_research",
        cross_expiry_policy="deny",
        early_assignment="disabled_explicit_assumption",
        allow_synthetic=True,
        metrics=MetricConfig(periods_per_year=252 * 390, annual_risk_free_rate=0.04),
        seed=42,
    )
    values.update(overrides)
    return ReplayPolicy(**values)


def example_order(dataset, at, *, strategy="bull_call_spread", identity="spread", packages=1):
    symbols = [
        i
        for i in dataset.instruments
        if i.contract
        and i.contract.right == "call"
        and i.contract.expiration.year == 2027
        and i.contract.expiration.month == 1
    ]
    long = next(i for i in symbols if i.contract.strike == 100)
    short = next(i for i in symbols if i.contract.strike == 105)
    return ResearchOrder(
        order_id=identity,
        strategy_id=strategy,
        created_at=at,
        packages=packages,
        legs=(
            ResearchLeg(symbol=long.symbol, signed_ratio=1),
            ResearchLeg(symbol=short.symbol, signed_ratio=-1),
        ),
        maximum_cash_outlay_per_package=230,
        rationale="Synthetic pipeline qualification",
    )


def example_orders(dataset, times):
    opened = example_order(dataset, times[0])
    closing = ResearchOrder(
        order_id="close-spread",
        strategy_id=opened.strategy_id,
        legs=opened.legs,
        packages=1,
        created_at=times[2],
        action="close",
        target=opened.order_id,
        maximum_cash_outlay_per_package=0,
        rationale="Synthetic scheduled exit",
    )
    equity = ResearchOrder(
        order_id="equity",
        strategy_id="equity",
        packages=20,
        created_at=times[0],
        legs=(ResearchLeg(symbol="ALTX", signed_ratio=1),),
        maximum_cash_outlay_per_package=51,
        rationale="Synthetic simultaneous independent asset",
    )
    equity_close = ResearchOrder(
        order_id="close-equity",
        strategy_id="equity",
        legs=equity.legs,
        packages=20,
        created_at=times[2],
        action="close",
        target="equity",
        maximum_cash_outlay_per_package=0,
        rationale="Synthetic scheduled exit",
    )
    return opened, equity, closing, equity_close


def example_validation_requests(result):
    from quant_lab.backtests.cli import RankingRequest, WalkForwardRequest
    from quant_lab.backtests.validation import LabeledSample, MonteCarloConfig, chronological_folds
    from quant_lab.execution.demo import example_intent, example_limits
    from quant_lab.execution.domain import AccountState, PortfolioState
    from quant_lab.models.regime_detection.rules import classify
    from quant_lab.strategies.selection import (
        ScoreRule,
        ScoringConfig,
        SelectionCandidate,
        evidence_from_backtest,
    )

    dataset, _ = example_dataset()
    market = synthetic_market(SIM_TIME)
    evidence = evidence_from_backtest(
        result,
        available_at=SIM_TIME,
        assumptions=("Four-minute synthetic fixture; not strategy profitability evidence",),
    )
    account = AccountState(
        account_key="synthetic_research",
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
        account_key=account.account_key,
        environment="synthetic_offline",
        observed_at=SIM_TIME,
        lots=(),
        pending=(),
        broker_positions=(),
        reconciled=True,
    )
    scoring = ScoringConfig(
        version="synthetic-demo-1",
        rules={
            "regime": ScoreRule(weight=1, low=0, high=1, preference="higher"),
            "drawdown": ScoreRule(weight=1, low=0, high=0.1, preference="lower"),
            "liquidity": ScoreRule(weight=1, low=0, high=100, preference="higher"),
        },
        minimum_score=0,
        minimum_historical_trades=2,
        maximum_evidence_age_seconds=86400,
    )
    rank = RankingRequest(
        candidates=(SelectionCandidate(intent=example_intent(market), evidence=evidence),),
        regime=classify(dataset.view(SIM_TIME), "DEMO"),
        account=account,
        portfolio=portfolio,
        markets={"DEMO": market},
        risk_limits=example_limits(),
        scoring=scoring,
        at=SIM_TIME,
    )
    samples = tuple(
        LabeledSample(
            at=SIM_TIME + timedelta(days=n),
            label_end=SIM_TIME + timedelta(days=n + 1),
            available_at=SIM_TIME + timedelta(days=n + 1),
            features=(float(n),),
            target=0.01 * math.sin(n),
        )
        for n in range(70)
    )
    folds = chronological_folds(
        SIM_TIME,
        training=timedelta(days=20),
        validation=timedelta(days=10),
        testing=timedelta(days=10),
        step=timedelta(days=10),
        count=3,
        expanding=True,
        embargo=timedelta(days=1),
        purge=timedelta(days=1),
    )
    walk = WalkForwardRequest(samples=samples, folds=folds, grid={"threshold": (-0.01, 0.0, 0.01)})
    mc = {
        "observations": [-0.01, 0.02, 0.005, -0.015, 0.01],
        "config": MonteCarloConfig(
            seed=42,
            simulations=100,
            horizon=20,
            block_size=2,
            starting_capital=100000,
            capital_floor=90000,
        ).model_dump(mode="json"),
    }
    return rank, walk, mc
