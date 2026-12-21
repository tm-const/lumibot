"""Owned, versioned, licensed research summaries. Sources are untrusted evidence."""

from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import parse_qsl
from uuid import uuid4

from pydantic import AwareDatetime, Field, HttpUrl, model_validator

from quant_lab.data.models import Record
from quant_lab.execution.domain import canonical, fingerprint


class EvidenceInput(Record):
    source_id: str = Field(min_length=1, max_length=120)
    document_id: str = Field(min_length=1, max_length=160)
    version_id: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=240)
    summary: str = Field(min_length=1, max_length=6000)
    url: HttpUrl | None = None
    kind: Literal[
        "observation",
        "calculation_reference",
        "opinion",
        "model_inference",
        "hypothetical_forecast",
        "unsupported_claim",
    ]
    assets: tuple[str, ...] = Field(default=(), max_length=40)
    published_at: AwareDatetime | None = None
    available_at: AwareDatetime | None = None
    availability_basis: Literal["declared", "estimated", "unknown"]
    estimate_reason: str | None = Field(default=None, min_length=12, max_length=1000)
    retrieved_at: AwareDatetime
    observed_at: AwareDatetime | None = None
    dataset_id: str | None = Field(default=None, max_length=128)
    calculation_id: str | None = Field(default=None, max_length=128)
    event_group: str | None = Field(default=None, max_length=160)
    quality: tuple[str, ...] = Field(default=(), max_length=20)
    license_label: str = Field(min_length=1, max_length=240)
    retention_hours: float = Field(gt=0, le=168)
    export_policy: Literal["local_only", "licensed_summary"] = "local_only"

    @model_validator(mode="after")
    def coherent(self):
        if self.availability_basis == "unknown":
            if self.available_at is not None or self.estimate_reason is not None:
                raise ValueError("Unknown availability must remain null")
        elif self.available_at is None:
            raise ValueError("Declared or estimated availability requires a timestamp")
        if self.availability_basis == "estimated" and not self.estimate_reason:
            raise ValueError("Estimated availability requires an explicit basis")
        if self.published_at and self.available_at and self.available_at < self.published_at:
            raise ValueError("A known publication cannot follow public availability")
        if self.kind == "calculation_reference" and not self.calculation_id:
            raise ValueError("Calculation evidence requires a saved calculation reference")
        if self.url and (self.url.username or self.url.password):
            raise ValueError("Source URLs must not contain credentials")
        if self.url and any(
            key.casefold()
            in {"token", "access_token", "api_key", "apikey", "secret", "password", "authorization"}
            for key, _ in parse_qsl(self.url.query or "")
        ):
            raise ValueError("Source URLs must not contain authentication parameters")
        if any(not asset.strip() or len(asset) > 40 for asset in self.assets):
            raise ValueError("Explicit bounded asset identifiers required")
        return self


class HypothesisInput(Record):
    title: str = Field(min_length=1, max_length=240)
    thesis: str = Field(min_length=1, max_length=4000)
    assets: tuple[str, ...] = Field(default=(), max_length=40)
    supporting_evidence: tuple[str, ...] = Field(default=(), max_length=100)
    contradictory_evidence: tuple[str, ...] = Field(default=(), max_length=100)
    timeframe: str | None = Field(default=None, max_length=240)
    invalidation_conditions: tuple[str, ...] = Field(min_length=1, max_length=20)
    evaluation_method: str = Field(min_length=1, max_length=3000)
    status: Literal[
        "proposed",
        "under_investigation",
        "testing",
        "inconclusive",
        "contradicted",
        "expired",
        "archived",
    ] = "proposed"
    as_of: AwareDatetime
    mode: Literal["historical", "current"]
    revision_of: str | None = Field(default=None, max_length=128)


def utc(value):
    return value.astimezone(UTC).isoformat() if value else None


def usable(item: EvidenceInput, as_of: datetime, mode: str):
    if item.kind == "observation" and item.observed_at and item.observed_at > as_of:
        return False
    if mode == "current":
        return True  # Publication-date restrictions belong to historical research only.
    if item.published_at and item.published_at > as_of:
        return False
    return item.available_at is not None and item.available_at <= as_of


