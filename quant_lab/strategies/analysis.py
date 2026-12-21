"""Serializable proposal analysis, independent of brokers, risk authorization and AI."""

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, Field

from quant_lab.data.models import AssetClass, EquityInstrument, OptionChain, Record, UnderlyingPrice
from quant_lab.models.pricing.european import (
    GreekExposure,
    ModelInputs,
    ModelValue,
    price,
    sum_greeks,
)
from quant_lab.strategies.construction import (
    RULES,
    ConstructionParameters,
    ConstructionResult,
    construct,
)
from quant_lab.strategies.payoff import ZERO_COSTS, PayoffAnalysis, TransactionCosts, analyze_payoff
from quant_lab.strategies.registry import StrategyDefinition
from quant_lab.utils.time import elapsed_seconds, utc_instant


class VolatilityInput(Record):
    value: float = Field(ge=0, le=10)
    observed_at: AwareDatetime
    source: str = Field(min_length=1)


class ModelAssumptions(Record):
    risk_free_rate: float = Field(ge=-1, le=1)
    dividend_yield: float = Field(ge=-1, le=1)
    observed_at: AwareDatetime
    expires_at: AwareDatetime
    volatility_by_symbol: dict[str, VolatilityInput]
    max_input_age_seconds: float = Field(default=120, ge=0)


class StrategyAnalysis(Record):
    strategy_id: str
    definition_version: str
    observed_at: AwareDatetime
    construction: ConstructionResult
    model_assumptions: ModelAssumptions
    underlying_price: UnderlyingPrice | None
    market_data_quality: dict[str, tuple[str, ...]]
    payoff: PayoffAnalysis | None = None
    local_model_values: dict[str, ModelValue] = Field(default_factory=dict)
    local_model_greeks: GreekExposure | None = None
    provider_greeks: dict[str, dict] = Field(default_factory=dict)
    estimated_terminal_risk: float | None = None
    warnings: tuple[str, ...] = ()
    risk_approved: Literal[False] = False
    execution_eligible: Literal[False] = False


def analyze_strategy(
    instrument: EquityInstrument,
    chain: OptionChain,
    definition: StrategyDefinition,
    parameters: ConstructionParameters,
    assumptions: ModelAssumptions,
    as_of: datetime,
    scenario_prices: tuple[float, ...],
    costs: TransactionCosts = ZERO_COSTS,
) -> StrategyAnalysis:
    if (
        instrument.symbol != chain.underlying
        or utc_instant(instrument.provenance.received_at) > utc_instant(as_of)
        or instrument.provenance.asset_class != AssetClass.EQUITY
    ):
        raise ValueError("Underlying identity or availability mismatch")
    if (
        assumptions.expires_at.astimezone(ZoneInfo("America/New_York")).date()
        != parameters.expiration
    ):
        raise ValueError("Model expiry timestamp must match selected contract expiry")
    result = construct(definition.strategy_id, chain, parameters, as_of)
    base = dict(
        strategy_id=definition.strategy_id,
        definition_version=definition.version,
        observed_at=as_of,
        construction=result,
        model_assumptions=assumptions,
        underlying_price=chain.underlying_price,
        market_data_quality={
            "chain": chain.quality.flags,
            **{row.contract.symbol: row.quality.flags for row in chain.observations},
        },
    )
    if result.proposal is None:
        return StrategyAnalysis(**base, warnings=result.diagnostics)
    proposal = result.proposal
    payoff = analyze_payoff(proposal, scenario_prices, costs)
    values, exposures, provider = {}, [], {}
    warnings = list(proposal.warnings)
    spot = chain.underlying_price
    spot_ok = (
        spot is not None
        and spot.provenance.event_time is not None
        and utc_instant(spot.provenance.received_at) <= utc_instant(as_of)
        and 0
        <= elapsed_seconds(as_of, spot.provenance.event_time)
        <= assumptions.max_input_age_seconds
    )
    assumptions_ok = (
        0 <= elapsed_seconds(as_of, assumptions.observed_at) <= assumptions.max_input_age_seconds
    )
    for leg in proposal.legs:
        row = leg.observation
        provider[row.contract.symbol] = {
            "reported_greeks": row.greeks.model_dump() if row.greeks else None,
            "analytics_time": row.analytics_time.isoformat() if row.analytics_time else None,
            "source": row.contract.provenance.source,
            "units": "provider units retained; not mixed with local exposure units",
        }
        vol = assumptions.volatility_by_symbol.get(row.contract.symbol)
        if (
            not spot_ok
            or not assumptions_ok
            or vol is None
            or not 0 <= elapsed_seconds(as_of, vol.observed_at) <= assumptions.max_input_age_seconds
        ):
            warnings.append(f"Unavailable/stale explicit model input: {row.contract.symbol}")
            continue
        value = price(
            ModelInputs(
                spot=spot.price,
                strike=row.contract.strike,
                right=row.contract.right,
                observed_at=as_of,
                expires_at=assumptions.expires_at,
                volatility=vol.value,
                risk_free_rate=assumptions.risk_free_rate,
                dividend_yield=assumptions.dividend_yield,
            )
        )
        values[row.contract.symbol] = value
        if value.greeks is not None:
            exposures.append(
                value.greeks.scaled(
                    leg.direction * leg.ratio * proposal.quantity * row.contract.metadata.multiplier
                )
            )
        warnings.extend(value.warnings)
    combined = sum_greeks(exposures) if len(exposures) == len(proposal.legs) else None
    return StrategyAnalysis(
        **base,
        payoff=payoff,
        local_model_values=values,
        local_model_greeks=combined,
        provider_greeks=provider,
        estimated_terminal_risk=payoff.maximum_loss,
        warnings=tuple(dict.fromkeys(warnings)),
    )


class ImplementationMetadata(Record):
    strategy_id: str
    implementation_version: str = "0.1.0"
    implementation_status: str
    required_data: tuple[str, ...]
    parameter_schema: dict
    construction_rules: tuple[tuple[str, int, int], ...]
    pricing_method: str = "european_bsm; terminal intrinsic payoff"
    validation_requirements: tuple[str, ...] = (
        "Fresh two-sided quotes, quantities, multipliers and strike relations",
        "Current synthetic contract tests; independent risk and broker qualification",
    )
    known_limitations: tuple[str, ...] = (
        "No early exercise, assignment, funding or cross-expiration valuation",
        "No execution or research approval conferred by implementation",
    )
    test_status: str = (
        "Synthetic tests in test_quantitative.py; see validation report for run evidence"
    )
    research_approved: Literal[False] = False
    execution_eligible: Literal[False] = False


def implementation_metadata(definition: StrategyDefinition) -> ImplementationMetadata:
    implemented = definition.strategy_id in RULES
    return ImplementationMetadata(
        strategy_id=definition.strategy_id,
        implementation_status="proposal_prototype" if implemented else "deferred",
        required_data=("Normalized chain", "Explicit model assumptions", "Observed timestamps"),
        parameter_schema=ConstructionParameters.model_json_schema(),
        construction_rules=RULES.get(definition.strategy_id, ()),
    )
