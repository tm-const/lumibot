"""Provider-neutral point-in-time history, immutable snapshots and explicit retention."""

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal, Protocol

from pydantic import AwareDatetime, Field, model_validator

from quant_lab.data.models import OptionContract, Record
from quant_lab.data.storage.local import MarketStore
from quant_lab.execution.domain import canonical, fingerprint
from quant_lab.utils.time import elapsed_seconds, utc_instant

FIELDS = {
    "bar": {"open", "high", "low", "close", "volume"},
    "quote": {"bid", "ask", "bid_size", "ask_size", "volume", "open_interest"},
    "iv": {"value", "delta", "gamma", "theta", "vega", "rho"},
    "rate": {"value"},
    "dividend": {"amount"},
    "split": {"ratio"},
    "membership": {"listed"},
    "settlement": {"spot"},
    "assignment": {"spot", "contracts"},
    "exercise": {"spot", "contracts"},
}
REQUIRED = {key: value for key, value in FIELDS.items()}
REQUIRED = {**REQUIRED, "quote": {"bid", "ask", "bid_size", "ask_size"}, "iv": {"value"}}


class HistoricalInstrument(Record):
    symbol: str = Field(min_length=1)
    asset_class: Literal["equity", "option"]
    underlying: str
    available_at: AwareDatetime
    sector: str | None = None
    contract: OptionContract | None = None
    expires_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def identity(self):
        if self.asset_class == "option":
            if (
                self.contract is None
                or self.expires_at is None
                or self.contract.symbol != self.symbol
                or self.contract.underlying != self.underlying
                or self.contract.expiration != self.expires_at.date()
                or utc_instant(self.contract.provenance.received_at)
                > utc_instant(self.available_at)
                or (
                    self.contract.provenance.event_time is not None
                    and utc_instant(self.contract.provenance.event_time)
                    > utc_instant(self.available_at)
                )
                or (
                    self.contract.metadata.open_interest_date is not None
                    and self.contract.metadata.open_interest_date > self.available_at.date()
                )
            ):
                raise ValueError("Option requires co-identified dated contract and expiry instant")
        elif (
            self.contract is not None
            or self.expires_at is not None
            or self.symbol != self.underlying
        ):
            raise ValueError("Equity instrument identity mismatch")
        return self

    @property
    def multiplier(self):
        return self.contract.metadata.multiplier if self.contract else 1.0


class HistoricalEvent(Record):
    kind: Literal[
        "bar",
        "quote",
        "iv",
        "rate",
        "dividend",
        "split",
        "membership",
        "settlement",
        "assignment",
        "exercise",
    ]
    symbol: str = Field(min_length=1)
    event_time: AwareDatetime
    available_at: AwareDatetime
    source: str = Field(min_length=1)
    nature: Literal["observed", "synthetic", "model"]
    values: dict[str, float]
    bar_interval_seconds: float | None = Field(default=None, gt=0)
    volume_date: date | None = None
    open_interest_date: date | None = None
    # Bars are timestamped at interval END, never at an unfinished interval's open.
    convention: str = "raw_prices; bar_end_time; iv_fraction; theta_day; vega_rho_per_pct"

    @model_validator(mode="after")
    def validate_event(self):
        if utc_instant(self.available_at) < utc_instant(self.event_time):
            raise ValueError("Availability must not precede the completed event")
        if not REQUIRED[self.kind] <= self.values.keys() <= FIELDS[self.kind]:
            raise ValueError("Missing or unknown history fields")
        v = self.values
        if (self.kind == "bar") != (self.bar_interval_seconds is not None):
            raise ValueError("Only completed bars require an explicit interval in seconds")
        if any(
            day is not None and day > self.event_time.date()
            for day in (self.volume_date, self.open_interest_date)
        ):
            raise ValueError("Liquidity measurement date is in the future")
        if self.kind == "bar" and not (
            0 < v["low"] <= min(v["open"], v["close"]) <= max(v["open"], v["close"]) <= v["high"]
            and v["volume"] >= 0
        ):
            raise ValueError("Invalid raw OHLCV")
        if self.kind == "quote" and not (
            0 <= v["bid"] <= v["ask"]
            and min(v["bid_size"], v["ask_size"]) >= 0
            and all(v.get(k, 0) >= 0 for k in ("volume", "open_interest"))
        ):
            raise ValueError("Invalid quote")
        if self.kind == "split" and v["ratio"] <= 0:
            raise ValueError("Positive split ratio required")
        if (
            self.kind in {"iv", "dividend", "settlement"}
            and v[{"iv": "value", "dividend": "amount", "settlement": "spot"}[self.kind]] < 0
        ):
            raise ValueError("Negative value")
        if self.kind == "membership" and v["listed"] not in {0, 1}:
            raise ValueError("Membership must be 0 or 1")
        if self.kind in {"assignment", "exercise"}:
            if v["spot"] < 0 or v["contracts"] <= 0 or not v["contracts"].is_integer():
                raise ValueError("Assignment/exercise requires spot and whole positive contracts")
        return self


