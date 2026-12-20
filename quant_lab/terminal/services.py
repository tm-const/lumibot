"""Thin display adapters over existing research services, with explicit provenance."""

from datetime import UTC, timedelta

import numpy as np
import pandas as pd

from quant_lab.backtests.cli import Experiment, evaluate_experiment
from quant_lab.backtests.examples import example_dataset, example_orders, example_policy
from quant_lab.backtests.metrics import MetricConfig
from quant_lab.backtests.replay import BacktestResult, ResearchLeg, ResearchOrder
from quant_lab.data.models import AssetClass, EquityInstrument
from quant_lab.data.processing.history import HistoricalDataset, HistoricalEvent
from quant_lab.models.pricing.european import ModelInputs, price, sum_greeks
from quant_lab.models.regime_detection.rules import RegimeConfig, classify
from quant_lab.strategies.analysis import ModelAssumptions, VolatilityInput, analyze_strategy
from quant_lab.strategies.construction import RULES, ConstructionParameters, LegTarget
from quant_lab.strategies.payoff import TransactionCosts, analyze_payoff
from quant_lab.strategies.registry import StrategyRegistry
from quant_lab.terminal.schemas import BuildRequest, ScenarioRequest


def demo_bundle():
    """Explicit synthetic generation only; never substitute this for provider gaps."""
    dataset, times = example_dataset()
    spec = Experiment(
        policy=example_policy(), timestamps=times, orders=example_orders(dataset, times)
    )
    return dataset, spec, evaluate_experiment(dataset, spec)


def daily_demo_bundle():
    """A separate daily synthetic equity replay exercises actual report integration."""
    base, _ = example_dataset()
    bars = sorted(
        (
            e
            for e in base.events
            if e.kind == "bar" and e.symbol == "DEMO" and e.bar_interval_seconds == 86400
        ),
        key=lambda e: e.event_time,
    )
    inst = next(i for i in base.instruments if i.symbol == "DEMO")
    events = [e for e in base.events if e.kind == "membership" and e.symbol == "DEMO"]
    times = []
    for n, bar in enumerate(bars):
        # Independent deterministic fixture quotes, not inferred executable market quotes.
        at = bar.event_time - timedelta(hours=6)
        spot = 100 + 0.15 * n + 1.5 * np.sin(n * 0.65)
        times.append(at)
        events.append(
            HistoricalEvent(
                kind="quote",
                symbol="DEMO",
                event_time=at,
                available_at=at,
                source="synthetic_daily_quote_fixture",
                nature="synthetic",
                values={
                    "bid": spot - 0.01,
                    "ask": spot + 0.01,
                    "bid_size": 10000,
                    "ask_size": 10000,
                },
            )
        )
        events.append(bar)
    policy = example_policy(metrics=MetricConfig(periods_per_year=252, annual_risk_free_rate=0.04))
    order = ResearchOrder(
        order_id="daily-equity",
        strategy_id="equity",
        created_at=times[0],
        packages=40,
        legs=(ResearchLeg(symbol="DEMO", signed_ratio=1),),
        maximum_cash_outlay_per_package=103,
        rationale="Separate synthetic daily replay for reporting qualification",
    )
    closing = ResearchOrder(
        order_id="daily-close",
        strategy_id="equity",
        created_at=times[-2],
        packages=40,
        legs=order.legs,
        action="close",
        target=order.order_id,
        maximum_cash_outlay_per_package=0,
        rationale="Synthetic scheduled reporting-window exit",
    )
    data = HistoricalDataset(
        provider="synthetic_daily_fixture",
        license_label="synthetic_fixture",
        data_export_policy="synthetic_fixture",
        instruments=(inst,),
        events=tuple(events),
        universe_policy="point_in_time_membership",
        created_at=max(e.available_at for e in events),
        code_version="quant-platform-lab-0.6.0",
    )
    spec = Experiment(policy=policy, timestamps=tuple(times), orders=(order, closing))
    return data, spec, evaluate_experiment(data, spec)


