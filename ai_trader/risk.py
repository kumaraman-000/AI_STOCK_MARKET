from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


# Windows installations can omit the IANA timezone database. India has no DST,
# so the fixed IST offset is an accurate, dependency-free fallback.
try:
    INDIA = ZoneInfo("Asia/Kolkata")
except ZoneInfoNotFoundError:
    INDIA = timezone(timedelta(hours=5, minutes=30), name="IST")
MARKET_OPEN = time(9, 15)
# Stop accepting new automated entries before the closing auction / end-of-day
# operational window. Exchange holidays must still be handled by the broker.
LAST_AUTOMATED_ENTRY = time(15, 20)


def is_regular_market_entry_window(now: datetime | None = None) -> bool:
    """Return whether a new NSE/NFO intraday order may be submitted.

    This intentionally fails closed outside weekday trading hours. It cannot
    know ad-hoc exchange holidays, so the broker's final RMS checks remain
    authoritative.
    """
    current = now.astimezone(INDIA) if now else datetime.now(INDIA)
    return current.weekday() < 5 and MARKET_OPEN <= current.time() <= LAST_AUTOMATED_ENTRY