class HistoricalDataset(Record):
    schema_version: Literal[1] = 1
    provider: str = Field(min_length=1)
    license_label: str = Field(min_length=1)
    data_export_policy: Literal["local_only", "synthetic_fixture", "licensed_derived"] = (
        "local_only"
    )
    instruments: tuple[HistoricalInstrument, ...]
    events: tuple[HistoricalEvent, ...]
    universe_policy: Literal["point_in_time_membership", "fixed_research_universe"]
    created_at: AwareDatetime
    code_version: str = Field(min_length=1)

    @model_validator(mode="after")
    def consistency(self):
        if self.data_export_policy == "synthetic_fixture" and any(
            e.nature != "synthetic" for e in self.events
        ):
            raise ValueError("Synthetic export policy cannot label observed/model data")
        symbols = {i.symbol for i in self.instruments}
        if len(symbols) != len(self.instruments):
            raise ValueError("Duplicate historical instrument")
        keys = [
            (
                e.kind,
                e.symbol,
                utc_instant(e.event_time),
                utc_instant(e.available_at),
                e.bar_interval_seconds,
            )
            for e in self.events
        ]
        if len(set(keys)) != len(keys):
            raise ValueError("Ambiguous history revisions")
        if any(e.symbol not in symbols and e.kind != "rate" for e in self.events):
            raise ValueError("Undeclared history symbol")
        created = utc_instant(self.created_at)
        if any(utc_instant(e.available_at) > created for e in self.events) or any(
            utc_instant(i.available_at) > created for i in self.instruments
        ):
            raise ValueError("Dataset contains observations after snapshot creation")
        return self

    @property
    def dataset_id(self):
        return fingerprint(self)

    def view(self, as_of: datetime, *, start: datetime | None = None):
        as_of = utc_instant(as_of)
        start = utc_instant(start) if start is not None else None
        if as_of.tzinfo is None or (start is not None and (start.tzinfo is None or start > as_of)):
            raise ValueError("Aware ordered history cutoffs required")
        # Revisions are resolved by knowledge time, not today's corrected history.
        latest = {}
        known = {i.symbol: i for i in self.instruments if i.available_at <= as_of}
        for event in self.events:
            if event.available_at <= as_of and event.event_time <= as_of:
                if event.kind != "rate" and event.symbol not in known:
                    continue
                key = (
                    event.kind,
                    event.symbol,
                    utc_instant(event.event_time),
                    event.bar_interval_seconds,
                )
                if key not in latest or utc_instant(latest[key].available_at) < utc_instant(
                    event.available_at
                ):
                    latest[key] = event
        events = sorted(
            latest.values(), key=lambda e: (utc_instant(e.event_time), e.kind, e.symbol)
        )
        # Membership before start is retained for correct delisting decisions.
        return HistoricalView(
            as_of=as_of,
            dataset_id=self.dataset_id,
            instruments=tuple(known.values()),
            events=tuple(
                e
                for e in events
                if start is None or e.event_time >= start or e.kind == "membership"
            ),
            universe_policy=self.universe_policy,
        ).model_copy(deep=True)


