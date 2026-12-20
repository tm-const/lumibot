"""SQLite application state with transactional reservations, journal and restart recovery."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from quant_lab.execution.domain import (
    AccountState,
    ManagedLot,
    OrderIntent,
    PendingReservation,
    PortfolioState,
    canonical,
)
from quant_lab.portfolio.management import broker_positions

TERMINAL = {"filled", "rejected", "canceled", "expired"}
ACTIVE = {"ready", "submitted", "working", "partially_filled", "unknown", "cancel_pending"}
TRANSITIONS = {
    "ready": {
        "submitted",
        "working",
        "partially_filled",
        "filled",
        "unknown",
        "rejected",
        "canceled",
    },
    "submitted": {
        "working",
        "partially_filled",
        "filled",
        "rejected",
        "canceled",
        "expired",
        "unknown",
        "cancel_pending",
    },
    "working": {
        "partially_filled",
        "filled",
        "rejected",
        "canceled",
        "expired",
        "unknown",
        "cancel_pending",
    },
    "partially_filled": {
        "partially_filled",
        "filled",
        "canceled",
        "expired",
        "unknown",
        "cancel_pending",
    },
    "unknown": {
        "submitted",
        "working",
        "partially_filled",
        "filled",
        "rejected",
        "canceled",
        "expired",
    },
    "cancel_pending": {"partially_filled", "filled", "canceled", "expired", "unknown"},
}


class LedgerConflict(RuntimeError):
    pass


class Ledger:
    def __init__(self, path: Path | str, environment: str, account_key: str):
        if (
            environment not in {"synthetic_offline", "historical_backtest", "alpaca_paper"}
            or not account_key
        ):
            raise ValueError("Explicit supported environment and account binding required")
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.environment, self.account_key = environment, account_key
        self.db = sqlite3.connect(str(path), isolation_level=None, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS orders (
                client_id TEXT PRIMARY KEY, intent_hash TEXT NOT NULL, exposure_key TEXT NOT NULL,
                intent TEXT NOT NULL, status TEXT NOT NULL, risk TEXT NOT NULL, payload TEXT,
                filled_packages INTEGER NOT NULL DEFAULT 0, broker_id TEXT,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS journal (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,at TEXT NOT NULL,
                client_id TEXT,event TEXT NOT NULL,details TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS lots (lot_id TEXT PRIMARY KEY,body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS fills (fill_id TEXT PRIMARY KEY,client_id TEXT NOT NULL,
                at TEXT NOT NULL,details TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS equity_history (sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                at TEXT NOT NULL,body TEXT NOT NULL);
        """)
        with self.transaction():
            for name, value in (
                ("environment", environment),
                ("account_key", account_key),
                ("schema_version", "1"),
            ):
                row = self.db.execute("SELECT value FROM metadata WHERE key=?", (name,)).fetchone()
                if row is not None and row[0] != value:
                    raise LedgerConflict("Ledger account/environment mismatch")
                self.db.execute("INSERT OR IGNORE INTO metadata VALUES (?,?)", (name, value))
            self.db.execute("INSERT OR IGNORE INTO metadata VALUES ('kill_switch','true')")

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    def event(self, event: str, details: dict, at: datetime, client_id: str | None = None):
        self.db.execute(
            "INSERT INTO journal(at,client_id,event,details) VALUES (?,?,?,?)",
            (at.isoformat(), client_id, event, canonical(details)),
        )

    @property
    def killed(self) -> bool:
        return (
            self.db.execute("SELECT value FROM metadata WHERE key='kill_switch'").fetchone()[0]
            != "false"
        )

    def set_kill_switch(self, blocked: bool, *, reason: str):
        if type(blocked) is not bool or not reason:
            raise ValueError("Explicit switch state and reason required")
        with self.transaction():
            self.db.execute(
                "UPDATE metadata SET value=? WHERE key='kill_switch'",
                ("true" if blocked else "false",),
            )
            self.event("kill_switch", {"blocked": blocked, "reason": reason}, datetime.now(UTC))

    def order(self, client_id: str):
        return self.db.execute("SELECT * FROM orders WHERE client_id=?", (client_id,)).fetchone()

    def pending(self):
        result = []
        for row in self.db.execute("SELECT * FROM orders ORDER BY client_id"):
            if row["status"] not in ACTIVE:
                continue
            risk = json.loads(row["risk"])
            result.append(
                PendingReservation(
                    client_order_id=row["client_id"],
                    intent=OrderIntent.model_validate_json(row["intent"]),
                    reserved_risk=risk["maximum_loss"] or 0,
                    reserved_capital=risk["reserved_capital"] or 0,
                )
            )
        return tuple(result)

    def lots(self):
        return tuple(
            ManagedLot.model_validate_json(row[0])
            for row in self.db.execute("SELECT body FROM lots ORDER BY lot_id")
        )

    def portfolio(self, at: datetime) -> PortfolioState:
        if self.environment != "synthetic_offline":
            raise LedgerConflict("Broker portfolios require external reconciliation")
        lots = self.lots()
        return PortfolioState(
            account_key=self.account_key,
            environment=self.environment,
            observed_at=at,
            lots=lots,
            pending=self.pending(),
            broker_positions=broker_positions(lots),
            reconciled=True,
        )

    def save_lots(self, lots):
        self.db.execute("DELETE FROM lots")
        self.db.executemany(
            "INSERT INTO lots VALUES (?,?)", [(lot.lot_id, lot.model_dump_json()) for lot in lots]
        )

    def save_account(self, account: AccountState):
        if account.account_key != self.account_key or account.environment != self.environment:
            raise LedgerConflict("Account/environment mismatch")
        self.db.execute(
            "INSERT INTO equity_history(at,body) VALUES (?,?)",
            (account.observed_at.isoformat(), account.model_dump_json()),
        )

    def account(self) -> AccountState:
        row = self.db.execute(
            "SELECT body FROM equity_history ORDER BY sequence DESC LIMIT 1"
        ).fetchone()
        if row is None:
            raise LedgerConflict("No account baseline recorded")
        return AccountState.model_validate_json(row[0])

    def transition(
        self,
        client_id: str,
        state: str,
        at: datetime,
        *,
        filled_packages: int | None = None,
        broker_id: str | None = None,
        details: dict | None = None,
    ):
        row = self.order(client_id)
        if row is None:
            raise LedgerConflict("Unknown local order")
        if row["status"] == state and state in TERMINAL:
            return  # Idempotent terminal observation, never replay a fill.
        if state != row["status"] and state not in TRANSITIONS.get(row["status"], set()):
            raise LedgerConflict("Invalid order-state transition")
        intent = OrderIntent.model_validate_json(row["intent"])
        filled = row["filled_packages"] if filled_packages is None else filled_packages
        if (
            not isinstance(filled, int)
            or not row["filled_packages"] <= filled <= intent.proposal.quantity
            or (state == "filled" and filled != intent.proposal.quantity)
        ):
            raise LedgerConflict("Invalid cumulative package fill count")
        self.db.execute(
            "UPDATE orders SET status=?,filled_packages=?,broker_id=COALESCE(?,broker_id),"
            "updated_at=? WHERE client_id=?",
            (state, filled, broker_id, at.isoformat(), client_id),
        )
        self.event("order_" + state, details or {"filled_packages": filled}, at, client_id)

    def recover(self, at: datetime):
        """Unknown submissions retain reservations; never automatically resend on restart."""
        with self.transaction():
            for row in self.db.execute(
                "SELECT * FROM orders WHERE status IN "
                "('submitted','working','partially_filled','cancel_pending')"
            ).fetchall():
                self.transition(
                    row["client_id"],
                    "unknown",
                    at,
                    details={"reason": "restart_requires_broker_reconciliation"},
                )

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
