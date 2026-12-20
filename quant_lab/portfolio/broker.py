"""Read-only Alpaca source-of-truth snapshots; unknown attribution blocks readiness."""

import hashlib
from datetime import datetime

from alpaca.trading.enums import QueryOrderStatus
from alpaca.trading.requests import GetOrdersRequest

from quant_lab.execution.domain import AccountState, BrokerPosition, PortfolioState
from quant_lab.portfolio.management import reconcile_positions


class BrokerPortfolioService:
    def __init__(self, reader):
        self.reader = reader

    def snapshot(self, ledger, now: datetime, *, high_water_equity: float | None = None):
        raw = self.reader.get_account()
        positions = self.reader.get_all_positions()
        orders = self.reader.get_orders(
            GetOrdersRequest(status=QueryOrderStatus.OPEN, nested=True, limit=500)
        )
        account_key = hashlib.sha256(str(raw["id"]).encode()).hexdigest()
        if ledger.account_key != account_key or ledger.environment != "alpaca_paper":
            raise ValueError("Broker account does not match the local ledger binding")
        broker = tuple(
            BrokerPosition(
                symbol=p["symbol"],
                signed_quantity=(
                    -abs(float(p["qty"])) if p["side"] == "short" else abs(float(p["qty"]))
                ),
                cost_basis=p.get("cost_basis"),
                unrealized_pnl=p.get("unrealized_pl"),
            )
            for p in positions
        )
        lots = ledger.lots()
        issues = list(reconcile_positions(lots, broker))
        if len(orders) >= 500:
            issues.append("broker_open_order_list_potentially_truncated")
        known = {item.client_order_id for item in ledger.pending()}
        reported = {o.get("client_order_id") for o in orders}
        if known != reported:
            issues.append("pending_order_reconciliation_mismatch")
        if any(ledger.order(key) is None for key in reported):
            issues.append("unattributed_broker_order")
        # Broker API has no realized-P&L attribution by local strategy; do not infer it.
        blocked = str(raw.get("status", "")).upper() != "ACTIVE" or any(
            raw.get(name) is not False
            for name in ("trading_blocked", "account_blocked", "trade_suspended_by_user")
        )
        account = AccountState(
            account_key=account_key,
            environment="alpaca_paper",
            observed_at=now,
            equity=raw["equity"],
            cash=raw["cash"],
            buying_power=raw.get("buying_power"),
            options_buying_power=raw.get("options_buying_power"),
            day_start_equity=raw.get("last_equity"),
            high_water_equity=high_water_equity,
            realized_pnl=None,
            unrealized_pnl=(
                sum(p.unrealized_pnl for p in broker)
                if all(p.unrealized_pnl is not None for p in broker)
                else None
            ),
            margin_used=raw.get("initial_margin"),
            external_flows_since_day_start=raw.get("intraday_adjustments"),
            trading_blocked=blocked,
            options_trading_level=raw.get("options_trading_level"),
        )
        portfolio = PortfolioState(
            account_key=account_key,
            environment="alpaca_paper",
            observed_at=now,
            lots=lots,
            pending=ledger.pending(),
            broker_positions=broker,
            reconciled=not issues,
            reconciliation_issues=tuple(issues),
        )
        with ledger.transaction():
            ledger.save_account(account)
            ledger.event(
                "broker_portfolio_read",
                {
                    "reconciled": not issues,
                    "issues": issues,
                    "position_count": len(broker),
                    "pending_order_count": len(orders),
                    "realized_pnl": "unknown_without_verified_fill_history",
                },
                now,
            )
        return account, portfolio
