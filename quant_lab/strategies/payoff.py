"""Exact piecewise-linear terminal cash-equivalent payoff for intact same-expiry packages."""

import math

from pydantic import Field

from quant_lab.data.models import Record
from quant_lab.models.pricing.european import intrinsic
from quant_lab.strategies.construction import StrategyProposal


class TransactionCosts(Record):
    per_contract_fee: float = Field(default=0, ge=0)
    per_package_fee: float = Field(default=0, ge=0)
    terminal_fee_per_contract: float = Field(default=0, ge=0)


ZERO_COSTS = TransactionCosts()


class PayoffPoint(Record):
    underlying_price: float
    pnl: float


class PayoffAnalysis(Record):
    status: str
    estimated_entry_debit: float | None = None
    estimated_entry_credit: float | None = None
    estimated_entry_cash_outlay: float | None = None
    quoted_midpoint_value: float | None = None
    actual_fill: None = None
    fees: float | None = None
    maximum_profit: float | None = None
    maximum_loss: float | None = None
    profit_unbounded: bool = False
    loss_unbounded: bool = False
    break_even_prices: tuple[float, ...] = ()
    zero_pnl_intervals: tuple[tuple[float, float | None], ...] = ()
    reward_to_risk: float | None = None
    scenarios: tuple[PayoffPoint, ...] = ()
    warnings: tuple[str, ...] = ()


def analyze_payoff(
    proposal: StrategyProposal,
    prices: tuple[float, ...],
    costs: TransactionCosts = ZERO_COSTS,
) -> PayoffAnalysis:
    if any(not math.isfinite(s) or s < 0 for s in prices):
        raise ValueError("Scenarios require finite nonnegative underlying prices")
    if len({leg.observation.contract.expiration for leg in proposal.legs}) != 1:
        return PayoffAnalysis(
            status="unsupported_cross_expiration",
            warnings=("Cross-expiration payoff is path-dependent",),
        )
    entry = midpoint = 0.0
    count = sum(leg.ratio for leg in proposal.legs) * proposal.quantity
    fees = count * (costs.per_contract_fee + costs.terminal_fee_per_contract)
    fees += costs.per_package_fee * proposal.quantity
    for leg in proposal.legs:
        row = leg.observation
        quote = row.quote
        if quote is None or quote.bid is None or quote.ask is None:
            raise ValueError("Two-sided quotes are required for estimated entry")
        units = leg.ratio * proposal.quantity * row.contract.metadata.multiplier
        entry += leg.direction * units * (quote.ask if leg.direction == 1 else quote.bid)
        midpoint += leg.direction * units * (quote.bid + quote.ask) / 2

    def terminal(s):
        return (
            sum(
                leg.direction
                * leg.ratio
                * proposal.quantity
                * leg.observation.contract.metadata.multiplier
                * intrinsic(s, leg.observation.contract.strike, leg.observation.contract.right)
                for leg in proposal.legs
            )
            - entry
            - fees
        )

    knots = sorted({0.0, *(leg.observation.contract.strike for leg in proposal.legs)})
    values = [terminal(s) for s in knots]
    slope = sum(
        leg.direction * leg.ratio * proposal.quantity * leg.observation.contract.metadata.multiplier
        for leg in proposal.legs
        if leg.observation.contract.right == "call"
    )
    profit_unbounded, loss_unbounded = slope > 1e-10, slope < -1e-10
    maximum_profit = None if profit_unbounded else max(0.0, max(values))
    maximum_loss = None if loss_unbounded else max(0.0, -min(values))
    roots, intervals = set(), []
    for i, (a, b) in enumerate(zip(knots, knots[1:], strict=False)):
        va, vb = values[i], values[i + 1]
        if abs(va) <= 1e-9:
            roots.add(a)
        if abs(vb) <= 1e-9:
            roots.add(b)
        if abs(va) <= 1e-9 and abs(vb) <= 1e-9:
            intervals.append((a, b))
        elif va * vb < 0:
            roots.add(a - va * (b - a) / (vb - va))
    if abs(slope) > 1e-10:
        root = knots[-1] - values[-1] / slope
        if root >= knots[-1]:
            roots.add(root)
    elif abs(values[-1]) <= 1e-9:
        intervals.append((knots[-1], None))
    ratio = (
        maximum_profit / maximum_loss
        if maximum_profit is not None and maximum_loss is not None and maximum_loss > 0
        else None
    )
    return PayoffAnalysis(
        status="same_expiry_terminal_estimate",
        estimated_entry_debit=max(0.0, entry),
        estimated_entry_credit=max(0.0, -entry),
        estimated_entry_cash_outlay=entry + fees,
        quoted_midpoint_value=midpoint,
        fees=fees,
        maximum_profit=maximum_profit,
        maximum_loss=maximum_loss,
        profit_unbounded=profit_unbounded,
        loss_unbounded=loss_unbounded,
        break_even_prices=tuple(sorted(roots)),
        zero_pnl_intervals=tuple(intervals),
        reward_to_risk=ratio,
        scenarios=tuple(PayoffPoint(underlying_price=s, pnl=terminal(s)) for s in prices),
        warnings=(
            "Terminal cash-equivalent estimate; American exercise/assignment, funding, "
            "taxes and interim liquidation costs are excluded",
            "Indicative or synthetic quotes are not executable fills",
        ),
    )
