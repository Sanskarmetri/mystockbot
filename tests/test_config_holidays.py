"""Configurable NSE holidays via refresh.extra_holidays (offline, tmp DB)."""
import logging
from datetime import date, datetime, timedelta

import pytest
import yaml

from src import refresh, storage
from src.config import load_config
from src.marketdata.base import ProviderResult
from src.marketdata.trading_calendar import (
    IST,
    NSE_HOLIDAYS,
    bar_staleness,
    calendar_years,
    holiday_name,
    holidays_from_config,
    is_trading_day,
    last_completed_session,
    merge_holidays,
    parse_extra_holidays,
)
from src.validation import PriceBar

ROOT_HOLIDAYS = NSE_HOLIDAYS
QUIET = logging.getLogger("mystockbot.tests.config_holidays")


def _cfg(extra, symbols=("INFY",)):
    return {
        "data": {"provider": "yahoo", "default_source": "yahoo",
                 "default_frequency": "1d", "lookback_days": 180},
        "storage": {"sqlite_path": "data/mystockbot.db"},
        "refresh": {"spacing_seconds": 0, "max_attempts": 1, "backoff_seconds": 0,
                    "extra_holidays": extra},
        "watchlist": [{"symbol": s, "exchange": "NSE"} for s in symbols],
    }


class FakeProvider:
    name = "yahoo"

    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def get_history(self, symbol, exchange="NSE", frequency="1d", lookback_days=90):
        self.calls.append(symbol)
        return self.responses[symbol]


def _bars(symbol, end_day, n=2, source="yahoo"):
    end = datetime.fromisoformat(f"{end_day}T03:45:00+00:00")
    out = []
    for i in range(n):
        ts = end - timedelta(days=n - 1 - i)
        px = 100.0 + i
        out.append(PriceBar(symbol=symbol, exchange="NSE", timestamp=ts,
                            open=px, high=px + 1, low=px - 0.5, close=px + 0.5,
                            volume=1000, source=source, frequency="1d"))
    return out


def test_shipped_config_extra_holidays_is_empty():
    cfg = load_config()
    assert cfg["refresh"]["extra_holidays"] == []
    assert holidays_from_config(cfg) == ROOT_HOLIDAYS


def test_parse_extra_holidays_accepts_valid_and_empty():
    assert parse_extra_holidays(None) == {}
    assert parse_extra_holidays([]) == {}
    parsed = parse_extra_holidays([
        {"date": "2026-07-15", "name": "Test Holiday"},
        {"date": "2027-01-04", "name": " Another Test "},
    ])
    assert parsed == {date(2026, 7, 15): "Test Holiday",
                      date(2027, 1, 4): "Another Test"}


@pytest.mark.parametrize("bad", [
    "not-a-list",
    {"date": "2026-07-15", "name": "mapping not list"},
    [123],
    [{"name": "missing date"}],
    [{"date": "2026-07-15"}],
    [{"date": "2026-07-15", "name": "   "}],
    [{"date": "15-07-2026", "name": "wrong format"}],
    [{"date": "2026/07/15", "name": "wrong format"}],
    [{"date": "2027-02-30", "name": "not a real date"}],
    [{"date": "2026-07-15", "name": "extra", "bogus": 1}],
    [{"date": "2026-07-15", "name": "A"}, {"date": "2026-07-15", "name": "B"}],
    [{"date": "2026-12-25", "name": "duplicate built-in"}],
])
def test_parse_extra_holidays_rejects_bad_entries(bad):
    with pytest.raises(ValueError) as e:
        parse_extra_holidays(bad)
    assert "extra_holidays" in str(e.value)


