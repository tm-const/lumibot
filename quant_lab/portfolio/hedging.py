"""Hedge proposals share the same risk route; no privileged hedge execution path."""

from datetime import datetime
from typing import Literal, Protocol

from pydantic import Field

from quant_lab.data.models import Record
from quant_lab.execution.domain import OrderIntent
from quant_lab.portfolio.management import exposures


def reduction_hedge(lot, market, quantity, limit_price, fee_per_contract, intent_id, now):
    if type(quantity) is not int or not 0 < quantity <= lot.proposal.quantity:
        raise ValueError("Reduction quantity must be within the attributed lot")
    rows = market.rows()
    legs = tuple(
        leg.model_copy(update={"observation": rows[leg.observation.contract.symbol]})
        for leg in lot.proposal.legs
    )
    proposal = lot.proposal.model_copy(
        update={"quantity": quantity, "legs": legs, "observed_at": now}
    )
    return OrderIntent(
        intent_id=intent_id,
        action="close" if quantity == lot.proposal.quantity else "reduce",
        target_lot_id=lot.lot_id,
        proposal=proposal,
        limit_price=limit_price,
        fee_per_contract=fee_per_contract,
        created_at=now,
        strategy_version=lot.strategy_version,
        rationale="Explicit exposure-reduction hedge proposal; same risk checks as any order",
    )


class HedgeScenario(Record):
    spot_fraction_change: float
    volatility_percentage_points: float
    elapsed_days: float = Field(ge=0)
    adverse_execution_cost: float = Field(ge=0)


class HedgeGenerator(Protocol):
    family: Literal["protective_put", "collar", "delta_hedge", "offset", "volatility_adjustment"]

    def propose(self, portfolio, market, as_of: datetime) -> OrderIntent: ...


def analyze_hedge(
    intent, account, portfolio, market, engine, now, scenarios: tuple[HedgeScenario, ...]
):
    decision = engine.assess(intent, account, portfolio, market, now)
    limits = engine.limits
    if limits is None:
        return {
            "risk": decision.model_dump(mode="json"),
            "before": None,
            "after": None,
            "scenarios": [],
        }
    before = exposures(portfolio, market, now, limits.maximum_analytics_age)
    after = (
        exposures(decision.projected_portfolio, market, now, limits.maximum_analytics_age)
        if decision.projected_portfolio
        else None
    )

    def shock(report, scenario):
        if report is None or report.issues:
            return None
        total = 0.0
        for underlying, greek in report.raw_greeks_by_underlying.items():
            point = market.underlying_prices.get(underlying) or (
                market.chain.underlying_price if underlying == market.chain.underlying else None
            )
            if point is None or greek is None:
                return None
            move = point.price * scenario.spot_fraction_change
            total += (
                greek.delta * move
                + 0.5 * greek.gamma * move * move
                + greek.vega * scenario.volatility_percentage_points
                + greek.theta * scenario.elapsed_days
            )
        return total - scenario.adverse_execution_cost

    return {
        "risk": decision.model_dump(mode="json"),
        "before": before.model_dump(mode="json"),
        "after": after.model_dump(mode="json") if after else None,
        "scenarios": [
            {"inputs": s.model_dump(), "before_pnl": shock(before, s), "after_pnl": shock(after, s)}
            for s in scenarios
        ],
        "limitations": [
            "Local delta/gamma/vega/theta approximation; not exact repricing",
            "Protective stock hedges/collars remain interfaces until instrument qualification",
            "Risk approval remains simulation/dry-run only",
        ],
    }
