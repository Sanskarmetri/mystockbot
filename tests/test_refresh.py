"""Daily EOD refresh tests — mocked provider, isolated tmp DB, no network.

Covers: spacing + lookback + saved rows, retry with exponential backoff,
partial failure isolation, exhausted retries, weekend/NSE-holiday skip
(not errors), forced override, staleness + provisional warnings, CLI exits.
"""
import logging
from datetime import datetime, timedelta

import yaml

from src import refresh, storage
from src.marketdata.base import ProviderResult
from src.marketdata.trading_calendar import IST
from src.validation import PriceBar

QUIET = logging.getLogger("mystockbot.refresh.tests")
POST_CLOSE_UTC = "2026-12-21T10:45:00+00:00"  # 16:15 IST on Mon 2026-12-21


class FakeProvider:
    """Scripted provider: each symbol maps to a list of ProviderResult/Exception.

    The last scripted item repeats for any further attempts.
    """

    name = "yahoo"

    def __init__(self, responses):
        self.responses = {k: list(v) for k, v in responses.items()}
        self.calls = []

    def get_history(self, symbol, exchange="NSE", frequency="1d", lookback_days=90):
        self.calls.append({
            "symbol": symbol, "exchange": exchange,
            "frequency": frequency, "lookback_days": lookback_days,
        })
        script = self.responses.get(symbol) or []
        if not script:
            return ProviderResult(source=self.name, errors=[f"no script for {symbol}"])
        item = script.pop(0) if len(script) > 1 else script[0]
        if isinstance(item, Exception):
            raise item
        return item


def _bars(symbol="INFY", end_day="2026-12-21", n=5, source="yahoo"):
    end = datetime.fromisoformat(f"{end_day}T03:45:00+00:00")  # 09:15 IST session instant
    out = []
    for i in range(n):
        ts = end - timedelta(days=(n - 1 - i))
        px = 100.0 + i
        out.append(PriceBar(
            symbol=symbol, exchange="NSE", timestamp=ts,
            open=px, high=px + 1.0, low=px - 0.5, close=px + 0.5,
            volume=1000, source=source, frequency="1d",
        ))
    return out


def _ok(symbol="INFY", end_day="2026-12-21"):
    return ProviderResult(bars=_bars(symbol, end_day), source="yahoo")


def _cfg(symbols=("INFY", "TCS"), **refresh_overrides):
    cfg = {
        "data": {
            "provider": "yahoo", "default_source": "yahoo",
            "default_frequency": "1d", "lookback_days": 180,
        },
        "storage": {"sqlite_path": "data/mystockbot.db"},
        "refresh": {
            "spacing_seconds": 3.0, "max_attempts": 3, "backoff_seconds": 2.0,
            **refresh_overrides,
        },
        "watchlist": [{"symbol": s, "exchange": "NSE"} for s in symbols],
    }
    return cfg


# ---- happy path: spacing, lookback, persistence, 2-session upsert unchanged ----

def test_refresh_fetches_watchlist_with_spacing_and_lookback(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "_now_iso", lambda: POST_CLOSE_UTC)  # fetched post-close
    db = tmp_path / "m.db"
    symbols = ("INFY", "TCS", "RELIANCE")
    prov = FakeProvider({s: [_ok(s)] for s in symbols})
    sleeps = []

    rep = refresh.run_refresh(
        _cfg(symbols), db, now=datetime(2026, 12, 21, 16, 15, tzinfo=IST),
        provider=prov, sleep=sleeps.append, log=QUIET,
    )

    assert rep["status"] == "ok" and rep["ran"] is True
    assert rep["provider"] == "yahoo"
    assert rep["failed_symbols"] == [] and rep["stale_symbols"] == []
    assert rep["provisional_symbols"] == [] and rep["missing_symbols"] == []
    assert rep["last_completed_session"] == "2026-12-21"
    assert [r["symbol"] for r in rep["results"]] == list(symbols)
    assert all(r["status"] == "ok" and r["attempts"] == 1 and r["fetched"] == 5
               for r in rep["results"])
    # 180-day lookback, default daily frequency, one request per symbol.
    assert [c["symbol"] for c in prov.calls] == list(symbols)
    assert all(c["lookback_days"] == 180 and c["frequency"] == "1d" for c in prov.calls)
    # 3 s spacing between requests: 3 symbols -> 2 waits.
    assert sleeps == [3.0, 3.0]
    assert storage.count_bars(db) == 15


