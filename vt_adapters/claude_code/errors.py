"""Claude Code's API-error lines, as vt-event/1 metadata: the error kind and when a usage limit resets. Moved here from
``vibetracks/activity/derive.py`` (``ERROR_KINDS`` and ``parse_reset``; PEP 0011 §9). The card's own text is read to
find the reset time and is never emitted (PEP 0011 §2.3, "Metadata only")."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # pragma: no cover - Python < 3.9
    ZoneInfo = None  # type: ignore[assignment]
    ZoneInfoNotFoundError = Exception  # type: ignore[assignment,misc]

#: Claude Code's ``error`` value on an ``isApiErrorMessage`` line -> vt-event/1's ``error.kind``.
KINDS = {"rate_limit": "rate_limit", "authentication_failed": "auth", "server_error": "overloaded",
         "overloaded": "overloaded", "invalid_request": "invalid_request"}


def error_kind(native: object) -> str:
    return KINDS.get(native, "other") if isinstance(native, str) else "other"


_RESET = re.compile(
    r"resets\s+(?:(?P<mon>[A-Z][a-z]{2})[a-z]*\.?\s+(?P<day>\d{1,2}),?\s+)?(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*"
    r"(?P<ampm>am|pm)\s*(?:\((?P<tz>[A-Za-z_]+/[A-Za-z_/]+)\))?", re.I)
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_reset(text: str, at: float) -> float | None:
    """The reset time a usage-limit card names, as epoch seconds, or None when it names none.

    ``"... resets 5:20pm (America/Vancouver)"`` is the next 17:20 in that zone at or after ``at`` (the card's own
    timestamp); ``"... resets Oct 11, 9pm (America/Vancouver)"`` is that date, in the card's year (the next year when
    that date already passed by more than a day). Same rule as derive.parse_reset, which returned ISO text.
    """

    match = _RESET.search(text or "")
    if not match:
        return None
    zone = None
    if match.group("tz") and ZoneInfo is not None:
        try:
            zone = ZoneInfo(match.group("tz"))
        except (ZoneInfoNotFoundError, ValueError):
            zone = None
    base = datetime.fromtimestamp(at, zone) if zone else datetime.fromtimestamp(at, timezone.utc).astimezone()
    hour = int(match.group("h")) % 12 + (12 if match.group("ampm").lower() == "pm" else 0)
    minute = int(match.group("m") or 0)
    if match.group("mon"):
        month = _MONTHS.get(match.group("mon").lower()[:3])
        if month is None:
            return None
        try:
            when = base.replace(month=month, day=int(match.group("day")), hour=hour, minute=minute, second=0, microsecond=0)
        except ValueError:
            return None
        if when < base - timedelta(days=1):
            when = when.replace(year=when.year + 1)
    else:
        when = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if when < base:
            when += timedelta(days=1)
    return when.timestamp()