def test_load_config_rejects_bad_extra_holidays(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text(yaml.safe_dump(_cfg([{"date": "bad-date", "name": "X"}])), encoding="utf-8")
    with pytest.raises(ValueError) as e:
        load_config(p)
    assert "extra_holidays" in str(e.value) and "YYYY-MM-DD" in str(e.value)


def test_merge_with_built_ins_and_year_coverage():
    extra = {"2026-07-15": "Test Holiday", "2027-01-04": "Configured 2027"}
    parsed = parse_extra_holidays(
        [{"date": d, "name": n} for d, n in extra.items()]
    )
    merged = merge_holidays(parsed)
    assert merged[date(2026, 12, 25)] == "Christmas"  # built-in retained
    assert merged[date(2026, 7, 15)] == "Test Holiday"
    assert holiday_name(date(2026, 7, 15), merged) == "Test Holiday"
    assert not is_trading_day(date(2026, 7, 15), merged)
    assert is_trading_day(date(2026, 7, 14), merged)
    assert is_trading_day(date(2026, 7, 16), merged)
    assert calendar_years(merged) == [2026, 2027]
    assert calendar_years() == [2026]  # default built-ins untouched
    with pytest.raises(ValueError):
        merge_holidays({date(2026, 12, 25): "Conflict"})


def test_last_completed_session_and_staleness_use_configured_holiday(tmp_path):
    cfg = _cfg([{"date": "2026-07-17", "name": "Test Friday Holiday"}])
    holidays = holidays_from_config(cfg)
    # Friday 17 Jul 2026 is configured closed -> Thursday 16 Jul is last completed.
    now = datetime(2026, 7, 17, 16, 15, tzinfo=IST)
    assert last_completed_session(now, holidays) == date(2026, 7, 16)
    st = bar_staleness("2026-07-16T03:45:00Z", now, holidays)
    assert st["latest_session"] == "2026-07-16"
    assert st["last_completed_session"] == "2026-07-16"
    assert st["trading_days_behind"] == 0 and st["stale_vs_trading_day"] is False
    # Monday 20 Jul post-close: configured Friday holiday + Monday completed = 1 behind.
    st2 = bar_staleness("2026-07-16T03:45:00Z", datetime(2026, 7, 20, 16, 15, tzinfo=IST), holidays)
    assert st2["trading_days_behind"] == 1 and st2["stale_vs_trading_day"] is True


def test_refresh_skips_configured_holiday_but_not_adjacent_days(tmp_path):
    extra = [{"date": "2026-07-15", "name": "Test Holiday"}]
    db = tmp_path / "m.db"
    prov = FakeProvider({"INFY": ProviderResult(bars=_bars("INFY", "2026-07-15"), source="yahoo")})
    rep = refresh.run_refresh(
        _cfg(extra), db, now=datetime(2026, 7, 15, 16, 15, tzinfo=IST),
        provider=prov, sleep=[].append, log=QUIET,
    )
    assert rep["status"] == "skipped" and rep["skip_reason"] == "nse_holiday"
    assert rep["skip_detail"] == "Test Holiday"
    assert prov.calls == [] and not db.exists()
    assert rep["last_completed_session"] == "2026-07-14"

    # Both adjacent weekdays run normally.
    for day in ("2026-07-14", "2026-07-16"):
        prov_day = FakeProvider({"INFY": ProviderResult(bars=_bars("INFY", day), source="yahoo")})
        rep_day = refresh.run_refresh(
            _cfg(extra), tmp_path / f"{day}.db",
            now=datetime.fromisoformat(f"{day}T16:15:00+05:30"),
            provider=prov_day, sleep=[].append, log=QUIET,
        )
        assert rep_day["status"] == "ok" and prov_day.calls == ["INFY"]


def test_configured_holiday_year_suppresses_unknown_year_warning(tmp_path):
    extra = [{"date": "2027-01-04", "name": "Test 2027 Holiday"}]
    # Configured holiday is skipped, no unknown-year warning.
    prov = FakeProvider({"INFY": ProviderResult(bars=_bars("INFY", "2027-01-04"), source="yahoo")})
    rep = refresh.run_refresh(
        _cfg(extra), tmp_path / "skip.db",
        now=datetime(2027, 1, 4, 16, 15, tzinfo=IST),
        provider=prov, sleep=[].append, log=QUIET,
    )
    assert rep["status"] == "skipped" and rep["skip_reason"] == "nse_holiday"
    assert not any("no NSE holiday calendar loaded" in w for w in rep["warnings"])

    # A normal day in 2027 with configured holidays loaded: runs, no warning.
    prov2 = FakeProvider({"INFY": ProviderResult(bars=_bars("INFY", "2027-01-05"), source="yahoo")})
    rep2 = refresh.run_refresh(
        _cfg(extra), tmp_path / "run.db",
        now=datetime(2027, 1, 5, 16, 15, tzinfo=IST),
        provider=prov2, sleep=[].append, log=QUIET,
    )
    assert rep2["status"] == "ok"
    assert not any("no NSE holiday calendar loaded" in w for w in rep2["warnings"])

    # A year with neither built-in nor configured holidays still warns.
    prov3 = FakeProvider({"INFY": ProviderResult(bars=_bars("INFY", "2028-01-04"), source="yahoo")})
    rep3 = refresh.run_refresh(
        _cfg(extra), tmp_path / "warn.db",
        now=datetime(2028, 1, 4, 16, 15, tzinfo=IST),
        provider=prov3, sleep=[].append, log=QUIET,
    )
    assert rep3["status"] == "ok"
    assert any("no NSE holiday calendar loaded for 2028" in w for w in rep3["warnings"])