def test_refresh_uses_existing_recent_session_upsert(tmp_path, monkeypatch):
    """Refresh relies on the existing storage upsert: a partial latest bar is corrected."""
    monkeypatch.setattr(storage, "_now_iso", lambda: POST_CLOSE_UTC)
    db = tmp_path / "m.db"
    partial = _bars("INFY", n=2)  # last bar close = 101.5
    storage.save_bars(partial, db)

    corrected = _bars("INFY", n=2)
    corrected[-1] = corrected[-1].model_copy(update={"close": 109.25, "high": 110.0, "volume": 7777})
    prov = FakeProvider({"INFY": [ProviderResult(bars=corrected, source="yahoo")]})
    rep = refresh.run_refresh(
        _cfg(("INFY",)), db, now=datetime(2026, 12, 21, 16, 15, tzinfo=IST),
        provider=prov, sleep=[].append, log=QUIET,
    )
    assert rep["status"] == "ok"
    assert rep["results"][0]["saved"] == 0  # no new rows: only in-place correction
    rows = storage.get_bars("INFY", "NSE", "yahoo", "1d", 50, db_path=db)
    assert len(rows) == 2  # row count unchanged, not duplicated
    assert rows[-1]["close"] == 109.25 and rows[-1]["volume"] == 7777


# ---- retries with exponential backoff ----

def test_refresh_retries_with_exponential_backoff(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "_now_iso", lambda: POST_CLOSE_UTC)
    db = tmp_path / "m.db"
    failure = ProviderResult(source="yahoo", errors=["rate limited by provider"])
    prov = FakeProvider({"INFY": [failure, failure, _ok("INFY")]})
    sleeps = []

    rep = refresh.run_refresh(
        _cfg(("INFY",), spacing_seconds=3.0, backoff_seconds=5.0, max_attempts=3),
        db, now=datetime(2026, 12, 21, 16, 15, tzinfo=IST),
        provider=prov, sleep=sleeps.append, log=QUIET,
    )

    assert rep["status"] == "ok"
    assert rep["results"][0]["attempts"] == 3 and rep["results"][0]["status"] == "ok"
    assert rep["results"][0]["errors"] == []
    assert len(prov.calls) == 3  # initial try + 2 retries (recovered on the 3rd)
    # Retry waits: max(spacing=3, backoff*2**0=5) = 5, then max(3, 5*2=10) = 10.
    assert sleeps == [5.0, 10.0]
    assert storage.count_bars(db) == 5


def test_refresh_retry_wait_never_shorter_than_spacing(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "_now_iso", lambda: POST_CLOSE_UTC)
    db = tmp_path / "m.db"
    failure = ProviderResult(source="yahoo", errors=["temporary"])
    prov = FakeProvider({"INFY": [failure, _ok("INFY")]})
    sleeps = []

    rep = refresh.run_refresh(
        _cfg(("INFY",), spacing_seconds=3.0, backoff_seconds=1.0, max_attempts=3),
        db, now=datetime(2026, 12, 21, 16, 15, tzinfo=IST),
        provider=prov, sleep=sleeps.append, log=QUIET,
    )
    assert rep["status"] == "ok" and rep["results"][0]["attempts"] == 2
    assert sleeps == [3.0]  # max(spacing 3, backoff 1) keeps the 3 s request spacing


# ---- partial failure: one symbol failing never aborts the others ----

def test_refresh_partial_failure_does_not_abort_others(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "_now_iso", lambda: POST_CLOSE_UTC)
    db = tmp_path / "m.db"
    prov = FakeProvider({
        "INFY": [_ok("INFY")],
        "TCS": [RuntimeError("provider down")],  # repeats -> all 3 attempts fail
        "RELIANCE": [_ok("RELIANCE")],
    })
    sleeps = []

    rep = refresh.run_refresh(
        _cfg(("INFY", "TCS", "RELIANCE")), db,
        now=datetime(2026, 12, 21, 16, 15, tzinfo=IST),
        provider=prov, sleep=sleeps.append, log=QUIET,
    )

    assert rep["status"] == "partial_failure"
    assert rep["failed_symbols"] == ["TCS"]
    by_symbol = {r["symbol"]: r for r in rep["results"]}
    assert [r["symbol"] for r in rep["results"]] == ["INFY", "TCS", "RELIANCE"]
    assert by_symbol["INFY"]["status"] == "ok" and by_symbol["INFY"]["attempts"] == 1
    assert by_symbol["RELIANCE"]["status"] == "ok" and by_symbol["RELIANCE"]["attempts"] == 1
    assert by_symbol["TCS"]["status"] == "failed" and by_symbol["TCS"]["attempts"] == 3
    assert by_symbol["TCS"]["errors"] and "provider down" in by_symbol["TCS"]["errors"][0]
    assert [c["symbol"] for c in prov.calls] == ["INFY", "TCS", "TCS", "TCS", "RELIANCE"]
    # Healthy symbols after the failing one were still fetched and stored.
    assert storage.count_bars(db) == 10
    assert rep["missing_symbols"] == ["TCS"]
    # Waits: TCS retry 3s (spacing), 3s (max(3, 2*1)), 4s (max(3, 2*2)); next symbol 3s.
    assert sleeps == [3.0, 3.0, 4.0, 3.0]


