"""Durable broker observation/recovery; no submission, resend or cancellation writes."""

import json
from datetime import datetime
from decimal import Decimal, InvalidOperation

from quant_lab.execution.domain import (
    MarketState,
    OrderIntent,
    PortfolioState,
    RiskAssessment,
    canonical,
)
from quant_lab.execution.ledger import Ledger
from quant_lab.portfolio.management import adjusted_lots

STATUS = {
    "accepted": "working",
    "new": "working",
    "pending_new": "submitted",
    "partially_filled": "partially_filled",
    "filled": "filled",
    "rejected": "rejected",
    "canceled": "canceled",
    "expired": "expired",
    "pending_cancel": "cancel_pending",
}


class OrderLifecycle:
    def __init__(self, ledger: Ledger):
        self.ledger = ledger

    def ambiguous_submission(self, client_id: str, now: datetime):
        with self.ledger.transaction():
            self.ledger.transition(
                client_id,
                "unknown",
                now,
                details={
                    "reason": "submission_outcome_unknown; "
                    "query client_order_id before any new request"
                },
            )

    def reconcile(self, client_id: str, reader, now: datetime):
        try:
            broker = reader.get_order_by_client_id(client_id)
            if hasattr(broker, "model_dump"):
                broker = broker.model_dump(mode="json")
        except Exception:
            self.ambiguous_submission(client_id, now)
            return "unknown"
        with self.ledger.transaction():
            local = self.ledger.order(client_id)
            intent = OrderIntent.model_validate_json(local["intent"])
            valid = (
                broker.get("client_order_id") == client_id
                and broker.get("order_class") == "mleg"
                and broker.get("id") is not None
                and local["broker_id"] in {None, str(broker.get("id"))}
            )
            package_qty = 0
            try:
                qty = Decimal(str(broker.get("filled_qty", 0)))
                if Decimal(str(broker.get("qty", -1))) != intent.proposal.quantity:
                    valid = False
                if qty != int(qty) or not 0 <= int(qty) <= intent.proposal.quantity:
                    valid = False
                package_qty = int(qty)
                legs = {leg["symbol"]: leg for leg in broker.get("legs", [])}
                if len(legs) != len(intent.proposal.legs):
                    valid = False
                closing = intent.action in {"reduce", "close"}
                for leg in intent.proposal.legs:
                    actual = legs.get(leg.observation.contract.symbol, {})
                    side = "buy" if leg.direction * (-1 if closing else 1) == 1 else "sell"
                    expected_intent = side + ("_to_close" if closing else "_to_open")
                    if (
                        actual.get("side") != side
                        or actual.get("position_intent") != expected_intent
                        or Decimal(str(actual.get("filled_qty", -1))) != package_qty * leg.ratio
                        or Decimal(str(actual.get("qty", -1)))
                        != intent.proposal.quantity * leg.ratio
                    ):
                        valid = False
            except (ValueError, TypeError, InvalidOperation, KeyError, OverflowError):
                valid = False
            state = STATUS.get(broker.get("status"), "unknown") if valid else "unknown"
            if state == "filled" and package_qty != intent.proposal.quantity:
                state = "unknown"
                valid = False
            if valid and package_qty > local["filled_packages"]:
                try:
                    self._attribute_fill(local, intent, broker, legs, package_qty, now)
                except (ValueError, TypeError, KeyError, InvalidOperation, StopIteration):
                    state, valid = "unknown", False
            self.ledger.transition(
                client_id,
                state,
                now,
                filled_packages=(package_qty if valid else None),
                broker_id=str(broker.get("id")) if valid else None,
                details={
                    "source": "broker_read",
                    "parent_and_legs_consistent": valid,
                    "broker_status": str(broker.get("status")),
                    "requires_position_reconciliation": package_qty > 0,
                },
            )
            return state

    def _attribute_fill(self, local, intent, broker, legs, cumulative, now):
        if self.ledger.environment != "alpaca_paper":
            raise ValueError("Broker fills cannot update an offline simulation")
        cumulative_cash = Decimal(0)
        ids = set()
        closing = intent.action in {"reduce", "close"}
        for leg in intent.proposal.legs:
            actual = legs[leg.observation.contract.symbol]
            price = Decimal(str(actual["filled_avg_price"]))
            if not price.is_finite() or price <= 0 or not actual.get("id") or actual["id"] in ids:
                raise ValueError("Verified unique leg IDs and finite fill prices are required")
            ids.add(actual["id"])
            direction = -leg.direction if closing else leg.direction
            cumulative_cash += (
                direction
                * leg.ratio
                * cumulative
                * Decimal(str(leg.observation.contract.metadata.multiplier))
                * price
            )
        limit = (
            Decimal(str(intent.limit_price))
            * Decimal(str(intent.proposal.legs[0].observation.contract.metadata.multiplier))
            * cumulative
        )
        if cumulative_cash > limit + Decimal("0.000001"):
            raise ValueError("Broker fills exceed native package limit")
        previous = self.ledger.db.execute(
            "SELECT details FROM fills WHERE client_id=? ORDER BY at,fill_id", (local["client_id"],)
        ).fetchall()
        prior_cash = (
            Decimal(str(json.loads(previous[-1][0])["broker_cumulative_cash"]))
            if previous
            else Decimal(0)
        )
        quantity = cumulative - local["filled_packages"]
        snapshot = self.ledger.db.execute(
            "SELECT details FROM journal WHERE client_id=? AND event='risk_approved' "
            "ORDER BY sequence DESC LIMIT 1",
            (local["client_id"],),
        ).fetchone()
        if snapshot is None:
            raise ValueError("Missing original risk/market provenance")
        market = MarketState.model_validate(json.loads(snapshot[0])["market_snapshot"])
        decision = RiskAssessment.model_validate_json(local["risk"])
        portfolio = PortfolioState(
            account_key=self.ledger.account_key,
            environment="alpaca_paper",
            observed_at=now,
            lots=self.ledger.lots(),
            pending=(),
            broker_positions=(),
            reconciled=False,
        )
        target = next((lot for lot in portfolio.lots if lot.lot_id == intent.target_lot_id), None)
        if intent.action == "open" and local["filled_packages"]:
            target = next(lot for lot in portfolio.lots if lot.lot_id == local["client_id"])
        effective = intent.model_copy(
            update={"proposal": intent.proposal.model_copy(update={"quantity": quantity})}
        )
        if target and intent.action == "open":
            effective = effective.model_copy(
                update={"action": "add", "target_lot_id": target.lot_id}
            )
        if target and intent.action == "close" and quantity < target.proposal.quantity:
            effective = effective.model_copy(update={"action": "reduce"})
        lots = adjusted_lots(
            portfolio,
            effective,
            decision.maximum_loss * quantity / intent.proposal.quantity,
            decision.reserved_capital * quantity / intent.proposal.quantity,
            local["client_id"],
            market,
            now,
        )
        booked = []
        for lot in lots:
            if lot.lot_id == (target.lot_id if target else local["client_id"]):
                basis = (
                    lot.signed_cost_basis
                    if closing
                    else (target.signed_cost_basis if target else 0)
                    + float(cumulative_cash - prior_cash)
                )
                lot = lot.model_copy(
                    update={
                        "signed_cost_basis": basis,
                        "realized_pnl": None,
                        "unrealized_pnl": None,
                        "greeks_per_package": None,
                        "greeks_observed_at": None,
                        "cost_basis_status": "broker_fill_excluding_unknown_fees",
                    }
                )
            booked.append(lot)
        self.ledger.save_lots(tuple(booked))
        details = {
            "source": "verified_broker_parent_and_legs",
            "broker_parent_id": broker["id"],
            "leg_ids": sorted(ids),
            "packages": quantity,
            "strategy_id": intent.proposal.strategy_id,
            "broker_cumulative_cash": str(cumulative_cash),
            "actual_fees": None,
            "realized_pnl": None,
            "rationale": intent.rationale,
        }
        self.ledger.db.execute(
            "INSERT INTO fills VALUES (?,?,?,?)",
            (
                local["client_id"] + ":broker:" + str(cumulative),
                local["client_id"],
                now.isoformat(),
                canonical(details),
            ),
        )
        self.ledger.event("broker_fill_attributed", details, now, local["client_id"])
