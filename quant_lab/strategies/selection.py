"""Explainable deterministic research ranking. Every candidate gets independent risk."""

from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from quant_lab.data.models import Record
from quant_lab.execution.domain import OrderIntent
from quant_lab.models.regime_detection.rules import RegimeResult
from quant_lab.portfolio.management import proposal_greeks
from quant_lab.strategies.payoff import TransactionCosts, analyze_payoff
from quant_lab.strategies.registry import StrategyRegistry
from quant_lab.utils.time import elapsed_seconds, utc_instant

COMPONENTS = frozenset(
    {
        "regime",
        "risk_adjusted_return",
        "drawdown",
        "expected_value",
        "probability_of_profit",
        "liquidity",
        "iv_conditions",
        "risk_reward",
        "portfolio_headroom",
        "capital",
        "dte",
        "transaction_cost",
        "data_quality",
    }
)


class ScoreRule(Record):
    weight: float = Field(gt=0)
    low: float
    high: float
    preference: Literal["higher", "lower"]

    @model_validator(mode="after")
    def bounds(self):
        if self.low >= self.high:
            raise ValueError("Ordered scoring normalization bounds required")
        return self


class ScoringConfig(Record):
    version: str
    rules: dict[str, ScoreRule]
    minimum_score: float = Field(ge=0, le=100)
    minimum_historical_trades: int = Field(ge=1)
    maximum_evidence_age_seconds: float = Field(gt=0)

    @model_validator(mode="after")
    def supported(self):
        if not self.rules or not self.rules.keys() <= COMPONENTS:
            raise ValueError("Explicit supported scoring components required")
        return self


class ScoringEvidence(Record):
    available_at: AwareDatetime
    window_end: AwareDatetime
    dataset_id: str = Field(min_length=1)
    historical_trade_count: int = Field(ge=0)
    components: dict[str, float | None]
    historical_summary: dict[str, float | None]
    probability_method: str | None = None
    assumptions: tuple[str, ...]

    @model_validator(mode="after")
    def coherence(self):
        if (
            utc_instant(self.window_end) > utc_instant(self.available_at)
            or not self.components.keys() <= COMPONENTS
        ):
            raise ValueError("Invalid historical evidence or components")
        p = self.components.get("probability_of_profit")
        if p is not None and (not 0 <= p <= 1 or self.probability_method is None):
            raise ValueError("Estimated probability requires fraction and explicit method")
        return self


def evidence_from_backtest(result, *, available_at, assumptions):
    if utc_instant(result.equity[-1].at) > utc_instant(available_at):
        raise ValueError("Historical performance is not yet available")
    metrics = result.performance["metrics"]
    return ScoringEvidence(
        available_at=available_at,
        window_end=result.equity[-1].at,
        dataset_id=result.dataset_id,
        historical_trade_count=len(result.trades),
        components={
            "risk_adjusted_return": metrics["sharpe"],
            "drawdown": metrics["maximum_drawdown"],
            "expected_value": metrics["expected_value_per_trade"],
            "probability_of_profit": metrics["win_rate"],
        },
        historical_summary=metrics,
        probability_method="historical_closed_trade_win_rate; not forward probability",
        assumptions=tuple(assumptions),
    )


class SelectionCandidate(Record):
    intent: OrderIntent
    evidence: ScoringEvidence


def score_components(components, cfg: ScoringConfig):
    missing = [k for k in cfg.rules if components.get(k) is None]
    if missing:
        return {"score": None, "components": {}, "reasons": ["missing_" + k for k in missing]}
    total_weight = sum(r.weight for r in cfg.rules.values())
    result = {}
    for name, rule in cfg.rules.items():
        raw = components[name]
        scaled = min(1.0, max(0.0, (raw - rule.low) / (rule.high - rule.low)))
        normalized = scaled if rule.preference == "higher" else 1 - scaled
        result[name] = {
            "raw": raw,
            "normalized": normalized * 100,
            "weight": rule.weight,
            "contribution": normalized * 100 * rule.weight / total_weight,
        }
    score = sum(v["contribution"] for v in result.values())
    return {"score": score, "components": result, "reasons": []}