def seed_demo(store):
    admin = {"user_id": "admin", "role": "admin"}
    if store.datasets(admin):
        return
    for title, bundle in (
        ("Options laboratory", demo_bundle),
        ("Daily portfolio research", daily_demo_bundle),
    ):
        data, spec, result = bundle()
        key = store.add_dataset(
            data, owner="admin", shared=True, environment="demo", retention_hours=168, title=title
        )
        store.save_item(
            admin,
            "experiment",
            title + " — configuration",
            ("synthetic", "starter"),
            {"dataset_id": key, "experiment": spec.model_dump(mode="json")},
        )
        store.save_item(
            admin,
            "research",
            title + " — results",
            ("synthetic", "starter"),
            result.model_dump(mode="json"),
        )


def serialize_time(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def dataset_summary(data):
    return {
        "dataset_id": data.dataset_id,
        "provider": data.provider,
        "environment": "synthetic_demo"
        if all(e.nature == "synthetic" for e in data.events)
        else "historical_research",
        "created_at": serialize_time(data.created_at),
        "coverage_start": serialize_time(min(e.event_time for e in data.events)),
        "coverage_end": serialize_time(max(e.event_time for e in data.events)),
        "as_of": serialize_time(data.created_at),
        "universe_policy": data.universe_policy,
        "data_export_policy": data.data_export_policy,
        "event_count": len(data.events),
        "supported_asset_classes": sorted({i.asset_class for i in data.instruments}),
        "symbol_count": len(data.instruments),
        "license_label": data.license_label,
    }


def market_view(data, symbol, as_of, *, interval=86400, maximum_points=600):
    view = data.view(as_of)
    rows = view.series("bar", symbol, bar_interval_seconds=interval)
    # OHLCV aggregation preserves first open, extrema, final close, total volume.
    # Indicators are computed before display aggregation; no future bar enters inputs.
    frame = pd.DataFrame(
        [
            {
                "at": e.event_time,
                "open": e.values["open"],
                "high": e.values["high"],
                "low": e.values["low"],
                "close": e.values["close"],
                "volume": e.values["volume"],
            }
            for e in rows
        ]
    )
    candles = []
    indicators = []
    if len(frame):
        stride = max(1, int(np.ceil(len(frame) / maximum_points)))
        for start in range(0, len(frame), stride):
            block = frame.iloc[start : start + stride]
            at = block.iloc[-1]["at"]
            # Reconstruct knowledge at the indicator timestamp. A correction received
            # later may change today's candles but must not rewrite an earlier signal.
            point_view = data.view(at)
            known = point_view.series("bar", symbol, bar_interval_seconds=interval)
            closes = pd.Series([e.values["close"] for e in known], dtype=float)
            sma = closes.rolling(20, min_periods=20).mean()
            std = closes.rolling(20, min_periods=20).std(ddof=0)
            macd = (
                closes.ewm(span=12, adjust=False, min_periods=26).mean()
                - closes.ewm(span=26, adjust=False, min_periods=26).mean()
            )
            signal = macd.ewm(span=9, adjust=False, min_periods=9).mean()
            regime = classify(point_view, symbol, RegimeConfig(bar_interval_seconds=interval))

            def finite(x):
                return float(x) if pd.notna(x) and np.isfinite(x) else None

            indicators.append(
                {
                    "at": serialize_time(at),
                    "sma_20": finite(sma.iloc[-1]) if len(sma) else None,
                    "bollinger_upper": finite(sma.iloc[-1] + 2 * std.iloc[-1])
                    if len(sma)
                    else None,
                    "bollinger_lower": finite(sma.iloc[-1] - 2 * std.iloc[-1])
                    if len(sma)
                    else None,
                    "macd": finite(macd.iloc[-1]) if len(macd) else None,
                    "macd_signal": finite(signal.iloc[-1]) if len(signal) else None,
                    **regime.indicators,
                }
            )
            candles.append(
                {
                    "at": serialize_time(block.iloc[-1]["at"]),
                    "open": float(block.iloc[0]["open"]),
                    "high": float(block["high"].max()),
                    "low": float(block["low"].min()),
                    "close": float(block.iloc[-1]["close"]),
                    "volume": float(block["volume"].sum()),
                }
            )
    return {
        "symbol": symbol,
        "candles": candles,
        "indicators": indicators,
        "source": data.provider,
        "as_of": serialize_time(as_of),
        "dataset_id": data.dataset_id,
        "raw_bar_count": len(rows),
        "display_aggregation": "OHLCV bucket aggregation; no padding",
        "regime": classify(view, symbol, RegimeConfig(bar_interval_seconds=interval)).model_dump(
            mode="json"
        ),
        "methodology": "Regime RSI/ATR/SMA/RV; EMA12-26/9 MACD; Bollinger20 ±2σ",
        "last_quote": view.latest("quote", symbol).model_dump(mode="json")
        if view.latest("quote", symbol)
        else None,
    }


def option_rows(data, root, as_of):
    chain = data.view(as_of).option_chain(root)
    instruments = {i.symbol: i for i in data.instruments}
    spot = chain.underlying_price.price if chain.underlying_price else None
    result = []
    for observation in chain.observations:
        contract, quote = observation.contract, observation.quote
        mid = (
            (quote.bid + quote.ask) / 2
            if quote and quote.bid is not None and quote.ask is not None
            else None
        )
        iv = observation.implied_volatility
        model = None
        # Model estimates require explicit inputs in pricing/build requests, never a
        # hidden rate/yield.
        intrinsic = (
            (
                max(0, spot - contract.strike)
                if contract.right == "call"
                else max(0, contract.strike - spot)
            )
            if spot
            else None
        )
        result.append(
            {
                "symbol": contract.symbol,
                "underlying": root,
                "expiration": str(contract.expiration),
                "expires_at": serialize_time(instruments[contract.symbol].expires_at),
                "strike": contract.strike,
                "right": contract.right,
                "bid": quote.bid if quote else None,
                "ask": quote.ask if quote else None,
                "midpoint": mid,
                "last_trade": None,
                "volume": observation.volume,
                "volume_date": str(observation.volume_date) if observation.volume_date else None,
                "open_interest": contract.metadata.open_interest,
                "open_interest_date": str(contract.metadata.open_interest_date)
                if contract.metadata.open_interest_date
                else None,
                "iv": iv,
                "greeks": observation.greeks.model_dump(mode="json")
                if observation.greeks
                else None,
                "analytics_time": serialize_time(observation.analytics_time)
                if observation.analytics_time
                else None,
                "intrinsic": intrinsic,
                "midpoint_extrinsic": mid - intrinsic
                if mid is not None and intrinsic is not None
                else None,
                "model_price": model,
                "moneyness": "ATM"
                if spot and abs(contract.strike / spot - 1) <= 0.01
                else "ITM"
                if spot and ((spot > contract.strike) == (contract.right == "call"))
                else "OTM"
                if spot
                else None,
                "dte": (contract.expiration - as_of.date()).days,
                "multiplier": contract.metadata.multiplier,
                "quality": list(quote.quality(as_of, 120).flags) if quote else ["missing_quote"],
                "event_time": serialize_time(quote.provenance.event_time)
                if quote and quote.provenance.event_time
                else None,
                "available_at": serialize_time(quote.provenance.received_at) if quote else None,
                "source": quote.provenance.source if quote else contract.provenance.source,
                "nature": list(quote.provenance.nature)
                if quote
                else list(contract.provenance.nature),
                "adjustment_status": "standard unadjusted only",
                "exercise_style": contract.metadata.exercise_style,
                "spread": quote.ask - quote.bid if quote and mid is not None else None,
                "quote": quote.model_dump(mode="json") if quote else None,
            }
        )
    return chain, result


def compare_contracts(data, request):
    chain, rows = option_rows(data, request.underlying, request.as_of)
    by_symbol = {r["symbol"]: r for r in rows}
    if len(set(request.symbols)) != len(request.symbols) or set(request.symbols) - by_symbol.keys():
        raise ValueError("Select distinct contracts from the retained as-of chain")
    contracts = {i.symbol: i for i in data.instruments if i.contract}
    observations = {o.contract.symbol: o for o in chain.observations}
    output = []
    for symbol in request.symbols:
        row, observation = by_symbol[symbol], observations[symbol]
        value, inputs = None, None
        warnings = list(row["quality"])
        iv = (
            request.volatility if request.volatility is not None else observation.implied_volatility
        )
        iv_time = request.as_of if request.volatility is not None else observation.analytics_time
        spot = chain.underlying_price
        if (
            spot is None
            or spot.provenance.event_time is None
            or (request.as_of - spot.provenance.event_time).total_seconds() > 120
        ):
            warnings.append("missing_or_stale_underlying")
        elif iv is None or iv_time is None or (request.as_of - iv_time).total_seconds() > 120:
            warnings.append("missing_or_stale_volatility; supply an explicit research assumption")
        else:
            inputs = ModelInputs(
                spot=spot.price,
                strike=row["strike"],
                right=row["right"],
                observed_at=request.as_of,
                expires_at=contracts[symbol].expires_at,
                volatility=iv,
                risk_free_rate=request.risk_free_rate,
                dividend_yield=request.dividend_yield,
            )
            model = price(inputs)
            value = model.theoretical_value
            warnings.extend(model.warnings)
        output.append(
            {
                "symbol": symbol,
                "observed_midpoint": row["midpoint"],
                "theoretical_price": value,
                "midpoint_minus_model": row["midpoint"] - value
                if row["midpoint"] is not None and value is not None
                else None,
                "inputs": inputs.model_dump(mode="json") if inputs else None,
                "volatility_source": "explicit_research_assumption"
                if request.volatility is not None
                else "dated_chain_analytics",
                "volatility_at": serialize_time(iv_time) if iv_time else None,
                "quote_at": row["event_time"],
                "source": row["source"],
                "multiplier": row["multiplier"],
                "warnings": warnings,
            }
        )
    return {
        "items": output,
        "as_of": serialize_time(request.as_of),
        "dataset_id": data.dataset_id,
        "units": "per share",
        "interpretation": "European BSM residual; no arbitrage or executable-price claim",
    }


def build_strategy(data, request: BuildRequest):
    from quant_lab.data.scanner import ScanFilters

    view = data.view(request.as_of)
    if request.strategy_id not in RULES:
        raise ValueError("This registry strategy has no qualified proposal builder")
    roots = {i.underlying for i in view.instruments if i.contract}
    if len(roots) != 1:
        raise ValueError("Select a dataset with one options underlying")
    root = next(iter(roots))
    chain = view.option_chain(root)
    targets = tuple(
        LegTarget(
            filters=ScanFilters(underlying=root, min_strike=k, max_strike=k, max_quote_age=120),
            target_strike=k,
        )
        for k in request.strikes
    )
    params = ConstructionParameters(
        expiration=request.expiration, targets=targets, quantity=request.quantity
    )
    expires = next(
        (
            i.expires_at
            for i in view.instruments
            if i.contract and i.contract.expiration == request.expiration
        ),
        None,
    )
    if expires is None:
        raise ValueError("Expiration unavailable in this historical view")
    definition = next(
        d for d in StrategyRegistry.load().definitions if d.strategy_id == request.strategy_id
    )
    assumptions = ModelAssumptions(
        risk_free_rate=request.risk_free_rate,
        dividend_yield=request.dividend_yield,
        observed_at=request.as_of,
        expires_at=expires,
        volatility_by_symbol={
            row.contract.symbol: VolatilityInput(
                value=request.volatility,
                observed_at=request.as_of,
                source="explicit_user_assumption",
            )
            for row in chain.observations
        }
        if request.volatility is not None
        else {},
    )
    instrument = EquityInstrument(
        symbol=root,
        provenance=chain.provenance.model_copy(update={"asset_class": AssetClass.EQUITY}),
    )
    result = analyze_strategy(
        instrument,
        chain,
        definition,
        params,
        assumptions,
        request.as_of,
        request.scenario_prices,
        TransactionCosts(per_contract_fee=request.fee_per_contract),
    )
    return result.model_dump(mode="json")


def scenario(request: ScenarioRequest):
    proposal = request.proposal
    if len({leg.observation.contract.expiration for leg in proposal.legs}) != 1:
        raise ValueError("Cross-expiry scenarios require an explicit qualified path model")
    if request.expires_at.date() != proposal.legs[0].observation.contract.expiration:
        raise ValueError("Scenario expiry must match proposal contracts")
    if len(request.spots) * len(request.volatilities) * len(request.elapsed_days) > 1500:
        raise ValueError("Scenario grid exceeds the local resource limit")
    payoff = analyze_payoff(
        proposal, request.spots, TransactionCosts(per_contract_fee=request.fee_per_contract)
    )
    entry = payoff.estimated_entry_cash_outlay
    rows = []
    for days in request.elapsed_days:
        at = request.as_of + timedelta(days=days)
        if days < 0 or at > request.expires_at:
            raise ValueError("Scenario time lies outside the explicit model window")
        for volatility in request.volatilities:
            for spot in request.spots:
                values = []
                greeks = []
                total = 0.0
                for leg in proposal.legs:
                    c = leg.observation.contract
                    value = price(
                        ModelInputs(
                            spot=spot,
                            strike=c.strike,
                            right=c.right,
                            observed_at=at,
                            expires_at=request.expires_at,
                            volatility=volatility,
                            risk_free_rate=request.risk_free_rate,
                            dividend_yield=request.dividend_yield,
                        )
                    )
                    units = leg.direction * leg.ratio * proposal.quantity * c.metadata.multiplier
                    total += value.theoretical_value * units
                    if value.greeks:
                        greeks.append(value.greeks.scaled(units))
                    values.append(value.model_dump(mode="json"))
                rows.append(
                    {
                        "spot": spot,
                        "volatility": volatility,
                        "elapsed_days": days,
                        "theoretical_value": total,
                        "estimated_pnl": total - entry,
                        "greeks": sum_greeks(greeks).model_dump(mode="json") if greeks else None,
                    }
                )
    return {
        "grid": rows,
        "payoff": payoff.model_dump(mode="json"),
        "assumptions": request.model_dump(mode="json"),
        "model": "European BSM research; entry uses ask/bid and explicit fees",
        "execution_eligible": False,
    }


def overview(result: BacktestResult):
    latest = result.exposure_history[-1]
    return {
        "environment": "historical_backtest",
        "synthetic": result.data_export_policy == "synthetic_fixture",
        "as_of": serialize_time(result.equity[-1].at),
        "nav": result.equity[-1].equity,
        "cash": latest["cash"],
        "available_capital": latest["buying_power"],
        "realized_pnl": sum(t.net_pnl for t in result.trades),
        "unrealized_pnl": result.equity[-1].equity
        - result.config.starting_capital
        - sum(t.net_pnl for t in result.trades),
        "metrics": result.performance,
        "greeks_by_underlying": latest["greeks_by_underlying"],
        "exposures": latest,
        "equity": [p.model_dump(mode="json") for p in result.equity],
        "drawdown": [{"at": e["at"], "drawdown": e["drawdown"]} for e in result.exposure_history],
        "positions": [p.model_dump(mode="json") for p in result.open_lots],
        "trades": [t.model_dump(mode="json") for t in result.trades],
        "risk_rejections": [j for j in result.journal if j["kind"] == "risk_rejection"],
        "correlations": result.correlation_by_underlying,
        "warnings": result.warnings,
        "run_id": result.run_id,
        "implementation": result.implementation,
    }