class HistoricalView(Record):
    as_of: AwareDatetime
    dataset_id: str
    instruments: tuple[HistoricalInstrument, ...]
    events: tuple[HistoricalEvent, ...]
    universe_policy: str

    @model_validator(mode="after")
    def point_in_time(self):
        cutoff = utc_instant(self.as_of)
        if any(
            utc_instant(e.event_time) > cutoff or utc_instant(e.available_at) > cutoff
            for e in self.events
        ):
            raise ValueError("Future/unavailable events cannot enter a historical view")
        if any(utc_instant(i.available_at) > cutoff for i in self.instruments):
            raise ValueError("Future instrument metadata cannot enter a historical view")
        return self

    def series(self, kind: str, symbol: str, *, bar_interval_seconds: float | None = None):
        return tuple(
            e
            for e in self.events
            if e.kind == kind
            and e.symbol == symbol
            and (bar_interval_seconds is None or e.bar_interval_seconds == bar_interval_seconds)
        )

    def latest(self, kind: str, symbol: str, *, max_age_seconds: float | None = None):
        rows = self.series(kind, symbol)
        row = rows[-1] if rows else None
        if row is not None and max_age_seconds is not None:
            if elapsed_seconds(self.as_of, row.event_time) > max_age_seconds:
                return None
        return row

    def option_chain(self, underlying: str):
        from quant_lab.data.models import (
            AssetClass,
            Greeks,
            OptionChain,
            OptionObservation,
            OptionQuote,
            Provenance,
            UnderlyingPrice,
        )

        def stamp(event, asset_class):
            return Provenance(
                source=event.source,
                feed="provided_history",
                asset_class=asset_class,
                event_time=event.event_time,
                received_at=event.available_at,
                nature=("historical", "synthetic")
                if event.nature != "observed"
                else ("historical",),
            )

        rows = []
        for instrument in self.instruments:
            if instrument.underlying != underlying or instrument.contract is None:
                continue
            quote = self.latest("quote", instrument.symbol)
            analytics = self.latest("iv", instrument.symbol)
            v = quote.values if quote else {}
            metadata = type(instrument.contract.metadata).model_validate(
                {
                    **instrument.contract.metadata.model_dump(),
                    "open_interest": v.get("open_interest"),
                    "open_interest_date": quote.open_interest_date if quote else None,
                }
            )
            rows.append(
                OptionObservation(
                    contract=instrument.contract.model_copy(update={"metadata": metadata}),
                    quote=OptionQuote(
                        symbol=instrument.symbol,
                        bid=v["bid"],
                        ask=v["ask"],
                        bid_size=v["bid_size"],
                        ask_size=v["ask_size"],
                        provenance=stamp(quote, AssetClass.OPTION),
                    )
                    if quote
                    else None,
                    greeks=Greeks(
                        **{
                            k: analytics.values.get(k)
                            for k in ("delta", "gamma", "theta", "vega", "rho")
                        }
                    )
                    if analytics
                    else None,
                    implied_volatility=analytics.values["value"] if analytics else None,
                    analytics_time=analytics.event_time if analytics else None,
                    volume=v.get("volume"),
                    volume_date=quote.volume_date if quote else None,
                )
            )
        root = self.latest("quote", underlying)
        provenance = Provenance(
            source="historical_snapshot",
            feed="provided_history",
            asset_class=AssetClass.OPTION,
            event_time=self.as_of,
            received_at=self.as_of,
            nature=("historical",),
        )
        return OptionChain(
            underlying=underlying,
            observations=tuple(rows),
            provenance=provenance,
            underlying_price=UnderlyingPrice(
                symbol=underlying,
                price=(root.values["bid"] + root.values["ask"]) / 2,
                price_type="midpoint",
                provenance=stamp(root, AssetClass.EQUITY),
            )
            if root
            else None,
        )

    def eligible(self, symbol: str):
        if not any(i.symbol == symbol for i in self.instruments):
            return False
        if self.universe_policy == "fixed_research_universe":
            return True
        membership = self.latest("membership", symbol)
        return membership is not None and membership.values["listed"] == 1


class HistoricalProvider(Protocol):
    def load(
        self, start: datetime, end: datetime, symbols: tuple[str, ...]
    ) -> HistoricalDataset: ...


class LocalHistoricalProvider:
    """No automatic network/download; adapters preserve observed availability."""

    def __init__(self, dataset: HistoricalDataset):
        self.dataset = HistoricalDataset.model_validate_json(dataset.model_dump_json())

    @classmethod
    def from_json(cls, path: Path):
        return cls(HistoricalDataset.model_validate_json(path.read_text()))

    def load(self, start: datetime, end: datetime, symbols: tuple[str, ...]):
        if start.tzinfo is None or end.tzinfo is None or start >= end or not symbols:
            raise ValueError("Require aware range and explicit universe")
        unknown = set(symbols) - {i.symbol for i in self.dataset.instruments}
        if unknown:
            raise ValueError("Requested historical instruments unavailable")
        # Preserve all earlier records for feature warmup/membership; caller view enforces start.
        return self.dataset.model_copy(
            update={
                "instruments": tuple(i for i in self.dataset.instruments if i.symbol in symbols),
                "events": tuple(
                    e
                    for e in self.dataset.events
                    if (e.symbol in symbols or e.kind == "rate") and e.event_time <= end
                ),
            }
        )


class HistoricalCache:
    """Uses the existing DuckDB storage owner; immutable IDs and explicit TTL."""

    def __init__(self, store: MarketStore):
        self.db = store.connection
        self.db.execute("""CREATE TABLE IF NOT EXISTS historical_snapshots
            (dataset_id VARCHAR PRIMARY KEY, expires_at TIMESTAMPTZ, payload VARCHAR)""")

    def put(self, dataset: HistoricalDataset, *, now: datetime, retention: timedelta):
        dataset = HistoricalDataset.model_validate_json(dataset.model_dump_json())
        if now.tzinfo is None or retention.total_seconds() <= 0 or dataset.created_at > now:
            raise ValueError("Explicit licensed retention and nonfuture snapshot required")
        self.db.execute(
            "INSERT INTO historical_snapshots VALUES (?,?,?) ON CONFLICT DO NOTHING",
            [dataset.dataset_id, now + retention, canonical(dataset)],
        )
        return dataset.dataset_id

    def get(self, dataset_id: str, *, now: datetime):
        if now.tzinfo is None:
            raise ValueError("Aware time required")
        row = self.db.execute(
            "SELECT payload FROM historical_snapshots WHERE dataset_id=? AND expires_at>?",
            [dataset_id, now],
        ).fetchone()
        return HistoricalDataset.model_validate_json(row[0]) if row else None

    def purge_expired(self, now: datetime):
        if now.tzinfo is None:
            raise ValueError("Aware time required")
        self.db.execute("DELETE FROM historical_snapshots WHERE expires_at<=?", [now])
