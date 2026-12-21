"""NSE trading calendar, staleness and provisional-bar metadata.

Pure functions over dates/timestamps — no network, no DB, no signal logic.
India Standard Time (IST) is UTC+05:30 year-round (no DST), so a fixed
offset is exact.

Definitions used across the refresh job, API status and engine warnings:

- **Trading day**: Monday–Friday that is not an NSE full-day trading holiday.
- **Last completed session**: the most recent trading day whose 15:30 IST
  regular-session close has already passed.
- **Provisional bar**: a bar whose stored ``retrieved_at`` (fetch time) is
  before 15:30 IST on its *own* session date. It was captured mid-session
  and may be revised; re-fetching after the close overwrites it (the storage
  layer upserts the 2 most recent sessions per symbol).
- **Stale vs trading day**: the latest stored bar's session is at least one
  completed NSE trading day behind the last completed session ("older than
  1 trading day" = a post-close refresh has been missed).
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30), name="IST")
NSE_CLOSE = time(15, 30)      # regular session close, 3:30 PM IST
REFRESH_TIME = time(16, 15)   # scheduled EOD refresh, 4:15 PM IST

# NSE equity full-day trading holidays for 2026 (15 weekdays), per NSE
# circular NSE/CMTR/71775 (calendar year 2026; cross-checked 2026-12-21
# against published NSE holiday calendars). Weekends are handled separately.
# Special sessions (e.g. Muhurat trading on Sunday 2026-11-08) are not
# regular EOD sessions and are intentionally absent. Add each new year's
# official list here when NSE publishes it; years without a list are treated
# as having no weekday holidays (callers log a note).
NSE_HOLIDAYS: dict[date, str] = {
    date(2026, 1, 26): "Republic Day",
    date(2026, 3, 3): "Holi",
    date(2026, 3, 26): "Shri Ram Navami",
    date(2026, 3, 31): "Shri Mahavir Jayanti",
    date(2026, 4, 3): "Good Friday",
    date(2026, 4, 14): "Dr. Babasaheb Ambedkar Jayanti",
    date(2026, 5, 1): "Maharashtra Day",
    date(2026, 5, 28): "Bakri Id",
    date(2026, 6, 26): "Muharram",
    date(2026, 9, 14): "Ganesh Chaturthi",
    date(2026, 10, 2): "Mahatma Gandhi Jayanti",
    date(2026, 10, 20): "Dussehra",
    date(2026, 11, 10): "Diwali-Balipratipada",
    date(2026, 11, 24): "Guru Nanak Jayanti",
    date(2026, 12, 25): "Christmas",
}

HolidaySpec = Mapping[date, str] | Iterable[date] | None


def to_ist(value: datetime | str) -> datetime:
    """Coerce a datetime/ISO string to IST; naive values are assumed UTC."""
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST)


_as_ist = to_ist


def _holiday_map(holidays: HolidaySpec) -> Mapping[date, str]:
    if holidays is None:
        return NSE_HOLIDAYS
    if isinstance(holidays, Mapping):
        return holidays
    return {d: "holiday" for d in holidays}


def calendar_years() -> list[int]:
    """Years covered by the built-in NSE holiday list."""
    return sorted({d.year for d in NSE_HOLIDAYS})


def is_weekend(day: date) -> bool:
    return day.weekday() >= 5  # Saturday=5, Sunday=6


def holiday_name(day: date, holidays: HolidaySpec = None) -> str | None:
    """NSE holiday description for a date, or None if not a listed holiday."""
    return _holiday_map(holidays).get(day)


def is_trading_day(day: date, holidays: HolidaySpec = None) -> bool:
    """True for Mon–Fri excluding NSE full-day trading holidays."""
    return not is_weekend(day) and day not in _holiday_map(holidays)


def previous_trading_day(day: date, holidays: HolidaySpec = None) -> date:
    """Closest trading day strictly before `day`."""
    cur = day - timedelta(days=1)
    while not is_trading_day(cur, holidays):
        cur -= timedelta(days=1)
    return cur


def last_completed_session(now: datetime | str, holidays: HolidaySpec = None) -> date:
    """Most recent trading day whose 15:30 IST close has passed at `now`."""
    now_ist = _as_ist(now)
    today = now_ist.date()
    if is_trading_day(today, holidays) and now_ist.time() >= NSE_CLOSE:
        return today
    return previous_trading_day(today, holidays)


def trading_days_between(
    start_exclusive: date, end_inclusive: date, holidays: HolidaySpec = None
) -> int:
    """Count NSE trading days in (start_exclusive, end_inclusive]; 0 if reversed."""
    if end_inclusive <= start_exclusive:
        return 0
    count = 0
    cur = start_exclusive + timedelta(days=1)
    while cur <= end_inclusive:
        if is_trading_day(cur, holidays):
            count += 1
        cur += timedelta(days=1)
    return count


def is_provisional_bar(
    session_ts: datetime | str,
    retrieved_at: datetime | str | None,
    close_time: time = NSE_CLOSE,
) -> bool:
    """True when the bar was fetched before `close_time` IST on its session date.

    `session_ts` is the bar's exchange session instant (stored as UTC);
    `retrieved_at` is when the bar was saved. Missing/unparseable fetch
    times are never claimed as provisional (returns False).
    """
    if not retrieved_at:
        return False
    try:
        session = _as_ist(session_ts)
        fetched = _as_ist(retrieved_at)
    except (TypeError, ValueError):
        return False
    cutoff = datetime.combine(session.date(), close_time, tzinfo=IST)
    return fetched < cutoff


def provisional_warning(session_ts: datetime | str, retrieved_at: datetime | str) -> str:
    """Human-readable annotation for a provisional bar (warnings only)."""
    session = _as_ist(session_ts)
    fetched = _as_ist(retrieved_at)
    close_txt = NSE_CLOSE.strftime("%H:%M")
    return (
        f"PROVISIONAL BAR: latest bar {session.date().isoformat()} was fetched at "
        f"{fetched.strftime('%Y-%m-%d %H:%M')} IST, before the {close_txt} IST NSE "
        f"close on its own session date — a pre-close snapshot that may be revised; "
        f"re-fetch after the close to confirm."
    )


def bar_staleness(
    latest_ts: datetime | str,
    now: datetime | str,
    holidays: HolidaySpec = None,
) -> dict[str, Any]:
    """Compare a latest bar's session against the last completed NSE session.

    Returns latest_session, last_completed_session (ISO dates), how many
    completed trading days behind (0 = current) and the staleness flag
    (`trading_days_behind >= 1`).
    """
    latest_session = _as_ist(latest_ts).date()
    last_completed = last_completed_session(now, holidays)
    behind = trading_days_between(latest_session, last_completed, holidays)
    return {
        "latest_session": latest_session.isoformat(),
        "last_completed_session": last_completed.isoformat(),
        "trading_days_behind": behind,
        "stale_vs_trading_day": behind >= 1,
    }
