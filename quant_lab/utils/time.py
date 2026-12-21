"""Absolute instants without changing stored observation timestamps or local calendars."""

from datetime import UTC, datetime


def utc_instant(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("An aware timestamp is required")
    # Python compares/subtracts equal ZoneInfo objects in wall time, ignoring fold/DST.
    return value.astimezone(UTC)


def elapsed_seconds(later: datetime, earlier: datetime) -> float:
    return (utc_instant(later) - utc_instant(earlier)).total_seconds()
