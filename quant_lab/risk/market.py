"""Strict order-data checks, separate from permissive research records."""

import json
import re
from datetime import date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import pandas_market_calendars as mcal

from quant_lab.data.models import AssetClass
from quant_lab.execution.domain import MarketState, OrderIntent, RiskLimits, SessionState
from quant_lab.models.pricing.european import price
from quant_lab.strategies.construction import RULES, _strike_rule

QUALIFIED = frozenset(RULES) - {"long_straddle", "long_strangle"}
NY = ZoneInfo("America/New_York")


@lru_cache(maxsize=256)
def session(day: date):
    schedule = mcal.get_calendar("NYSE").schedule(start_date=day, end_date=day)
    if schedule.empty:
        return None, None
    row = schedule.iloc[0]
    return row["market_open"].to_pydatetime(), row["market_close"].to_pydatetime()


def session_state(
    now: datetime, expirations: tuple[date, ...], *, broker_clock=None
) -> SessionState:
    opens, closes = session(now.astimezone(NY).date())
    cutoffs = {day: session(day)[1] for day in expirations if session(day)[1] is not None}
    return SessionState(
        observed_at=(broker_clock["timestamp"] if broker_clock else now),
        opens_at=opens,
        closes_at=closes,
        expiry_cutoffs=cutoffs,
        broker_is_open=broker_clock.get("is_open") if broker_clock else None,
        source="broker_and_NYSE_calendar" if broker_clock else "NYSE_calendar",
    )


@lru_cache(maxsize=256)
def session_age(observation: date, today: date) -> int:
    if observation > today:
        return -1
    schedule = mcal.get_calendar("NYSE").schedule(start_date=observation, end_date=today)
    return sum(day.date() > observation for day in schedule.index)


def standard_contract(contract) -> bool:
    match = re.fullmatch(r"([A-Z]{1,6})(\d{6})([CP])(\d{8})", contract.symbol)
    if not match:
        return False
    root, expiry, right, strike = match.groups()
    try:
        if (
            root != contract.underlying
            or datetime.strptime(expiry, "%y%m%d").date() != contract.expiration
            or right != contract.right[0].upper()
            or abs(int(strike) / 1000 - contract.strike) > 1e-8
        ):
            return False
        meta = contract.metadata
        deliverables = json.loads(meta.deliverables_json or "null")
        if not isinstance(deliverables, list) or len(deliverables) != 1:
            return False
        item = deliverables[0]
        return (
            meta.multiplier == 100
            and meta.deliverable_size == 100
            and meta.exercise_style == "american"
            and item.get("type") == "equity"
            and item.get("symbol") == contract.underlying
            and float(item.get("amount", -1)) == 100
            and float(item.get("allocation_percentage", -1)) == 100
            and item.get("delayed_settlement") is False
            and item.get("settlement_method") == "BTOB"
            and item.get("settlement_type") == "T+1"
        )
    except (ValueError, TypeError, KeyError, AttributeError):
        return False


