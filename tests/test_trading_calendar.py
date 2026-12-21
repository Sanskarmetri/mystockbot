"""Trading-calendar, provisional-bar and staleness helper tests (pure, offline)."""
from datetime import date, datetime, timezone

from src.marketdata.trading_calendar import (
    IST,
    NSE_CLOSE,
    NSE_HOLIDAYS,
    REFRESH_TIME,
    bar_staleness,
    calendar_years,
    holiday_name,
    is_provisional_bar,
    is_trading_day,
    is_weekend,
    last_completed_session,
    previous_trading_day,
    provisional_warning,
    to_ist,
    trading_days_between,
)


def _ist(y, m, d, hh=0, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=IST)


def test_schedule_times_and_ist_conversion():
    assert REFRESH_TIME > NSE_CLOSE  # 16:15 IST refresh is after the 15:30 IST close
    dt = to_ist(datetime(2026, 12, 21, 10, 45, tzinfo=timezone.utc))
    assert (dt.hour, dt.minute) == (16, 15)  # 10:45 UTC = 16:15 IST
    assert to_ist(datetime(2026, 12, 21, 10, 45)).hour == 16  # naive assumed UTC
    assert to_ist("2026-12-21T03:45:00Z").strftime("%H:%M") == "09:15"


def test_weekend_detection():
    assert is_weekend(date(2026, 12, 19))  # Saturday
    assert is_weekend(date(2026, 12, 20))  # Sunday
    assert not is_weekend(date(2026, 12, 21))  # Monday
    assert not is_trading_day(date(2026, 12, 19), [])
    assert not is_trading_day(date(2026, 12, 20), [])
    assert is_trading_day(date(2026, 12, 21), [])


def test_nse_holiday_calendar_2026():
    assert calendar_years() == [2026]
    assert len(NSE_HOLIDAYS) == 15
    assert holiday_name(date(2026, 1, 26)) == "Republic Day"
    assert holiday_name(date(2026, 12, 25)) == "Christmas"
    assert holiday_name(date(2026, 12, 21)) is None
    assert not is_trading_day(date(2026, 12, 25))  # Friday holiday
    assert not is_trading_day(date(2026, 1, 26))
    assert is_trading_day(date(2026, 12, 24))
    # Custom holiday collections are honoured (list or mapping).
    assert not is_trading_day(date(2026, 12, 21), [date(2026, 12, 21)])
    assert not is_trading_day(date(2026, 12, 21), {date(2026, 12, 21): "Special"})
    assert holiday_name(date(2026, 12, 21), {date(2026, 12, 21): "Special"}) == "Special"
    # Other years have no built-in entries (weekdays treated as trading days).
    assert holiday_name(date(2027, 1, 1)) is None
    assert is_trading_day(date(2027, 1, 1))


def test_previous_trading_day_skips_weekends_and_holidays():
    assert previous_trading_day(date(2026, 12, 25)) == date(2026, 12, 24)  # holiday -> Thu
    assert previous_trading_day(date(2026, 12, 21)) == date(2026, 12, 18)  # Mon -> Fri
    assert previous_trading_day(date(2026, 12, 19)) == date(2026, 12, 18)  # Sat -> Fri
    assert previous_trading_day(date(2026, 12, 20)) == date(2026, 12, 18)  # Sun -> Fri
    assert previous_trading_day(date(2026, 1, 26)) == date(2026, 1, 23)    # holiday Mon -> Fri


def test_last_completed_session_before_and_after_close():
    # 15:29 IST on a trading day: today's session has not closed yet.
    assert last_completed_session(_ist(2026, 12, 21, 15, 29)) == date(2026, 12, 18)
    # Exactly at 15:30 IST the session counts as completed.
    assert last_completed_session(_ist(2026, 12, 21, 15, 30)) == date(2026, 12, 21)
    assert last_completed_session(_ist(2026, 12, 21, 16, 15)) == date(2026, 12, 21)
    # UTC input is converted to IST (10:15 UTC = 15:45 IST).
    assert last_completed_session(datetime(2026, 12, 21, 10, 15, tzinfo=timezone.utc)) == date(2026, 12, 21)
    # Holiday Friday -> previous completed session is Thursday.
    assert last_completed_session(_ist(2026, 12, 25, 16, 15)) == date(2026, 12, 24)
    # Saturday after a Friday holiday -> Thursday.
    assert last_completed_session(_ist(2026, 12, 26, 10, 0)) == date(2026, 12, 24)
    # Holiday Monday (Republic Day) -> previous Friday.
    assert last_completed_session(_ist(2026, 1, 26, 16, 15)) == date(2026, 1, 23)


