"""Persistent synthetic local simulation. No network clients or broker fill claims."""

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from pydantic import Field

from quant_lab.data.models import Record
from quant_lab.execution.domain import AccountState, OrderIntent, RiskAssessment, canonical
from quant_lab.execution.ledger import Ledger, LedgerConflict
from quant_lab.portfolio.management import adjusted_lots


class FillPolicy(Record):
    slippage_per_leg: float = Field(ge=0)
    fee_per_contract: float = Field(ge=0)


class Simulator:
    def __init__(self, ledger: Ledger, policy: FillPolicy, engine):
        if ledger.environment != "synthetic_offline":
            raise LedgerConflict(
                "Synthetic balances/fills cannot be mixed with broker or backtest state"
            )
        self.ledger, self.policy, self.engine = ledger, policy, engine

    def initialize(self, capital: float, now: datetime):
        if capital <= 0:
            raise ValueError("Positive simulated starting capital required")
        with self.ledger.transaction():
            if self.ledger.db.execute("SELECT count(*) FROM equity_history").fetchone()[0]:
                raise LedgerConflict("Simulation already initialized; cannot reset balances")
            self.ledger.save_account(
                AccountState(
                    account_key=self.ledger.account_key,
                    environment="synthetic_offline",
                    observed_at=now,
                    equity=capital,
                    cash=capital,
                    buying_power=capital,
                    options_buying_power=capital,
                    day_start_equity=capital,
                    high_water_equity=capital,
                    realized_pnl=0,
                    unrealized_pnl=0,
                    margin_used=0,
                    external_flows_since_day_start=0,
                    trading_blocked=False,
                    options_trading_level=3,
                )
            )
            self.ledger.event("synthetic_starting_capital", {"capital": capital}, now)

    def mark(self, market, now: datetime):
        with self.ledger.transaction():
            return self._mark(market, now)

    def roll_day(self, now: datetime):
        from quant_lab.risk.market import session

        with self.ledger.transaction():
            account = self.ledger.account()
            today = now.astimezone(ZoneInfo("America/New_York")).date()
            previous = today - timedelta(days=1)
            while session(previous)[1] is None:
                previous -= timedelta(days=1)
            close = session(previous)[1]
            if (
                session(today)[0] is None
                or now <= account.observed_at
                or abs((account.observed_at - close).total_seconds()) > 120
            ):
                raise LedgerConflict("Day roll requires a verified prior-session closing mark")
            if self.ledger.pending() or any(
                session(leg.observation.contract.expiration)[1] <= now
                for lot in self.ledger.lots()
                for leg in lot.proposal.legs
            ):
                raise LedgerConflict("Resolve pending orders and expiry settlement before day roll")
            updated = account.model_copy(
                update={
                    "day_start_equity": account.equity,
                    "external_flows_since_day_start": 0,
                    "observed_at": now,
                }
            )
            self.ledger.save_account(updated)
            self.ledger.event(
                "synthetic_day_baseline_roll",
                {"baseline_equity": account.equity, "source": "verified_previous_session_mark"},
                now,
            )
            return updated

    def _mark(
        self, market, now: datetime, *, realized_increment: float = 0, cash_increment: float = 0
    ):
        account = self.ledger.account()
        if (
            now.astimezone(ZoneInfo("America/New_York")).date()
            != account.observed_at.astimezone(ZoneInfo("America/New_York")).date()
        ):
            raise LedgerConflict("New simulation day requires an explicit day-baseline roll")
        rows = market.rows()
        lots, market_value, unrealized = [], 0.0, 0.0
        for lot in self.ledger.lots():
            value = 0.0
            for leg in lot.proposal.legs:
                row = rows.get(leg.observation.contract.symbol)
                if row is None or row.quote is None or row.quote.quality(now, 120).flags:
                    raise LedgerConflict("Fresh marks for every open leg are required")
                quote = row.quote
                liquidation_price = (
                    quote.bid - self.policy.slippage_per_leg
                    if leg.direction == 1
                    else quote.ask + self.policy.slippage_per_leg
                )
                value += (
                    leg.direction
                    * leg.ratio
                    * lot.proposal.quantity
                    * row.contract.metadata.multiplier
                    * liquidation_price
                )
            pnl = value - lot.signed_cost_basis
            lots.append(lot.model_copy(update={"unrealized_pnl": pnl}))
            market_value += value
            unrealized += pnl
        self.ledger.save_lots(tuple(lots))
        cash = account.cash + cash_increment
        equity = cash + market_value
        if equity <= 0:
            raise LedgerConflict("Simulation equity exhausted")
        reserved = sum(x.reserved_risk for x in lots) + sum(
            x.reserved_capital for x in self.ledger.pending()
        )
        updated = account.model_copy(
            update={
                "cash": cash,
                "equity": equity,
                "observed_at": now,
                "buying_power": max(0, equity - reserved),
                "options_buying_power": max(0, equity - reserved),
                "high_water_equity": max(account.high_water_equity, equity),
                "realized_pnl": account.realized_pnl + realized_increment,
                "unrealized_pnl": unrealized,
                "margin_used": reserved,
            }
        )
        self.ledger.save_account(updated)
        return updated

    def fill(self, client_id: str, market, now: datetime, *, packages: int | None = None):
        with self.ledger.transaction():
            row = self.ledger.order(client_id)
            if row is None or row["status"] not in {"ready", "working", "partially_filled"}:
                raise LedgerConflict("Order is not available for synthetic filling")
            intent = OrderIntent.model_validate_json(row["intent"])
            decision = RiskAssessment.model_validate_json(row["risk"])
            if self.ledger.killed or now > decision.expires_at:
                raise LedgerConflict("Kill switch or expired assessment blocks local fill")
            remaining = intent.proposal.quantity - row["filled_packages"]
            quantity = remaining if packages is None else packages
            if type(quantity) is not int or not 0 < quantity <= remaining:
                raise ValueError("Partial fills must contain whole ratio-balanced packages")
            quotes = market.rows()
            closing = intent.action in {"reduce", "close"}
            per_package, leg_prices = 0.0, {}
            for leg in intent.proposal.legs:
                current = quotes.get(leg.observation.contract.symbol)
                if (
                    current is None
                    or current.quote is None
                    or current.quote.quality(now, 120).flags
                ):
                    raise LedgerConflict("Missing/stale synthetic fill quote")
                if "synthetic" not in current.quote.provenance.nature:
                    raise LedgerConflict("Synthetic fill requires explicitly synthetic quotes")
                direction = -leg.direction if closing else leg.direction
                quote = current.quote
                fill_price = (
                    quote.ask + self.policy.slippage_per_leg
                    if direction == 1
                    else quote.bid - self.policy.slippage_per_leg
                )
                if fill_price <= 0 or min(quote.bid_size, quote.ask_size) < quantity * leg.ratio:
                    raise LedgerConflict("Insufficient displayed liquidity for local fill")
                per_package += (
                    direction * leg.ratio * current.contract.metadata.multiplier * fill_price
                )
                leg_prices[current.contract.symbol] = fill_price
            multiplier = intent.proposal.legs[0].observation.contract.metadata.multiplier
            if per_package > intent.limit_price * multiplier + 1e-8:
                self.ledger.transition(
                    client_id,
                    "working",
                    now,
                    details={"reason": "limit_not_marketable_in_local_model"},
                )
                return None
            fee = (
                sum(x.ratio for x in intent.proposal.legs) * quantity * self.policy.fee_per_contract
            )
            if self.policy.fee_per_contract > intent.fee_per_contract:
                raise LedgerConflict("Fill fee exceeds risk-validated fee")
            account = self.ledger.account()
            portfolio = self.ledger.portfolio(now)
            target = next(
                (lot for lot in portfolio.lots if lot.lot_id == intent.target_lot_id), None
            )
            if intent.action == "open" and row["filled_packages"]:
                target = next(lot for lot in portfolio.lots if lot.lot_id == client_id)
            effective = intent.model_copy(
                update={"proposal": intent.proposal.model_copy(update={"quantity": quantity})}
            )
            if intent.action == "open" and target is not None:
                effective = effective.model_copy(
                    update={"action": "add", "target_lot_id": target.lot_id}
                )
            if intent.action == "close" and target and quantity < target.proposal.quantity:
                effective = effective.model_copy(update={"action": "reduce"})
            # Revalidate the remaining package against the latest state immediately before fill.
            refreshed_legs = tuple(
                leg.model_copy(
                    update={
                        "observation": quotes.get(leg.observation.contract.symbol, leg.observation)
                    }
                )
                for leg in effective.proposal.legs
            )
            effective = effective.model_copy(
                update={
                    "proposal": effective.proposal.model_copy(
                        update={"legs": refreshed_legs, "observed_at": now}
                    ),
                    "created_at": now,
                }
            )
            validation_portfolio = portfolio.model_copy(
                update={
                    "pending": tuple(
                        pending
                        for pending in portfolio.pending
                        if pending.client_order_id != client_id
                    )
                }
            )
            validation_account = account.model_copy(
                update={
                    "buying_power": min(
                        account.equity, account.buying_power + decision.reserved_capital
                    ),
                    "options_buying_power": min(
                        account.equity, account.options_buying_power + decision.reserved_capital
                    ),
                }
            )
            fresh = self.engine.assess(
                effective, validation_account, validation_portfolio, market, now
            )
            self.ledger.event(
                "fill_risk_revalidation", json.loads(fresh.model_dump_json()), now, client_id
            )
            if not fresh.approved:
                self.ledger.transition(
                    client_id,
                    "rejected" if row["filled_packages"] == 0 else "unknown",
                    now,
                    details={"reason": "fill_risk_revalidation_denied", "reasons": fresh.reasons},
                )
                return None
            basis = (
                target.signed_cost_basis * quantity / target.proposal.quantity
                if closing and target
                else 0
            )
            cash_out = per_package * quantity + fee
            realized = -cash_out - basis if closing else 0.0
            lots = adjusted_lots(
                portfolio,
                effective,
                decision.maximum_loss * quantity / intent.proposal.quantity,
                decision.reserved_capital * quantity / intent.proposal.quantity,
                client_id,
                market,
                now,
            )
            updated = []
            for lot in lots:
                affected = lot.lot_id == (target.lot_id if target else client_id)
                if affected and not closing:
                    before_basis = target.signed_cost_basis if target else 0
                    lot = lot.model_copy(update={"signed_cost_basis": before_basis + cash_out})
                elif affected and closing:
                    lot = lot.model_copy(update={"realized_pnl": lot.realized_pnl + realized})
                updated.append(lot)
            self.ledger.save_lots(tuple(updated))
            cumulative = row["filled_packages"] + quantity
            state = "filled" if cumulative == intent.proposal.quantity else "partially_filled"
            self.ledger.transition(client_id, state, now, filled_packages=cumulative)
            details = {
                "environment": "synthetic_offline",
                "strategy_id": intent.proposal.strategy_id,
                "strategy_version": intent.strategy_version,
                "packages": quantity,
                "leg_prices": leg_prices,
                "signed_cash_outlay": cash_out,
                "fees": fee,
                "realized_pnl": realized,
                "rationale": intent.rationale,
                "action": intent.action,
            }
            self.ledger.db.execute(
                "INSERT INTO fills VALUES (?,?,?,?)",
                (client_id + ":" + str(cumulative), client_id, now.isoformat(), canonical(details)),
            )
            result = self._mark(market, now, realized_increment=realized, cash_increment=-cash_out)
            self.ledger.event("synthetic_fill", details, now, client_id)
            return result

    def performance(self):
        by_strategy = {}
        for row in self.ledger.db.execute("SELECT details FROM fills ORDER BY at,fill_id"):
            fill = json.loads(row[0])
            key = fill["strategy_id"] + ":" + fill["strategy_version"]
            entry = by_strategy.setdefault(
                key, {"realized_pnl": 0.0, "fees": 0.0, "filled_packages": 0}
            )
            entry["realized_pnl"] += fill["realized_pnl"]
            entry["fees"] += fill["fees"]
            entry["filled_packages"] += fill["packages"]
        return by_strategy
