"""Deterministic snapshot-bound assessments. No broker or agent access."""

from datetime import datetime, timedelta

from quant_lab.execution.domain import (
    AccountState,
    MarketState,
    OrderIntent,
    PortfolioState,
    RiskAssessment,
    RiskLimits,
    canonical,
    client_order_id,
    fingerprint,
)
from quant_lab.portfolio.management import adjusted_lots, exposures, reconcile_positions
from quant_lab.risk.market import validate_order_data
from quant_lab.strategies.payoff import TransactionCosts, analyze_payoff
from quant_lab.utils.time import utc_instant


class RiskEngine:
    def __init__(self, limits: RiskLimits | None):
        self._policy_json = canonical(limits) if limits is not None else None

    @property
    def limits(self):
        return RiskLimits.model_validate_json(self._policy_json) if self._policy_json else None

    def context(self, intent, account, portfolio, market) -> str:
        return fingerprint(
            {
                "intent": canonical(intent),
                "account": canonical(account),
                "portfolio": canonical(portfolio),
                "market": canonical(market),
                "policy": self._policy_json,
            }
        )

    def assess(
        self,
        intent: OrderIntent,
        account: AccountState,
        portfolio: PortfolioState,
        market: MarketState,
        now: datetime,
    ) -> RiskAssessment:
        now = utc_instant(now)
        # Defensively revalidate unchecked model_copy objects and snapshot mutable mappings.
        intent = OrderIntent.model_validate_json(intent.model_dump_json())
        account = AccountState.model_validate_json(account.model_dump_json())
        portfolio = PortfolioState.model_validate_json(portfolio.model_dump_json())
        market = MarketState.model_validate_json(market.model_dump_json())
        limits = self.limits
        reasons, maximum_loss, capital, projected = [], None, None, None
        if now.tzinfo is None:
            raise ValueError("Aware validation time required")
        if limits is None:
            reasons.append("risk_limits_unconfigured")
        else:
            if account.environment not in {"synthetic_offline", "alpaca_paper"}:
                reasons.append("environment_not_supported")
            if (
                account.account_key != portfolio.account_key
                or account.environment != portfolio.environment
            ):
                reasons.append("account_or_environment_mismatch")
            if not portfolio.reconciled or portfolio.reconciliation_issues:
                reasons.append("portfolio_not_reconciled")
            reasons.extend(reconcile_positions(portfolio.lots, portfolio.broker_positions))
            for name, stamp in (
                ("account", account.observed_at),
                ("portfolio", portfolio.observed_at),
                ("intent", intent.created_at),
                ("proposal", intent.proposal.observed_at),
                ("market", market.chain.provenance.received_at),
            ):
                if not 0 <= (now - stamp).total_seconds() <= limits.maximum_snapshot_age:
                    reasons.append("stale_or_future_" + name)
            if account.trading_blocked is not False or account.options_trading_level != 3:
                reasons.append("account_not_permitted")
            if account.day_start_equity is None or account.high_water_equity is None:
                reasons.append("missing_loss_baselines")
            elif account.external_flows_since_day_start is None:
                reasons.append("missing_cashflow_adjustment")
            else:
                if (
                    account.day_start_equity
                    + account.external_flows_since_day_start
                    - account.equity
                    >= limits.maximum_daily_loss
                ):
                    reasons.append("daily_loss_limit")
                if (
                    account.high_water_equity - account.equity
                ) / account.high_water_equity >= limits.maximum_drawdown_fraction:
                    reasons.append("drawdown_limit")
            reasons.extend(validate_order_data(intent, market, limits, now, account.environment))
            if any(p.intent.intent_id == intent.intent_id for p in portfolio.pending):
                reasons.append("duplicate_intent")
            if intent.target_lot_id and any(
                p.intent.target_lot_id == intent.target_lot_id
                or p.client_order_id == intent.target_lot_id
                for p in portfolio.pending
            ):
                reasons.append("lot_has_pending_adjustment")
            closing = intent.action in {"reduce", "close"}
            # Compare exact strike-knot values at the proposed signed net limit, not midpoint.
            proposal_payoff = analyze_payoff(
                intent.proposal,
                tuple(
                    sorted({0.0, *[x.observation.contract.strike for x in intent.proposal.legs]})
                ),
                TransactionCosts(per_contract_fee=intent.fee_per_contract),
            )
            if (
                proposal_payoff.maximum_loss is None
                or proposal_payoff.status != "same_expiry_terminal_estimate"
            ):
                reasons.append("unbounded_or_unsupported_loss")
            else:
                multiplier = intent.proposal.legs[0].observation.contract.metadata.multiplier
                estimated_entry = (
                    proposal_payoff.estimated_entry_debit - proposal_payoff.estimated_entry_credit
                )
                limit_cash = intent.limit_price * multiplier * intent.proposal.quantity
                if (not closing and estimated_entry * intent.limit_price <= 0) or (
                    closing and estimated_entry * intent.limit_price >= 0
                ):
                    reasons.append("limit_debit_credit_direction")
                fees = proposal_payoff.fees
                if not closing:
                    shift = limit_cash - estimated_entry
                    maximum_loss = max(0, proposal_payoff.maximum_loss + shift)
                    # Less credit can increase loss; bounds remain nonnegative.
                    capital = max(maximum_loss, max(0, limit_cash) + fees)
                else:
                    maximum_loss = max(0, limit_cash) + fees
                    capital = maximum_loss
                if maximum_loss > limits.maximum_loss_per_trade:
                    reasons.append("trade_loss_limit")
                available = [account.buying_power, account.options_buying_power]
                if any(value is None for value in available):
                    reasons.append("missing_buying_power")
                else:
                    pending_cash = sum(x.reserved_capital for x in portfolio.pending)
                    if min(available) - pending_cash - capital < limits.minimum_buying_power:
                        reasons.append("buying_power_limit")
                try:
                    lots = adjusted_lots(
                        portfolio,
                        intent,
                        maximum_loss,
                        capital,
                        client_order_id(account, intent),
                        market,
                        now,
                    )
                    projected = portfolio.model_copy(
                        update={"lots": lots, "broker_positions": tuple(), "observed_at": now}
                    )
                    report = exposures(projected, market, now, limits.maximum_analytics_age)
                    reasons.extend(report.issues)
                    if report.total_reserved_risk > limits.maximum_portfolio_risk:
                        reasons.append("portfolio_risk_limit")
                    if (
                        max(report.capital_by_strategy.values(), default=0)
                        > limits.maximum_strategy_allocation
                    ):
                        reasons.append("strategy_allocation_limit")
                    if (
                        max(report.gross_notional_by_underlying.values(), default=0)
                        > limits.maximum_underlying_notional
                    ):
                        reasons.append("underlying_notional_limit")
                    if report.open_position_count > limits.maximum_open_positions:
                        reasons.append("position_count_limit")
                    if report.total_contract_count > limits.maximum_contract_quantity:
                        reasons.append("contract_quantity_limit")
                    if (
                        max(report.risk_by_expiration.values(), default=0) / account.equity
                        > limits.maximum_expiration_risk_fraction
                    ):
                        reasons.append("expiration_concentration_limit")
                    if (
                        sum(
                            abs(x)
                            for x in report.dollar_delta_by_underlying.values()
                            if x is not None
                        )
                        > limits.maximum_abs_dollar_delta
                    ):
                        reasons.append("dollar_delta_limit")
                    if (
                        sum(
                            abs(x)
                            for x in report.gamma_pnl_for_one_percent_move.values()
                            if x is not None
                        )
                        > limits.maximum_abs_dollar_gamma
                    ):
                        reasons.append("dollar_gamma_limit")
                    for name, bound in (
                        ("theta", limits.maximum_abs_theta),
                        ("vega", limits.maximum_abs_vega),
                        ("rho", limits.maximum_abs_rho),
                    ):
                        if (
                            sum(
                                abs(getattr(x, name))
                                for x in report.raw_greeks_by_underlying.values()
                                if x is not None
                            )
                            > bound
                        ):
                            reasons.append(name + "_limit")
                except (ValueError, TypeError):
                    reasons.append("invalid_position_adjustment")
        context = self.context(intent, account, portfolio, market)
        expires = now + timedelta(seconds=limits.approval_ttl_seconds if limits else 1)
        return RiskAssessment(
            approved=not reasons,
            reasons=tuple(dict.fromkeys(reasons)),
            intent_fingerprint=fingerprint(intent),
            context_fingerprint=context,
            binding=fingerprint(
                {
                    "context": context,
                    "assessed_at": now.isoformat(),
                    "expires_at": expires.isoformat(),
                }
            ),
            assessed_at=now,
            expires_at=expires,
            maximum_loss=maximum_loss,
            reserved_capital=capital,
            client_order_id=client_order_id(account, intent),
            projected_portfolio=projected,
        )
