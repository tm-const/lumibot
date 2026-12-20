"""Attributed positions, pending reservations and unit-aware exposure projections."""

from collections import defaultdict
from datetime import datetime

from quant_lab.data.models import Record
from quant_lab.execution.domain import (
    BrokerPosition,
    ManagedLot,
    MarketState,
    OrderIntent,
    PortfolioState,
)
from quant_lab.models.pricing.european import GreekExposure, price, sum_greeks


def reconcile_positions(
    lots: tuple[ManagedLot, ...], broker: tuple[BrokerPosition, ...]
) -> tuple[str, ...]:
    expected, reported = defaultdict(float), defaultdict(float)
    for lot in lots:
        if not lot.originating_order_ids:
            return ("unattributed_local_lot",)
        for leg in lot.proposal.legs:
            expected[leg.observation.contract.symbol] += (
                leg.direction * leg.ratio * lot.proposal.quantity
            )
    for item in broker:
        reported[item.symbol] += item.signed_quantity
    return tuple(
        "position_mismatch:" + symbol
        for symbol in sorted(expected.keys() | reported.keys())
        if abs(expected[symbol] - reported[symbol]) > 1e-8
    )


def broker_positions(lots) -> tuple[BrokerPosition, ...]:
    """Local simulator position view only; never a substitute for broker reads."""
    result = defaultdict(float)
    for lot in lots:
        for leg in lot.proposal.legs:
            result[leg.observation.contract.symbol] += (
                leg.direction * leg.ratio * lot.proposal.quantity
            )
    return tuple(
        BrokerPosition(symbol=symbol, signed_quantity=quantity)
        for symbol, quantity in sorted(result.items())
        if quantity
    )


def proposal_greeks(
    proposal, market: MarketState, now: datetime, max_age: float = 120
) -> GreekExposure | None:
    values = []
    for leg in proposal.legs:
        point = market.greeks_by_symbol.get(leg.observation.contract.symbol)
        if point is None or not 0 <= (now - point.observed_at).total_seconds() <= max_age:
            return None
        if point.source == "local_model":
            inputs = point.model_inputs
            contract = leg.observation.contract
            spot = market.price_for(proposal.underlying)
            if (
                inputs is None
                or spot is None
                or inputs.observed_at != point.observed_at
                or inputs.spot != spot.price
                or inputs.strike != contract.strike
                or inputs.right != contract.right
            ):
                return None
            calculated = price(inputs).greeks
            if calculated is None or any(
                abs(getattr(calculated, key) - getattr(point.greeks, key)) > 1e-8
                for key in type(calculated).model_fields
            ):
                return None
        values.append(
            point.greeks.scaled(
                leg.direction * leg.ratio * leg.observation.contract.metadata.multiplier
            )
        )
    return sum_greeks(values)


def adjusted_lots(
    portfolio: PortfolioState,
    intent: OrderIntent,
    risk: float,
    capital: float,
    order_id: str,
    market: MarketState,
    now: datetime,
) -> tuple[ManagedLot, ...]:
    lots = list(portfolio.lots)
    target = next((lot for lot in lots if lot.lot_id == intent.target_lot_id), None)
    if intent.action != "open" and target is None:
        raise ValueError("Adjustment requires an attributed existing lot")
    if target:

        def signature(proposal):
            return tuple(
                (x.observation.contract.symbol, x.direction, x.ratio) for x in proposal.legs
            )

        if target.proposal.strategy_id != intent.proposal.strategy_id or signature(
            target.proposal
        ) != signature(intent.proposal):
            raise ValueError("Adjustment legs differ from the identified strategy lot")
        if intent.action == "add":
            quantity = target.proposal.quantity + intent.proposal.quantity
            changed = target.model_copy(
                update={
                    "proposal": target.proposal.model_copy(update={"quantity": quantity}),
                    "reserved_risk": target.reserved_risk + risk,
                    "allocated_capital": target.allocated_capital + capital,
                    "greeks_per_package": proposal_greeks(intent.proposal, market, now),
                    "greeks_observed_at": now,
                    "originating_order_ids": tuple(
                        dict.fromkeys((*target.originating_order_ids, order_id))
                    ),
                }
            )
        else:
            quantity = target.proposal.quantity - intent.proposal.quantity
            if quantity < 0 or (intent.action == "close" and quantity != 0):
                raise ValueError("Invalid reduction or full-close quantity")
            changed = (
                None
                if quantity == 0
                else target.model_copy(
                    update={
                        "proposal": target.proposal.model_copy(update={"quantity": quantity}),
                        "reserved_risk": target.reserved_risk * quantity / target.proposal.quantity,
                        "allocated_capital": target.allocated_capital
                        * quantity
                        / target.proposal.quantity,
                        "signed_cost_basis": target.signed_cost_basis
                        * quantity
                        / target.proposal.quantity,
                    }
                )
            )
        return tuple(
            changed if lot.lot_id == target.lot_id else lot
            for lot in lots
            if lot.lot_id != target.lot_id or changed is not None
        )
    lots.append(
        ManagedLot(
            lot_id=order_id,
            proposal=intent.proposal,
            strategy_version=intent.strategy_version,
            originating_order_ids=(order_id,),
            reserved_risk=risk,
            allocated_capital=capital,
            signed_cost_basis=0,
            realized_pnl=0,
            unrealized_pnl=None,
            greeks_per_package=proposal_greeks(intent.proposal, market, now),
            greeks_observed_at=now,
        )
    )
    return tuple(lots)


