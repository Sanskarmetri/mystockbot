"""Market-bar storage tests: PK dedupe, ordering, latest."""
from datetime import datetime, timezone

from src import storage
from src.validation import PriceBar


def _bar(day, close=100.0):
    return PriceBar(
        symbol="INFY", exchange="NSE",
        timestamp=datetime(2026, 9, int(day), tzinfo=timezone.utc),
        open=99.0, high=105.0, low=98.0, close=close,
        volume=500, source="stooq", frequency="1d",
    )


def test_save_dedupes_on_pk(tmp_path):
    db = tmp_path / "m.db"
    assert storage.save_bars([_bar("01"), _bar("02")], db) == 2
    assert storage.save_bars([_bar("01"), _bar("02")], db) == 0
    assert storage.count_bars(db) == 2


def test_source_and_frequency_part_of_pk(tmp_path):
    db = tmp_path / "m.db"
    b = _bar("01")
    storage.save_bars([b], db)
    other = b.model_copy(update={"source": "other"})
    assert storage.save_bars([other], db) == 1


def test_get_bars_ordered_and_latest(tmp_path):
    db = tmp_path / "m.db"
    storage.save_bars([_bar("03", 103.0), _bar("01", 101.0), _bar("02", 102.0)], db)
    rows = storage.get_bars("INFY", db_path=db)
    assert [r["close"] for r in rows] == [101.0, 102.0, 103.0]
    latest = storage.get_latest_bar("INFY", db_path=db)
    assert latest["close"] == 103.0
    assert storage.get_latest_bar("NOPE", db_path=db) is None
