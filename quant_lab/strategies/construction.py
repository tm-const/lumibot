"""Deterministic same-expiration proposals. No broker or execution imports."""

from datetime import date, datetime
from itertools import product
from typing import Annotated, Literal, Protocol
from zoneinfo import ZoneInfo

from pydantic import Field, StrictInt, model_validator

from quant_lab.data.models import AssetClass, OptionChain, OptionObservation, Record
from quant_lab.data.scanner import ScanFilters, scan
from quant_lab.utils.time import elapsed_seconds

PositiveInt = Annotated[StrictInt, Field(gt=0)]

# Legs are sorted by the role order below, never by caller-provided buy/sell intent.
RULES = {
    "bull_call_spread": (("call", 1, 1), ("call", -1, 1)),
    "bear_put_spread": (("put", -1, 1), ("put", 1, 1)),
    "bull_put_spread": (("put", 1, 1), ("put", -1, 1)),
    "bear_call_spread": (("call", -1, 1), ("call", 1, 1)),
    "long_straddle": (("call", 1, 1), ("put", 1, 1)),
    "long_strangle": (("put", 1, 1), ("call", 1, 1)),
    "long_butterfly": (("call", 1, 1), ("call", -1, 2), ("call", 1, 1)),
    "short_butterfly": (("call", -1, 1), ("call", 1, 2), ("call", -1, 1)),
    "iron_condor": (("put", 1, 1), ("put", -1, 1), ("call", -1, 1), ("call", 1, 1)),
    "iron_butterfly": (("put", 1, 1), ("put", -1, 1), ("call", -1, 1), ("call", 1, 1)),
}


class LegTarget(Record):
    filters: ScanFilters
    target_delta: float | None = Field(default=None, ge=-1, le=1)
    target_strike: float | None = Field(default=None, gt=0)


class ConstructionParameters(Record):
    expiration: date
    targets: tuple[LegTarget, ...]
    quantity: PositiveInt = 1
    max_candidates_per_leg: int = Field(default=8, ge=1, le=12)
    max_analytics_age: float = Field(default=120, ge=0)


class ProposalLeg(Record):
    observation: OptionObservation
    direction: Literal[-1, 1]
    ratio: PositiveInt
    position_intent: Literal["buy_to_open", "sell_to_open"]

    @model_validator(mode="after")
    def intent(self):
        if (self.direction == 1) != (self.position_intent == "buy_to_open"):
            raise ValueError("Direction and position intent conflict")
        if self.observation.contract.metadata.multiplier is None:
            raise ValueError("Explicit contract multiplier is required")
        return self


class StrategyProposal(Record):
    strategy_id: str
    implementation_version: str = "0.1.0"
    underlying: str
    legs: tuple[ProposalLeg, ...] = Field(min_length=1)
    quantity: PositiveInt
    observed_at: datetime
    required_broker_capabilities: tuple[str, ...] = ("native_option_mleg",)
    execution_eligible: Literal[False] = False
    warnings: tuple[str, ...] = (
        "Proposal only; independent risk approval and broker qualification are absent",
        "Payoff assumes standard unadjusted deliverables and intact option packages",
    )

    @model_validator(mode="after")
    def consistency(self):
        if self.observed_at.tzinfo is None:
            raise ValueError("Aware observation time required")
        contracts = [leg.observation.contract for leg in self.legs]
        if (
            any(c.underlying != self.underlying for c in contracts)
            or len({c.symbol for c in contracts}) != len(contracts)
            or len({c.metadata.multiplier for c in contracts}) != 1
        ):
            raise ValueError("Proposal has mismatched underlying, duplicate legs or multipliers")
        return self


class ConstructionResult(Record):
    status: Literal["constructed", "no_candidate", "unsupported"]
    proposal: StrategyProposal | None = None
    rejected: dict[str, tuple[str, ...]] = Field(default_factory=dict)
    diagnostics: tuple[str, ...] = ()


def _strike_rule(strategy_id: str, strikes: tuple[float, ...]) -> bool:
    if strategy_id == "long_straddle":
        return strikes[0] == strikes[1]
    if strategy_id == "iron_butterfly":
        return strikes[0] < strikes[1] == strikes[2] < strikes[3]
    if not all(a < b for a, b in zip(strikes, strikes[1:], strict=False)):
        return False
    if "butterfly" in strategy_id:
        return abs((strikes[1] - strikes[0]) - (strikes[2] - strikes[1])) <= 1e-8
    return True