class ExposureReport(Record):
    raw_greeks_by_underlying: dict[str, GreekExposure | None]
    dollar_delta_by_underlying: dict[str, float | None]
    gamma_pnl_for_one_percent_move: dict[str, float | None]
    gross_notional_by_underlying: dict[str, float]
    risk_by_expiration: dict[str, float]
    capital_by_strategy: dict[str, float]
    total_reserved_risk: float
    total_reserved_capital: float
    open_position_count: int
    total_contract_count: int
    issues: tuple[str, ...]


def exposures(
    portfolio: PortfolioState, market: MarketState, now: datetime, max_age: float
) -> ExposureReport:
    grouped, notional, expiry, capital = (
        {},
        defaultdict(float),
        defaultdict(float),
        defaultdict(float),
    )
    issues, count = [], 0
    for lot in portfolio.lots:
        symbol = lot.proposal.underlying
        grouped.setdefault(symbol, [])
        current_greeks = proposal_greeks(lot.proposal, market, now, max_age)
        if current_greeks is None:
            issues.append("missing_or_stale_position_greeks:" + lot.lot_id)
            grouped[symbol].append(None)
        else:
            grouped[symbol].append(current_greeks.scaled(lot.proposal.quantity))
        price = market.price_for(symbol)
        if (
            price is None
            or price.provenance.event_time is None
            or price.provenance.received_at > now
            or not 0 <= (now - price.provenance.event_time).total_seconds() <= max_age
        ):
            issues.append("missing_or_stale_underlying_price:" + symbol)
        else:
            notional[symbol] += sum(
                leg.ratio
                * lot.proposal.quantity
                * leg.observation.contract.metadata.multiplier
                * price.price
                for leg in lot.proposal.legs
            )
        count += sum(leg.ratio * lot.proposal.quantity for leg in lot.proposal.legs)
        expiry[lot.proposal.legs[0].observation.contract.expiration.isoformat()] += (
            lot.reserved_risk
        )
        capital[lot.proposal.strategy_id] += lot.allocated_capital
    raw = {
        symbol: None if any(x is None for x in values) else sum_greeks(values)
        for symbol, values in grouped.items()
    }
    dollar_delta, gamma_pnl = {}, {}
    for symbol, value in raw.items():
        point = market.price_for(symbol)
        dollar_delta[symbol] = value.delta * point.price if value and point else None
        gamma_pnl[symbol] = (
            0.5 * value.gamma * (point.price * 0.01) ** 2 if value and point else None
        )
    for pending in portfolio.pending:
        expiry[pending.intent.proposal.legs[0].observation.contract.expiration.isoformat()] += (
            pending.reserved_risk
        )
        capital[pending.intent.proposal.strategy_id] += pending.reserved_capital
        count += sum(
            x.ratio * pending.intent.proposal.quantity for x in pending.intent.proposal.legs
        )
        # Pending openings can fill before the next snapshot; include their full exposure.
        if pending.intent.action in {"open", "add"}:
            symbol = pending.intent.proposal.underlying
            grouped.setdefault(symbol, [])
            greek = proposal_greeks(pending.intent.proposal, market, now, max_age)
            if greek is None or any(
                not 0 <= (now - point.observed_at).total_seconds() <= max_age
                for name, point in market.greeks_by_symbol.items()
                if name in {x.observation.contract.symbol for x in pending.intent.proposal.legs}
            ):
                issues.append("missing_or_stale_pending_greeks")
                grouped[symbol].append(None)
            else:
                grouped[symbol].append(greek.scaled(pending.intent.proposal.quantity))
            point = market.price_for(symbol)
            if (
                point is None
                or point.provenance.event_time is None
                or not 0 <= (now - point.provenance.event_time).total_seconds() <= max_age
            ):
                issues.append("missing_or_stale_pending_underlying")
            else:
                notional[symbol] += sum(
                    x.ratio
                    * pending.intent.proposal.quantity
                    * x.observation.contract.metadata.multiplier
                    * point.price
                    for x in pending.intent.proposal.legs
                )
    # Recompute after including pending openings, without summing raw deltas across symbols.
    raw = {
        symbol: None if any(x is None for x in values) else sum_greeks(values)
        for symbol, values in grouped.items()
    }
    for symbol, value in raw.items():
        point = market.price_for(symbol)
        dollar_delta[symbol] = value.delta * point.price if value and point else None
        gamma_pnl[symbol] = (
            0.5 * value.gamma * (point.price * 0.01) ** 2 if value and point else None
        )
    return ExposureReport(
        raw_greeks_by_underlying=raw,
        dollar_delta_by_underlying=dollar_delta,
        gamma_pnl_for_one_percent_move=gamma_pnl,
        gross_notional_by_underlying=dict(notional),
        risk_by_expiration=dict(expiry),
        capital_by_strategy=dict(capital),
        total_reserved_risk=sum(x.reserved_risk for x in portfolio.lots)
        + sum(x.reserved_risk for x in portfolio.pending),
        total_reserved_capital=sum(x.allocated_capital for x in portfolio.lots)
        + sum(x.reserved_capital for x in portfolio.pending),
        open_position_count=len(portfolio.lots) + len(portfolio.pending),
        total_contract_count=count,
        issues=tuple(dict.fromkeys(issues)),
    )
