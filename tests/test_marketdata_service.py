"""Service orchestration tests — mocked providers, isolated tmp DB."""
from datetime import datetime, timezone

from src import storage
from src.marketdata.base import ProviderResult
from src.marketdata.service import fetch_and_store
from src.validation import PriceBar


def _bar(sym="RELIANCE", day="2026-09-01", close=102.0):
    return PriceBar(
        symbol=sym, exchange="NSE",
        timestamp=datetime.fromisoformat(f"{day}T00:00:00+00:00"),
        open=100.0, high=105.0, low=99.0, close=close,
        volume=1000, source="stooq", frequency="1d",
    )


class FakeProvider:
    name = "fake"

    def __init__(self, result):
        self._r = result

    def get_history(self, symbol, exchange="NSE", frequency="1d", lookback_days=90):
        return self._r


def test_fetch_and_store_saves_and_dedupes(tmp_path):
    db = tmp_path / "m.db"
    bars = [_bar(day="2026-09-01"), _bar(day="2026-09-02")]
    prov = FakeProvider(ProviderResult(bars=bars, source="fake"))
    s1 = fetch_and_store("RELIANCE", "NSE", "1d", prov, db)
    assert s1["fetched"] == 2 and s1["saved"] == 2
    assert s1["latest"]["close"] == 102.0
    # Second identical fetch saves 0 new rows (PK dedupe), no fabrication.
    s2 = fetch_and_store("RELIANCE", "NSE", "1d", prov, db)
    assert s2["saved"] == 0
    assert storage.count_bars(db) == 2


def test_fetch_propagates_warnings_and_errors(tmp_path):
    db = tmp_path / "m.db"
    prov = FakeProvider(ProviderResult(bars=[], warnings=["w1"], errors=["e1"], source="fake"))
    s = fetch_and_store("FAKE", "NSE", "1d", prov, db)
    assert s["warnings"] == ["w1"] and s["errors"] == ["e1"]
    assert s["saved"] == 0 and storage.count_bars(db) == 0


def test_fetch_handles_provider_exception(tmp_path):
    class Boom:
        name = "boom"

        def get_history(self, *a, **k):
            raise RuntimeError("down")

    s = fetch_and_store("RELIANCE", "NSE", "1d", Boom(), tmp_path / "m.db")
    assert s["errors"] and "provider failure" in s["errors"][0]


def test_fetch_rejects_empty_symbol(tmp_path):
    s = fetch_and_store("", "NSE", "1d", FakeProvider(ProviderResult()), tmp_path / "m.db")
    assert s["errors"]


def test_no_gap_filling(tmp_path):
    db = tmp_path / "m.db"
    # Bars for Sep 1 and Sep 5 only — service must NOT invent Sep 2-4.
    bars = [_bar(sym="TCS", day="2026-09-01"), _bar(sym="TCS", day="2026-09-05")]
    fetch_and_store("TCS", "NSE", "1d", FakeProvider(ProviderResult(bars=bars, source="f")), db)
    rows = storage.get_bars("TCS", "NSE", frequency="1d", db_path=db)
    assert [r["timestamp"][:10] for r in rows] == ["2026-09-01", "2026-09-05"]
