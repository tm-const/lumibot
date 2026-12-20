"""Native mleg payload and risk-reservation adapter. Broker writes are not authorized."""

import json
from datetime import UTC, datetime

from alpaca.trading.enums import OrderClass, OrderSide, PositionIntent, TimeInForce
from alpaca.trading.requests import LimitOrderRequest, OptionLegRequest

from quant_lab.config.settings import Settings
from quant_lab.execution.domain import OrderIntent, RiskAssessment, canonical, fingerprint
from quant_lab.execution.ledger import ACTIVE, Ledger, LedgerConflict
from quant_lab.execution.paper import ExecutionDisabledError
from quant_lab.risk.engine import RiskEngine
from quant_lab.risk.market import QUALIFIED, standard_contract
from quant_lab.strategies.construction import RULES, _strike_rule


def exposure_key(intent) -> str:
    return fingerprint(
        {
            "action": intent.action,
            "target": intent.target_lot_id,
            "legs": sorted(
                (x.observation.contract.symbol, x.direction, x.ratio) for x in intent.proposal.legs
            ),
        }
    )


def native_payload(intent, client_id: str) -> dict:
    intent = OrderIntent.model_validate_json(intent.model_dump_json())
    if intent.proposal.strategy_id not in QUALIFIED:
        raise ValueError("Structure is not qualified for native payload construction")
    if (
        tuple((x.observation.contract.right, x.direction, x.ratio) for x in intent.proposal.legs)
        != RULES[intent.proposal.strategy_id]
        or len({x.observation.contract.expiration for x in intent.proposal.legs}) != 1
        or not _strike_rule(
            intent.proposal.strategy_id,
            tuple(x.observation.contract.strike for x in intent.proposal.legs),
        )
        or not all(standard_contract(x.observation.contract) for x in intent.proposal.legs)
    ):
        raise ValueError("Invalid or unverified native option package")
    closing = intent.action in {"reduce", "close"}
    legs = []
    for leg in intent.proposal.legs:
        direction = -leg.direction if closing else leg.direction
        side = OrderSide.BUY if direction == 1 else OrderSide.SELL
        name = ("buy" if direction == 1 else "sell") + ("_to_close" if closing else "_to_open")
        legs.append(
            OptionLegRequest(
                symbol=leg.observation.contract.symbol,
                ratio_qty=leg.ratio,
                side=side,
                position_intent=PositionIntent(name),
            )
        )
    order = LimitOrderRequest(
        qty=intent.proposal.quantity,
        order_class=OrderClass.MLEG,
        time_in_force=TimeInForce.DAY,
        limit_price=intent.limit_price,
        client_order_id=client_id,
        legs=legs,
    )
    payload = order.model_dump(mode="json", exclude_none=True)
    # No top-level symbol or side: Alpaca mleg legs carry their own intents.
    payload.pop("symbol", None)
    payload.pop("side", None)
    payload["qty"] = str(intent.proposal.quantity)
    payload["limit_price"] = f"{intent.limit_price:.2f}"
    for wire, leg in zip(payload["legs"], intent.proposal.legs, strict=True):
        wire["ratio_qty"] = str(leg.ratio)
    return payload


