"""Atomic research reservations. Unknown usage retains its possible call envelope."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from pydantic import Field

from quant_lab.agents.research_models import ResearchBudget, Role
from quant_lab.data.models import Record
from quant_lab.execution.domain import canonical, fingerprint


class CallEnvelope(Record):
    run_id: str = Field(min_length=1, max_length=128)
    agent_id: Role
    model_id: str = Field(min_length=1, max_length=160)
    input_tokens: int = Field(ge=0, strict=True)
    provider_maximum_output_tokens: int = Field(gt=0, strict=True)
    maximum_estimated_usd: Decimal = Field(ge=0)
    capability_reference: str = Field(min_length=1, max_length=240)


class ReportedUsage(Record):
    input_tokens: int = Field(ge=0, strict=True)
    output_tokens: int = Field(ge=0, strict=True)
    cached_input_tokens: int | None = Field(default=None, ge=0, strict=True)
    reasoning_output_tokens: int | None = Field(default=None, ge=0, strict=True)
    reported_usd: Decimal | None = Field(default=None, ge=0)
    receipt_reference: str = Field(min_length=1, max_length=240)


class BudgetExceeded(ValueError):
    pass


class ResearchBudgetLedger:
    def __init__(self, store):
        self.store = store
        with store.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS research_call_reservations(
                    id TEXT PRIMARY KEY,owner TEXT,run_id TEXT,agent_id TEXT,model_id TEXT,
                    created_at TEXT,day TEXT,input_tokens INTEGER,output_tokens INTEGER,
                    estimated_usd TEXT,body TEXT,idempotency TEXT,
                    UNIQUE(owner,idempotency));
                CREATE TABLE IF NOT EXISTS research_call_events(
                    id TEXT PRIMARY KEY,reservation_id TEXT,event TEXT,at TEXT,body TEXT,
                    UNIQUE(reservation_id,event));
            """)

    def _totals(self, db, owner, *, run_id=None, day=None):
        rows = db.execute(
            "SELECT r.id,r.input_tokens,r.output_tokens,r.estimated_usd,e.body "
            "FROM research_call_reservations r LEFT JOIN research_call_events e "
            "ON e.reservation_id=r.id AND e.event='reported_usage' "
            "WHERE r.owner=? AND (? IS NULL OR r.run_id=?) "
            "AND (? IS NULL OR r.day=?)",
            (owner, run_id, run_id, day, day),
        ).fetchall()
        tokens, estimate, unknown = 0, Decimal(0), 0
        reported_charge, unknown_charge = Decimal(0), 0
        for _, input_tokens, output_tokens, estimated_usd, receipt in rows:
            if receipt:
                usage = ReportedUsage.model_validate_json(receipt)
                tokens += usage.input_tokens + usage.output_tokens
                estimate += max(Decimal(estimated_usd), usage.reported_usd or Decimal(0))
                if usage.reported_usd is None:
                    unknown_charge += 1
                else:
                    reported_charge += usage.reported_usd
            else:
                tokens += input_tokens + output_tokens
                estimate += Decimal(estimated_usd)
                unknown += 1
                unknown_charge += 1
        return {
            "calls": len(rows),
            "committed_tokens": tokens,
            "conservative_estimated_usd": str(estimate),
            "unreported_calls": unknown,
            "actual_charge": str(reported_charge) if not unknown_charge else None,
            "known_reported_charge": str(reported_charge),
            "subscription_credit_debit": None,
        }

    def reserve(
        self,
        owner,
        envelope: CallEnvelope,
        policy: ResearchBudget,
        *,
        daily_tokens: int,
        daily_estimated_usd: Decimal,
        idempotency: str,
        now=None,
    ):
        envelope = CallEnvelope.model_validate_json(envelope.model_dump_json())
        policy = ResearchBudget.model_validate_json(policy.model_dump_json())
        now = now or datetime.now(UTC)
        if (
            now.tzinfo is None
            or not 8 <= len(idempotency) <= 80
            or daily_tokens <= 0
            or not daily_estimated_usd.is_finite()
            or daily_estimated_usd < 0
        ):
            raise ValueError("Explicit valid research ledger limits and identity required")
        body = canonical(envelope)
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                "SELECT id,body FROM research_call_reservations WHERE owner=? AND idempotency=?",
                (owner, idempotency),
            ).fetchone()
            if old:
                if fingerprint(old[1]) != fingerprint(body):
                    raise ValueError("Idempotency key belongs to a different call envelope")
                return old[0]
            run = self._totals(db, owner, run_id=envelope.run_id)
            day = self._totals(db, owner, day=now.astimezone(UTC).date().isoformat())
            tokens = envelope.input_tokens + envelope.provider_maximum_output_tokens
            if (
                run["calls"] >= policy.maximum_model_calls
                or run["committed_tokens"] + tokens > policy.maximum_tokens
                or Decimal(run["conservative_estimated_usd"]) + envelope.maximum_estimated_usd
                > policy.maximum_estimated_usd
                or day["committed_tokens"] + tokens > daily_tokens
                or Decimal(day["conservative_estimated_usd"]) + envelope.maximum_estimated_usd
                > daily_estimated_usd
            ):
                raise BudgetExceeded("Research call would exceed its reserved run/day envelope")
            agents = {
                r[0]
                for r in db.execute(
                    "SELECT DISTINCT agent_id FROM research_call_reservations "
                    "WHERE owner=? AND run_id=?",
                    (owner, envelope.run_id),
                )
            }
            if len(agents | {envelope.agent_id}) > policy.maximum_agents:
                raise BudgetExceeded("Research agent count would exceed the run limit")
            key = uuid4().hex
            db.execute(
                "INSERT INTO research_call_reservations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    key,
                    owner,
                    envelope.run_id,
                    envelope.agent_id,
                    envelope.model_id,
                    now.isoformat(),
                    now.astimezone(UTC).date().isoformat(),
                    envelope.input_tokens,
                    envelope.provider_maximum_output_tokens,
                    str(envelope.maximum_estimated_usd),
                    body,
                    idempotency,
                ),
            )
        return key

    def record(self, owner, key, usage: ReportedUsage | None):
        if usage is not None:
            usage = ReportedUsage.model_validate_json(usage.model_dump_json())
        if usage and (
            (usage.cached_input_tokens or 0) > usage.input_tokens
            or (usage.reasoning_output_tokens or 0) > usage.output_tokens
        ):
            raise ValueError("Normalized usage includes cached input and reasoning output")
        event = "reported_usage" if usage else "usage_unknown"
        body = canonical(usage) if usage else "{}"
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            reservation = db.execute(
                "SELECT owner FROM research_call_reservations WHERE id=?", (key,)
            ).fetchone()
            if reservation is None or reservation[0] != owner:
                raise KeyError("Call reservation unavailable")
            prior = db.execute(
                "SELECT body FROM research_call_events WHERE reservation_id=? AND event=?",
                (key, event),
            ).fetchone()
            if prior:
                if prior[0] != body:
                    raise ValueError("Existing usage receipt cannot be relabeled or replaced")
                return
            db.execute(
                "INSERT INTO research_call_events VALUES(?,?,?,?,?)",
                (uuid4().hex, key, event, datetime.now(UTC).isoformat(), body),
            )

    def snapshot(self, owner, *, run_id=None):
        with self.store.connection() as db:
            return self._totals(db, owner, run_id=run_id)
