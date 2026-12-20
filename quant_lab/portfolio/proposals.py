"""Simulated quantity changes and exposure projections, never risk approvals."""

from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, Field, StrictInt

from quant_lab.data.models import Record
from quant_lab.models.pricing.european import GreekExposure, sum_greeks
from quant_lab.strategies.construction import StrategyProposal
from quant_lab.strategies.payoff import ZERO_COSTS, TransactionCosts, analyze_payoff


class PositionLot(Record):
    lot_id: str = Field(min_length=1)
    proposal: StrategyProposal
    greeks_per_package: GreekExposure | None = None
    greeks_observed_at: AwareDatetime | None = None

    @classmethod
    def from_analysis(cls, lot_id: str, analysis):
        if analysis.construction.proposal is None:
            raise ValueError("A constructed proposal is required")
        proposal = analysis.construction.proposal
        per_package = (
            analysis.local_model_greeks.scaled(1 / proposal.quantity)
            if analysis.local_model_greeks is not None
            else None
        )
        return cls(
            lot_id=lot_id,
            proposal=proposal,
            greeks_per_package=per_package,
            greeks_observed_at=analysis.observed_at if per_package else None,
        )


class PositionChange(Record):
    lot_id: str
    before_quantity: int
    after_quantity: int
    delta_packages: int
    position_intent: Literal["increase_open", "reduce_close"]
    remaining_lot: PositionLot | None
    risk_approved: Literal[False] = False
    execution_eligible: Literal[False] = False


def propose_change(lot: PositionLot, delta_packages: int) -> PositionChange:
    if (
        isinstance(delta_packages, bool)
        or not isinstance(delta_packages, int)
        or delta_packages == 0
    ):
        raise ValueError("Nonzero integer package change required")
    before = lot.proposal.quantity
    after = before + delta_packages
    if after < 0:
        raise ValueError("Reduction exceeds existing quantity")
    remaining = (
        None
        if after == 0
        else PositionLot(
            lot_id=lot.lot_id,
            proposal=StrategyProposal.model_validate(
                {**lot.proposal.model_dump(), "quantity": after}
            ),
            greeks_per_package=lot.greeks_per_package,
            greeks_observed_at=lot.greeks_observed_at,
        )
    )
    return PositionChange(
        lot_id=lot.lot_id,
        before_quantity=before,
        after_quantity=after,
        delta_packages=delta_packages,
        position_intent="increase_open" if delta_packages > 0 else "reduce_close",
        remaining_lot=remaining,
    )


class PortfolioProjection(Record):
    lots: tuple[PositionLot, ...]
    package_count: StrictInt
    option_contract_count: StrictInt
    greeks_by_underlying: dict[str, GreekExposure | None]
    aggregate_greeks: GreekExposure | None
    sum_standalone_terminal_losses: float | None
    risk_approved: Literal[False] = False
    warnings: tuple[str, ...]


def project_portfolio(
    lots: tuple[PositionLot, ...],
    as_of: datetime,
    costs: TransactionCosts = ZERO_COSTS,
    max_greek_age: float = 120,
) -> PortfolioProjection:
    if as_of.tzinfo is None or max_greek_age < 0 or len({lot.lot_id for lot in lots}) != len(lots):
        raise ValueError("Require unique lots, aware time and nonnegative age")
    grouped, losses = {}, []
    missing = set()
    for lot in lots:
        if lot.proposal.observed_at > as_of:
            raise ValueError("Future position proposal")
        underlying = lot.proposal.underlying
        grouped.setdefault(underlying, [])
        if (
            lot.greeks_per_package is None
            or lot.greeks_observed_at is None
            or not 0 <= (as_of - lot.greeks_observed_at).total_seconds() <= max_greek_age
        ):
            missing.add(underlying)
        else:
            grouped[underlying].append(lot.greeks_per_package.scaled(lot.proposal.quantity))
        losses.append(analyze_payoff(lot.proposal, (), costs).maximum_loss)
    totals = {key: None if key in missing else sum_greeks(value) for key, value in grouped.items()}
    aggregate = None if missing or len(totals) > 1 else sum_greeks(totals.values())
    return PortfolioProjection(
        lots=lots,
        package_count=sum(lot.proposal.quantity for lot in lots),
        option_contract_count=sum(
            lot.proposal.quantity * sum(leg.ratio for leg in lot.proposal.legs) for lot in lots
        ),
        greeks_by_underlying=totals,
        aggregate_greeks=aggregate,
        sum_standalone_terminal_losses=(
            None if any(loss is None for loss in losses) else sum(losses)
        ),
        warnings=(
            "Projection only; no independent risk approval",
            "Standalone terminal loss sum ignores portfolio offsets, funding and assignment",
            "Cross-underlying raw Greeks are not summed; use management dollar exposures",
            "Absent/stale Greeks propagate as unknown, never zero",
            "Simulated changes reuse original estimated costs; refresh analysis before risk review",
        ),
    )