def select_candidates(
    chain: OptionChain,
    target: LegTarget,
    right: str,
    expiration: date,
    as_of: datetime,
    max_analytics_age: float,
):
    if target.filters.right not in {None, right} or target.filters.expiration not in {
        None,
        expiration,
    }:
        raise ValueError("Target filters conflict with construction rules")
    filters = target.filters.model_copy(update={"right": right, "expiration": expiration})
    scanned = scan(chain, filters, as_of)
    candidates, rejected = [], dict(scanned.rejected)
    needs_analytics = (
        target.target_delta is not None
        or filters.min_delta is not None
        or filters.max_delta is not None
        or filters.min_iv is not None
        or filters.max_iv is not None
    )
    for row in scanned.chain.observations:
        reasons = []
        if row.contract.provenance.asset_class != AssetClass.OPTION:
            reasons.append("unsupported_asset_class")
        if row.contract.expiration <= as_of.astimezone(ZoneInfo("America/New_York")).date():
            reasons.append("expiry_today_or_past_requires_intraday_expiry_model")
        if row.contract.metadata.multiplier is None:
            reasons.append("missing_multiplier")
        if row.contract.metadata.exercise_style not in {"american", "european"}:
            reasons.append("unknown_exercise_style")
        if row.contract.metadata.tradable is False:
            reasons.append("contract_not_tradable")
        if needs_analytics:
            if (
                row.analytics_time is None
                or not 0 <= elapsed_seconds(as_of, row.analytics_time) <= max_analytics_age
            ):
                reasons.append("missing_or_stale_analytics_timestamp")
            if target.target_delta is not None and (row.greeks is None or row.greeks.delta is None):
                reasons.append("missing_delta")
        if reasons:
            rejected[row.contract.symbol] = tuple(reasons)
        else:
            candidates.append(row)

    def key(row):
        delta_distance = (
            abs(row.greeks.delta - target.target_delta) if target.target_delta is not None else 0
        )
        strike_distance = (
            abs(row.contract.strike - target.target_strike)
            if target.target_strike is not None
            else 0
        )
        return delta_distance, strike_distance, row.contract.strike, row.contract.symbol

    return tuple(sorted(candidates, key=key)), rejected


def construct(
    strategy_id: str, chain: OptionChain, parameters: ConstructionParameters, as_of: datetime
) -> ConstructionResult:
    if strategy_id not in RULES:
        return ConstructionResult(status="unsupported", diagnostics=("No same-expiry builder",))
    rules = RULES[strategy_id]
    if len(parameters.targets) != len(rules):
        raise ValueError("One validated selection target is required for each strategy leg")
    candidates, rejected = [], {}
    for index, (target, (right, _, _)) in enumerate(zip(parameters.targets, rules, strict=True)):
        rows, reasons = select_candidates(
            chain, target, right, parameters.expiration, as_of, parameters.max_analytics_age
        )
        for symbol, flags in reasons.items():
            rejected[f"leg_{index + 1}:{symbol}"] = flags
        candidates.append(rows[: parameters.max_candidates_per_leg])
    for rows in product(*candidates):
        if not _strike_rule(strategy_id, tuple(row.contract.strike for row in rows)):
            continue
        multipliers = {row.contract.metadata.multiplier for row in rows}
        styles = {row.contract.metadata.exercise_style for row in rows}
        if len(multipliers) != 1 or len(styles) != 1:
            continue
        if any(
            min(row.quote.bid_size, row.quote.ask_size) < parameters.quantity * ratio
            for row, (_, _, ratio) in zip(rows, rules, strict=True)
        ):
            continue
        legs = tuple(
            ProposalLeg(
                observation=row,
                direction=direction,
                ratio=ratio,
                position_intent="buy_to_open" if direction == 1 else "sell_to_open",
            )
            for row, (_, direction, ratio) in zip(rows, rules, strict=True)
        )
        proposal = StrategyProposal(
            strategy_id=strategy_id,
            underlying=chain.underlying,
            legs=legs,
            quantity=parameters.quantity,
            observed_at=as_of,
        )
        return ConstructionResult(
            status="constructed",
            proposal=proposal,
            rejected=rejected,
            diagnostics=("Deterministic bounded candidate search; no approval",),
        )
    return ConstructionResult(
        status="no_candidate",
        rejected=rejected,
        diagnostics=(
            "No eligible package within configured candidate limit; "
            "check liquidity, strike relationships and metadata",
        ),
    )


class ExtendedStrategyBuilder(Protocol):
    """Future calendar/diagonal/collar/LEAPS boundary; cross-expiry payoff is not implemented."""

    def construct(
        self, chain: OptionChain, parameters: Record, as_of: datetime
    ) -> ConstructionResult: ...