def validate_order_data(
    intent: OrderIntent, market: MarketState, limits: RiskLimits, now: datetime, environment: str
) -> tuple[str, ...]:
    proposal = intent.proposal
    reasons = []
    if proposal.strategy_id not in QUALIFIED:
        return ("unqualified_strategy",)
    rule = RULES[proposal.strategy_id]
    if tuple(
        (x.observation.contract.right, x.direction, x.ratio) for x in proposal.legs
    ) != rule or not _strike_rule(
        proposal.strategy_id, tuple(x.observation.contract.strike for x in proposal.legs)
    ):
        reasons.append("invalid_structure_or_ratios")
    if len({x.observation.contract.expiration for x in proposal.legs}) != 1:
        reasons.append("cross_expiration_unsupported")
    if proposal.underlying != market.chain.underlying:
        reasons.append("market_underlying_mismatch")
    session_info = market.session
    expected_open, expected_close = session(now.astimezone(NY).date())
    if (
        session_info.opens_at != expected_open
        or session_info.closes_at != expected_close
        or expected_open is None
        or not expected_open <= now < expected_close
    ):
        reasons.append("market_closed_or_session_mismatch")
    if not 0 <= (now - session_info.observed_at).total_seconds() <= limits.maximum_snapshot_age:
        reasons.append("stale_session_clock")
    if environment == "alpaca_paper" and session_info.broker_is_open is not True:
        reasons.append("broker_session_not_open")
    rows = {r.contract.symbol: r for r in market.chain.observations}
    for leg in proposal.legs:
        row = rows.get(leg.observation.contract.symbol)
        if row is None or row != leg.observation:
            reasons.append("proposal_market_snapshot_mismatch")
            continue
        contract, quote = row.contract, row.quote
        if contract.metadata.status != "active" or contract.metadata.tradable is not True:
            reasons.append("inactive_or_non_tradable_contract")
        if contract.provenance.asset_class != AssetClass.OPTION or not standard_contract(contract):
            reasons.append("unsupported_or_unverified_deliverables")
        cutoff = session(contract.expiration)[1]
        if (
            cutoff is None
            or session_info.expiry_cutoffs.get(contract.expiration) != cutoff
            or now >= cutoff - timedelta(seconds=limits.cutoff_buffer_seconds)
        ):
            reasons.append("expired_or_within_expiry_cutoff")
        if (
            not 0
            <= (now - contract.provenance.received_at).total_seconds()
            <= limits.maximum_snapshot_age
        ):
            reasons.append("stale_contract_metadata")
        if quote is None:
            reasons.append("missing_quote")
        else:
            reasons.extend(quote.quality(now, limits.maximum_quote_age).flags)
            if quote.provenance.received_at > now:
                reasons.append("future_quote_availability")
            if (
                quote.bid is not None
                and quote.ask is not None
                and quote.ask - quote.bid > limits.maximum_spread
            ):
                reasons.append("spread_limit")
            if min(quote.bid_size or 0, quote.ask_size or 0) < proposal.quantity * leg.ratio:
                reasons.append("insufficient_displayed_size")
            if environment == "alpaca_paper":
                if quote.provenance.source != "alpaca" or "synthetic" in quote.provenance.nature:
                    reasons.append("wrong_environment_market_data")
                if (
                    "indicative" in quote.provenance.nature
                    and not limits.allow_indicative_paper_plumbing
                ):
                    reasons.append("indicative_not_opted_in")
            elif environment == "synthetic_offline" and "synthetic" not in quote.provenance.nature:
                reasons.append("offline_requires_synthetic_data")
        if row.greeks is not None or row.implied_volatility is not None:
            if (
                row.analytics_time is None
                or not 0
                <= (now - row.analytics_time).total_seconds()
                <= limits.maximum_analytics_age
            ):
                reasons.append("missing_or_stale_analytics_timestamp")
        for value, day, minimum, name in (
            (
                contract.metadata.open_interest,
                contract.metadata.open_interest_date,
                limits.minimum_open_interest,
                "open_interest",
            ),
            (row.volume, row.volume_date, limits.minimum_volume, "volume"),
        ):
            if minimum is not None and (value is None or day is None or value < minimum):
                reasons.append("missing_or_insufficient_" + name)
            if value is not None:
                age = session_age(day, now.astimezone(NY).date()) if day else -1
                if age < 0 or age > limits.maximum_liquidity_age_sessions:
                    reasons.append("missing_or_stale_" + name + "_date")
        greek = market.greeks_by_symbol.get(contract.symbol)
        if (
            greek is None
            or not 0 <= (now - greek.observed_at).total_seconds() <= limits.maximum_analytics_age
        ):
            reasons.append("missing_or_stale_risk_greeks")
        elif greek.source == "local_model":
            inputs = greek.model_inputs
            spot = market.chain.underlying_price
            if (
                inputs is None
                or spot is None
                or inputs.observed_at != greek.observed_at
                or inputs.strike != contract.strike
                or inputs.right != contract.right
                or inputs.spot != spot.price
                or inputs.expires_at != cutoff
                or row.implied_volatility is None
                or inputs.volatility != row.implied_volatility
            ):
                reasons.append("missing_or_inconsistent_model_provenance")
            else:
                calculated = price(inputs).greeks
                if calculated is None or any(
                    abs(getattr(calculated, key) - getattr(greek.greeks, key)) > 1e-8
                    for key in type(calculated).model_fields
                ):
                    reasons.append("risk_greeks_recalculation_mismatch")
    return tuple(dict.fromkeys(reasons))