def test_trading_days_between():
    # Thursday -> Monday: Friday + Monday = 2 completed sessions.
    assert trading_days_between(date(2026, 12, 17), date(2026, 12, 21)) == 2
    # Same day or reversed range -> 0.
    assert trading_days_between(date(2026, 12, 21), date(2026, 12, 21)) == 0
    assert trading_days_between(date(2026, 12, 21), date(2026, 12, 18)) == 0
    # Thu Dec 24 -> Mon Dec 28: Dec 25 holiday, weekend skipped -> only Dec 28.
    assert trading_days_between(date(2026, 12, 24), date(2026, 12, 28)) == 1


def test_provisional_bar_boundaries():
    session = datetime(2026, 12, 21, 3, 45, tzinfo=timezone.utc)  # 09:15 IST session instant
    # Fetched during the session on its own session date -> provisional.
    assert is_provisional_bar(session, _ist(2026, 12, 21, 9, 15)) is True
    assert is_provisional_bar(session, _ist(2026, 12, 21, 12, 30)) is True
    # Fetched exactly at 15:30 IST -> final (condition is strictly "before").
    assert is_provisional_bar(session, _ist(2026, 12, 21, 15, 30)) is False
    # Fetched after the close, same day or later -> final.
    assert is_provisional_bar(session, _ist(2026, 12, 21, 16, 20)) is False
    assert is_provisional_bar(session, _ist(2026, 12, 22, 9, 0)) is False
    # An older session's bar re-fetched after its own close -> final.
    prev = datetime(2026, 12, 18, 3, 45, tzinfo=timezone.utc)
    assert is_provisional_bar(prev, _ist(2026, 12, 18, 16, 0)) is False
    assert is_provisional_bar(prev, _ist(2026, 12, 21, 12, 0)) is False
    # String inputs exactly as stored ("Z" bar time, "+00:00" retrieved_at).
    assert is_provisional_bar("2026-12-21T03:45:00Z", "2026-12-21T07:00:00+00:00") is True
    assert is_provisional_bar("2026-12-21T03:45:00Z", "2026-12-21T10:30:00+00:00") is False
    # Missing / unparseable fetch times are never claimed as provisional.
    assert is_provisional_bar(session, None) is False
    assert is_provisional_bar(session, "") is False
    assert is_provisional_bar(session, "not-a-time") is False


def test_provisional_warning_text():
    w = provisional_warning("2026-12-21T03:45:00Z", "2026-12-21T07:00:00+00:00")
    assert w.startswith("PROVISIONAL BAR:")
    assert "2026-12-21" in w
    assert "12:30 IST" in w  # fetch time shown in IST
    assert "15:30 IST" in w
    assert "may be revised" in w


def test_bar_staleness_flag():
    # Latest bar from the last completed session -> not stale.
    st = bar_staleness(_ist(2026, 12, 21, 9, 15), _ist(2026, 12, 21, 16, 15))
    assert st == {
        "latest_session": "2026-12-21",
        "last_completed_session": "2026-12-21",
        "trading_days_behind": 0,
        "stale_vs_trading_day": False,
    }
    # Friday bar, Monday post-close: one completed trading day behind -> stale.
    st = bar_staleness("2026-12-18T03:45:00Z", _ist(2026, 12, 21, 16, 15))
    assert st["trading_days_behind"] == 1 and st["stale_vs_trading_day"] is True
    # Monday pre-close still treats Friday as the last completed session -> current.
    st = bar_staleness("2026-12-18T03:45:00Z", _ist(2026, 12, 21, 10, 0))
    assert st["trading_days_behind"] == 0 and st["stale_vs_trading_day"] is False
    # Thursday bar, Monday post-close: Friday + Monday missed -> 2 behind.
    st = bar_staleness("2026-12-17T03:45:00Z", _ist(2026, 12, 21, 16, 15))
    assert st["trading_days_behind"] == 2 and st["stale_vs_trading_day"] is True
    # Friday holiday is not a session: Thursday bar is current on Friday 16:15...
    st = bar_staleness("2026-12-24T03:45:00Z", _ist(2026, 12, 25, 16, 15))
    assert st["last_completed_session"] == "2026-12-24"
    assert st["trading_days_behind"] == 0 and st["stale_vs_trading_day"] is False
    # ...and is 1 behind on Monday 28th after the close.
    st = bar_staleness("2026-12-24T03:45:00Z", _ist(2026, 12, 28, 16, 15))
    assert st["last_completed_session"] == "2026-12-28"
    assert st["trading_days_behind"] == 1 and st["stale_vs_trading_day"] is True