def recommend(
    candidates: tuple[SelectionCandidate, ...],
    regime: RegimeResult,
    account,
    portfolio,
    markets: dict,
    engine,
    cfg: ScoringConfig,
    now,
):
    registry = {d.strategy_id: d for d in StrategyRegistry.load().definitions}
    ranked, rejected = [], []
    for candidate in candidates:
        intent, evidence = candidate.intent, candidate.evidence
        proposal = intent.proposal
        reasons = []
        definition = registry.get(proposal.strategy_id)
        market = markets.get(proposal.underlying)
        if definition is None or market is None:
            reasons.append("unknown_strategy_or_market")
        if (
            utc_instant(regime.at) != utc_instant(now)
            or regime.symbol != proposal.underlying
            or "unknown" in regime.labels
        ):
            reasons.append("unknown_stale_or_wrong_underlying_regime")
        if utc_instant(evidence.available_at) > utc_instant(now) or utc_instant(
            evidence.window_end
        ) > utc_instant(now):
            reasons.append("future_historical_evidence")
        elif elapsed_seconds(now, evidence.available_at) > cfg.maximum_evidence_age_seconds:
            reasons.append("stale_historical_evidence")
        if evidence.historical_trade_count < cfg.minimum_historical_trades:
            reasons.append("insufficient_historical_trades")
        risk = engine.assess(intent, account, portfolio, market, now) if market else None
        if risk is None or not risk.approved:
            reasons.extend(risk.reasons if risk else ("missing_risk_context",))
        components = dict(evidence.components)
        payoff = None
        if risk is not None and risk.approved:
            payoff = analyze_payoff(
                proposal, (), TransactionCosts(per_contract_fee=intent.fee_per_contract)
            )
            quotes = [leg.observation.quote for leg in proposal.legs]
            components["liquidity"] = min(
                min(q.bid_size, q.ask_size) / (leg.ratio * proposal.quantity)
                for leg, q in zip(proposal.legs, quotes, strict=True)
            )
            components["capital"] = risk.reserved_capital / account.equity
            components["portfolio_headroom"] = max(
                0,
                1
                - sum(lot.allocated_capital for lot in risk.projected_portfolio.lots)
                / account.equity,
            )
            components["dte"] = min(
                (leg.observation.contract.expiration - now.date()).days for leg in proposal.legs
            )
            components["transaction_cost"] = (
                sum(leg.ratio for leg in proposal.legs)
                * proposal.quantity
                * intent.fee_per_contract
            )
            components["data_quality"] = (
                0.5 if any("indicative" in q.provenance.nature for q in quotes) else 1
            )
            components["risk_reward"] = (
                payoff.maximum_profit / risk.maximum_loss
                if payoff.maximum_profit is not None and risk.maximum_loss
                else None
            )
            iv_rank = regime.indicators.get("iv_rank")
            components["iv_conditions"] = (
                (
                    iv_rank
                    if definition and definition.volatility_exposure == "short"
                    else 1 - iv_rank
                )
                if iv_rank is not None
                else None
            )
        if definition:
            directional = {
                "bullish_trend": "bullish",
                "bearish_trend": "bearish",
                "sideways": "neutral",
            }
            compatible = any(
                directional.get(label) == definition.directional_bias for label in regime.labels
            )
            vol = (
                definition.volatility_exposure == "long" and "volatility_expansion" in regime.labels
            ) or (
                definition.volatility_exposure == "short"
                and "volatility_contraction" in regime.labels
            )
            components["regime"] = (float(compatible) + float(vol)) / 2
        result = score_components(components, cfg)
        reasons.extend(result["reasons"])
        if result["score"] is not None and result["score"] < cfg.minimum_score:
            reasons.append("score_below_threshold")
        if reasons:
            rejected.append(
                {
                    "intent_id": intent.intent_id,
                    "strategy_id": proposal.strategy_id,
                    "reasons": list(dict.fromkeys(reasons)),
                    "risk": risk.model_dump(mode="json") if risk else None,
                }
            )
            continue
        greek = proposal_greeks(proposal, market, now, max_age=engine.limits.maximum_analytics_age)
        ranked.append(
            {
                "underlying": proposal.underlying,
                "strategy_id": proposal.strategy_id,
                "strategy_name": definition.name,
                "intent_id": intent.intent_id,
                "proposal": proposal.model_dump(mode="json"),
                "entry_conditions": definition.entry_conditions,
                "invalidation_conditions": definition.exit_conditions,
                "estimated_maximum_profit": payoff.maximum_profit,
                "estimated_maximum_loss": risk.maximum_loss,
                "breakevens": payoff.break_even_prices,
                "estimated_greeks": greek.scaled(proposal.quantity).model_dump(mode="json")
                if greek
                else None,
                "capital_required": risk.reserved_capital,
                "historical_performance": evidence.model_dump(mode="json"),
                "strategy_score": result,
                "risk_assessment": risk.model_dump(mode="json"),
                "explanation": "Weighted components; independent risk gate passed",
                "execution_eligible": False,
                "research_only": True,
            }
        )
    ranked.sort(key=lambda c: (-c["strategy_score"]["score"], c["intent_id"]))
    return {
        "decision": "ranked_research_candidates" if ranked else "no_trade",
        "at": now.isoformat(),
        "scoring_version": cfg.version,
        "regime": regime.model_dump(mode="json"),
        "ranked": ranked,
        "rejected": rejected,
        "warning": "Estimated probabilities are uncertain; ranking grants no execution authority",
    }
