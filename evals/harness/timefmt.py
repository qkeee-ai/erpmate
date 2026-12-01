"""Render UTC datetimes for humans. Machine artefacts stay UTC ISO-8601; call these only at the presentation edge."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), "IST")
_FMT = "%Y-%m-%d %H:%M:%S"


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def to_ist(dt_utc: datetime) -> str:
    """'2026-12-01 15:37:47 IST'. A naive datetime is taken as UTC."""
    return _utc(dt_utc).astimezone(IST).strftime(_FMT) + " IST"


def dual(dt_utc: datetime) -> str:
    """'2026-12-01 10:07:47 UTC / 2026-12-01 15:37:47 IST'."""
    return _utc(dt_utc).strftime(_FMT) + " UTC / " + to_ist(dt_utc)