def test_refresh_all_symbols_failing_reports_failed(tmp_path):
    db = tmp_path / "m.db"
    prov = FakeProvider({"INFY": [RuntimeError("down")], "TCS": [RuntimeError("down")]})
    rep = refresh.run_refresh(
        _cfg(("INFY", "TCS")), db, now=datetime(2026, 12, 21, 16, 15, tzinfo=IST),
        provider=prov, sleep=[].append, log=QUIET,
    )
    assert rep["status"] == "failed"
    assert rep["failed_symbols"] == ["INFY", "TCS"]
    assert all(r["attempts"] == 3 for r in rep["results"])
    assert storage.count_bars(db) == 0


# ---- weekend / NSE holiday skip ----

def test_refresh_skips_weekend_with_log(tmp_path, caplog):
    db = tmp_path / "m.db"
    prov = FakeProvider({"INFY": [_ok("INFY")]})
    with caplog.at_level(logging.INFO, logger="mystockbot.refresh"):
        rep = refresh.run_refresh(
            _cfg(("INFY",)), db,
            now=datetime(2026, 12, 19, 16, 15, tzinfo=IST),  # Saturday
            provider=prov, sleep=[].append,
        )
    assert rep["status"] == "skipped" and rep["ran"] is False
    assert rep["skip_reason"] == "weekend" and rep["skip_detail"] == "Saturday"
    assert rep["results"] == [] and prov.calls == []
    assert not db.exists()  # skipped runs never touch storage
    text = caplog.text
    assert "SKIPPED" in text and "Saturday" in text and "weekend" in text
    assert "not an error" in text


def test_refresh_skips_nse_holiday_with_log(tmp_path, caplog):
    db = tmp_path / "m.db"
    prov = FakeProvider({"INFY": [_ok("INFY")]})
    with caplog.at_level(logging.INFO, logger="mystockbot.refresh"):
        rep = refresh.run_refresh(
            _cfg(("INFY",)), db,
            now=datetime(2026, 12, 25, 16, 15, tzinfo=IST),  # Friday, Christmas
            provider=prov, sleep=[].append,
        )
    assert rep["status"] == "skipped" and rep["ran"] is False
    assert rep["skip_reason"] == "nse_holiday" and rep["skip_detail"] == "Christmas"
    assert rep["results"] == [] and prov.calls == []
    assert not db.exists()
    assert "NSE trading holiday" in caplog.text and "Christmas" in caplog.text
    assert "not an error" in caplog.text
    # No warnings/errors logged for an expected closed-market skip.
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


def test_refresh_skips_other_2026_holidays(tmp_path):
    for day in ("2026-01-26", "2026-03-03", "2026-04-03", "2026-11-10"):
        prov = FakeProvider({"INFY": [_ok("INFY")]})
        rep = refresh.run_refresh(
            _cfg(("INFY",)), tmp_path / f"{day}.db",
            now=datetime.fromisoformat(f"{day}T16:15:00+05:30"),
            provider=prov, sleep=[].append, log=QUIET,
        )
        assert rep["status"] == "skipped" and rep["skip_reason"] == "nse_holiday"
        assert prov.calls == []


def test_refresh_force_overrides_holiday_skip(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "_now_iso", lambda: "2026-12-25T10:45:00+00:00")
    db = tmp_path / "m.db"
    # Last completed session before the holiday is Thursday 2026-12-24.
    prov = FakeProvider({"INFY": [ProviderResult(bars=_bars("INFY", end_day="2026-12-24"), source="yahoo")]})
    rep = refresh.run_refresh(
        _cfg(("INFY",)), db, now=datetime(2026, 12, 25, 16, 15, tzinfo=IST),
        provider=prov, sleep=[].append, log=QUIET, force=True,
    )
    assert rep["ran"] is True and rep["status"] == "ok"
    assert rep["skip_reason"] is None
    assert [c["symbol"] for c in prov.calls] == ["INFY"]
    assert storage.count_bars(db) == 5
    # Thursday bar fetched on Friday is final (after its own close) and current
    # because the Friday holiday is not a completed session.
    assert rep["stale_symbols"] == [] and rep["provisional_symbols"] == []