class PaperExecutionAdapter:
    endpoint = "https://paper-api.alpaca.markets/v2"

    def __init__(self, settings: Settings, engine: RiskEngine, ledger: Ledger, *, clock=None):
        settings.assert_paper_only()
        self.settings, self.engine, self.ledger = settings, engine, ledger
        self.clock = clock or (lambda: datetime.now(UTC))

    def prepare(self, intent, account, portfolio, market, prior: RiskAssessment | None = None):
        try:
            return self._prepare(intent, account, portfolio, market, prior)
        except (LedgerConflict, ExecutionDisabledError) as error:
            with self.ledger.transaction():
                self.ledger.event(
                    "readiness_blocked",
                    {"reason": str(error), "intent_fingerprint": fingerprint(intent)},
                    self.clock(),
                )
            raise

    def _prepare(self, intent, account, portfolio, market, prior):
        now = self.clock()
        with self.ledger.transaction():
            if self.ledger.killed:
                raise ExecutionDisabledError("Emergency kill switch blocks readiness")
            if (
                account.account_key != self.ledger.account_key
                or account.environment != self.ledger.environment
                or (self.settings.operating_mode == "offline_simulation")
                != (account.environment == "synthetic_offline")
            ):
                raise LedgerConflict("Operating mode/account/ledger mismatch")
            actual = sorted(
                (p.model_dump(mode="json") for p in self.ledger.pending()),
                key=lambda p: p["client_order_id"],
            )
            supplied = sorted(
                (p.model_dump(mode="json") for p in portfolio.pending),
                key=lambda p: p["client_order_id"],
            )
            if fingerprint(actual) != fingerprint(supplied):
                raise LedgerConflict("Snapshot omitted or changed pending reservations")

            def position_identity(lot):
                return (
                    lot.lot_id,
                    lot.proposal.model_dump(mode="json"),
                    lot.reserved_risk,
                    lot.allocated_capital,
                    lot.signed_cost_basis,
                    lot.originating_order_ids,
                )

            if fingerprint(sorted(position_identity(x) for x in self.ledger.lots())) != fingerprint(
                sorted(position_identity(x) for x in portfolio.lots)
            ):
                raise LedgerConflict("Snapshot differs from persistent attributed holdings")
            if prior is not None and (
                not prior.approved
                or prior.expires_at < now
                or prior.context_fingerprint
                != self.engine.context(intent, account, portfolio, market)
                or prior.binding
                != fingerprint(
                    {
                        "context": prior.context_fingerprint,
                        "assessed_at": prior.assessed_at.isoformat(),
                        "expires_at": prior.expires_at.isoformat(),
                    }
                )
            ):
                raise LedgerConflict("Stale or changed risk assessment")
            decision = self.engine.assess(intent, account, portfolio, market, now)
            client_id = decision.client_order_id
            if self.ledger.order(client_id) is not None:
                raise LedgerConflict(
                    "Client order identity already recorded; reconcile, do not retry"
                )
            key = exposure_key(intent)
            for row in self.ledger.db.execute("SELECT exposure_key,status FROM orders"):
                if row["status"] in ACTIVE and row["exposure_key"] == key:
                    raise LedgerConflict("Duplicate economic exposure already pending")
            if intent.action == "open" and any(
                exposure_key(
                    intent.model_copy(update={"proposal": lot.proposal, "target_lot_id": None})
                )
                == key
                for lot in portfolio.lots
            ):
                raise LedgerConflict("Duplicate existing exposure; use an identified add proposal")
            payload = native_payload(intent, client_id) if decision.approved else None
            self.ledger.event(
                "order_proposed",
                {
                    "intent_fingerprint": fingerprint(intent),
                    "action": intent.action,
                    "rationale": intent.rationale,
                },
                now,
                client_id,
            )
            self.ledger.db.execute(
                "INSERT INTO orders(client_id,intent_hash,exposure_key,intent,status,risk,"
                "payload,updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (
                    client_id,
                    fingerprint(intent),
                    key,
                    intent.model_dump_json(),
                    "ready" if decision.approved else "rejected",
                    decision.model_dump_json(),
                    canonical(payload) if payload else None,
                    now.isoformat(),
                ),
            )
            self.ledger.event(
                "risk_approved" if decision.approved else "risk_rejected",
                {
                    "intent": json.loads(canonical(intent)),
                    "decision": json.loads(decision.model_dump_json()),
                    "account_snapshot": json.loads(account.model_dump_json()),
                    "market_snapshot": json.loads(market.model_dump_json()),
                    "portfolio_snapshot": json.loads(portfolio.model_dump_json()),
                },
                now,
                client_id,
            )
            if payload is not None:
                self.ledger.event(
                    "submission_ready_dry_run",
                    {"payload": payload, "broker_submission_authorized": False},
                    now,
                    client_id,
                )
            return decision, payload

    def submit(self, *args, **kwargs):
        # No POST-capable broker transport is shipped in this sprint. Neither mode flags,
        # a copied assessment, nor a payload can create operator authorization.
        raise ExecutionDisabledError(
            "Broker-side paper submission is not operator-authorized in this release; use dry-run"
        )