class EvidenceStore:
    def __init__(self, store):
        self.store = store
        with store.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS research_evidence(
                    id TEXT PRIMARY KEY,owner TEXT,identity TEXT,body TEXT,
                    expires_at TEXT,created_at TEXT,UNIQUE(owner,identity));
                CREATE INDEX IF NOT EXISTS research_evidence_scope
                    ON research_evidence(owner,expires_at);
                CREATE TABLE IF NOT EXISTS research_evidence_identities(
                    owner TEXT,identity TEXT,id TEXT,expires_at TEXT,
                    PRIMARY KEY(owner,identity));
                CREATE VIRTUAL TABLE IF NOT EXISTS research_evidence_fts
                    USING fts5(id UNINDEXED,title,summary);
                CREATE TABLE IF NOT EXISTS research_hypotheses(
                    id TEXT PRIMARY KEY,owner TEXT,body TEXT,created_at TEXT);
            """)
        self.purge()

    def purge(self, now=None):
        now = now or datetime.now(UTC)
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                "SELECT id FROM research_evidence WHERE expires_at<=?", (utc(now),)
            ).fetchall()
            for (key,) in rows:
                db.execute("DELETE FROM research_evidence_fts WHERE id=?", (key,))
            db.execute("DELETE FROM research_evidence WHERE expires_at<=?", (utc(now),))

    def add(self, user, body: EvidenceInput, *, now=None):
        body = EvidenceInput.model_validate_json(body.model_dump_json())
        now = now or datetime.now(UTC)
        if body.retrieved_at > now:
            raise ValueError("Retrieval timestamp cannot be in the future")
        from quant_lab.backtests.storage import _check

        wire = body.model_dump(mode="json")
        _check(wire)
        # Retention is excluded from identity so reimport cannot silently renew it.
        identity = fingerprint(
            {k: v for k, v in wire.items() if k not in {"retention_hours", "retrieved_at"}}
        )
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT id,expires_at FROM research_evidence_identities "
                "WHERE owner=? AND identity=?",
                (user["user_id"], identity),
            ).fetchone()
            if prior:
                if prior[1] <= utc(now):
                    raise ValueError("Identical expired evidence cannot renew retention")
                if (
                    db.execute(
                        "SELECT id FROM research_evidence WHERE id=?", (prior[0],)
                    ).fetchone()
                    is None
                ):
                    raise ValueError("Removed evidence requires a new explicit source version")
                return prior[0]
            key = uuid4().hex
            db.execute(
                "INSERT INTO research_evidence VALUES(?,?,?,?,?,?)",
                (
                    key,
                    user["user_id"],
                    identity,
                    canonical(wire),
                    utc(now + timedelta(hours=body.retention_hours)),
                    utc(now),
                ),
            )
            db.execute(
                "INSERT INTO research_evidence_fts VALUES(?,?,?)", (key, body.title, body.summary)
            )
            db.execute(
                "INSERT INTO research_evidence_identities VALUES(?,?,?,?)",
                (user["user_id"], identity, key, utc(now + timedelta(hours=body.retention_hours))),
            )
        return key

    def get(self, key, user, *, as_of: datetime, mode: str):
        if as_of.tzinfo is None or as_of > datetime.now(UTC):
            raise ValueError("An aware nonfuture research cutoff is required")
        with self.store.connection() as db:
            row = db.execute(
                "SELECT owner,body,expires_at FROM research_evidence WHERE id=?", (key,)
            ).fetchone()
        return self._decode(key, row, user, as_of, mode)

    def _decode(self, key, row, user, as_of, mode):
        if not row or not self.store.allowed(row[0], user) or row[2] <= utc(datetime.now(UTC)):
            raise KeyError("Evidence unavailable")
        item = EvidenceInput.model_validate_json(row[1])
        if not usable(item, as_of, mode):
            raise KeyError("Evidence unavailable at the requested historical cutoff")
        return {
            "id": key,
            "owner": row[0],
            "payload": item.model_dump(mode="json"),
            "expires_at": row[2],
            "verification": "provided; not independently verified",
            "date_is_estimated": item.availability_basis == "estimated",
            "source_group": item.event_group or fingerprint(item.summary.casefold().split()),
            "untrusted_content": True,
        }

    def search(self, user, *, query, as_of, mode, offset=0, limit=50):
        if as_of.tzinfo is None or as_of > datetime.now(UTC):
            raise ValueError("An aware nonfuture research cutoff is required")
        if not 0 <= offset <= 10000 or not 1 <= limit <= 100 or len(query) > 500:
            raise ValueError("Bounded evidence search required")
        self.purge()
        words = query.split()
        expression = " AND ".join('"' + word.replace('"', '""') + '"' for word in words)
        with self.store.connection() as db:
            if words:
                rows = db.execute(
                    "SELECT e.id,e.owner,e.body,e.expires_at FROM research_evidence e JOIN "
                    "research_evidence_fts f ON f.id=e.id WHERE "
                    "research_evidence_fts MATCH ? AND (e.owner=? OR ?='admin') "
                    "ORDER BY e.created_at DESC LIMIT 2000",
                    (expression, user["user_id"], user["role"]),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT id,owner,body,expires_at FROM research_evidence "
                    "WHERE owner=? OR ?='admin' "
                    "ORDER BY created_at DESC LIMIT 2000",
                    (user["user_id"], user["role"]),
                ).fetchall()
        items = []
        for key, owner, body, expires in rows:
            try:
                items.append(self._decode(key, (owner, body, expires), user, as_of, mode))
            except KeyError:
                continue
        return {
            "items": items[offset : offset + limit],
            "total_within_scan_limit": len(items),
            "scan_limit": 2000,
            "mode": mode,
            "as_of": utc(as_of),
            "source_independence": "not established by count; groups may be syndicated",
        }

    def remove(self, key, user):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT owner FROM research_evidence WHERE id=?", (key,)).fetchone()
            if not row or not self.store.allowed(row[0], user):
                raise KeyError("Evidence unavailable")
            db.execute("DELETE FROM research_evidence_fts WHERE id=?", (key,))
            db.execute("DELETE FROM research_evidence WHERE id=?", (key,))

    def save_hypothesis(self, user, body: HypothesisInput):
        body = HypothesisInput.model_validate_json(body.model_dump_json())
        # A hypothesis can never declare itself statistically validated.
        if body.as_of > datetime.now(UTC):
            raise ValueError("Hypothesis research cutoff cannot be in the future")
        for key in (*body.supporting_evidence, *body.contradictory_evidence):
            self.get(key, user, as_of=body.as_of, mode=body.mode)
        key = uuid4().hex
        with self.store.connection() as db:
            if body.revision_of:
                prior = db.execute(
                    "SELECT owner FROM research_hypotheses WHERE id=?", (body.revision_of,)
                ).fetchone()
                if prior is None or not self.store.allowed(prior[0], user):
                    raise KeyError("Prior hypothesis unavailable")
            db.execute(
                "INSERT INTO research_hypotheses VALUES(?,?,?,?)",
                (key, user["user_id"], canonical(body), utc(datetime.now(UTC))),
            )
        return key

    def hypotheses(self, user):
        with self.store.connection() as db:
            rows = db.execute(
                "SELECT id,owner,body,created_at FROM research_hypotheses "
                "WHERE owner=? OR ?='admin' ORDER BY created_at DESC LIMIT 100",
                (user["user_id"], user["role"]),
            ).fetchall()
            parsed = [(r[0], r[1], HypothesisInput.model_validate_json(r[2]), r[3]) for r in rows]
            keys = sorted(
                {
                    key
                    for _, _, body, _ in parsed
                    for key in (*body.supporting_evidence, *body.contradictory_evidence)
                }
            )
            evidence = {}
            for start in range(0, len(keys), 500):
                chunk = keys[start : start + 500]
                placeholders = ",".join("?" for _ in chunk)
                evidence.update(
                    {
                        r[0]: r[1:]
                        for r in db.execute(
                            "SELECT id,owner,body,expires_at FROM research_evidence WHERE id IN ("
                            + placeholders
                            + ")",
                            chunk,
                        ).fetchall()
                    }
                )
        result, available = [], {}
        for key, owner, body, created in parsed:
            references = (*body.supporting_evidence, *body.contradictory_evidence)
            missing = []
            for reference in references:
                cache_key = (reference, body.as_of, body.mode)
                if cache_key not in available:
                    try:
                        self._decode(
                            reference, evidence.get(reference), user, body.as_of, body.mode
                        )
                        available[cache_key] = True
                    except KeyError:
                        available[cache_key] = False
                if not available[cache_key]:
                    missing.append(reference)
            result.append(
                {
                    "id": key,
                    "owner": owner,
                    "payload": body.model_dump(mode="json"),
                    "created_at": created,
                    "unavailable_evidence": sorted(set(missing)),
                    "source_status": "no_evidence_references"
                    if not references
                    else "references_unavailable"
                    if missing
                    else "references_available; not validation",
                }
            )
        return result