# ---- staleness + provisional checks/log warnings ----

def test_refresh_logs_staleness_when_latest_bar_is_behind(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(storage, "_now_iso", lambda: POST_CLOSE_UTC)
    db = tmp_path / "m.db"
    # Latest bar session 2026-12-17 (Thu); now Mon 2026-12-21 post-close ->
    # Dec 18 and Dec 21 completed sessions were missed = 2 trading days behind.
    prov = FakeProvider({"INFY": [ProviderResult(bars=_bars("INFY", end_day="2026-12-17"), source="yahoo")]})
    with caplog.at_level(logging.INFO, logger="mystockbot.refresh"):
        rep = refresh.run_refresh(
            _cfg(("INFY",)), db, now=datetime(2026, 12, 21, 16, 15, tzinfo=IST),
            provider=prov, sleep=[].append,
        )
    assert rep["status"] == "ok"  # fetch itself succeeded
    assert rep["stale_symbols"] == ["INFY"]
    assert rep["provisional_symbols"] == []
    assert any("STALENESS" in w and "INFY" in w and "2 completed NSE trading day" in w
               for w in rep["warnings"])
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert any("STALENESS" in r.getMessage() and "INFY" in r.getMessage() for r in warnings)


def test_refresh_logs_provisional_when_fetched_before_close(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(storage, "_now_iso", lambda: "2026-12-21T07:00:00+00:00")  # 12:30 IST
    db = tmp_path / "m.db"
    prov = FakeProvider({"INFY": [_ok("INFY", end_day="2026-12-21")]})
    with caplog.at_level(logging.INFO, logger="mystockbot.refresh"):
        rep = refresh.run_refresh(
            _cfg(("INFY",)), db, now=datetime(2026, 12, 21, 12, 40, tzinfo=IST),  # pre-close run
            provider=prov, sleep=[].append,
        )
    assert rep["status"] == "ok"
    assert rep["provisional_symbols"] == ["INFY"]
    assert rep["stale_symbols"] == []  # Monday's bar is not behind yet (pre-close)
    assert any("PROVISIONAL" in w and "INFY" in w for w in rep["warnings"])
    assert any("before the 15:30 IST NSE close" in w for w in rep["warnings"])
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert any("PROVISIONAL" in r.getMessage() for r in warnings)


# ---- CLI entry point ----

def test_cli_main_exit_codes_and_holiday_skip(tmp_path, monkeypatch):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(yaml.safe_dump(_cfg(("INFY", "TCS"))), encoding="utf-8")
    db = tmp_path / "cli.db"
    monkeypatch.setattr(storage, "_now_iso", lambda: POST_CLOSE_UTC)

    ok_provider = FakeProvider({"INFY": [_ok("INFY")], "TCS": [_ok("TCS")]})
    rc = refresh.main(
        ["--config", str(cfg_file), "--db", str(db), "--now", "2026-12-21T16:15:00+05:30"],
        provider=ok_provider, sleep=[].append,
    )
    assert rc == 0
    assert storage.count_bars(db) == 10

    # Holiday: exit 0, clear skip, no provider call, no DB created.
    holiday_provider = FakeProvider({"INFY": [_ok("INFY")]})
    rc = refresh.main(
        ["--config", str(cfg_file), "--db", str(tmp_path / "holiday.db"),
         "--now", "2026-12-25T16:15:00+05:30"],
        provider=holiday_provider, sleep=[].append,
    )
    assert rc == 0 and holiday_provider.calls == []
    assert not (tmp_path / "holiday.db").exists()

    # All symbols failing after retries -> non-zero exit.
    bad_provider = FakeProvider({"INFY": [RuntimeError("down")], "TCS": [RuntimeError("down")]})
    rc = refresh.main(
        ["--config", str(cfg_file), "--db", str(tmp_path / "bad.db"),
         "--now", "2026-12-21T16:15:00+05:30"],
        provider=bad_provider, sleep=[].append,
    )
    assert rc == 1
