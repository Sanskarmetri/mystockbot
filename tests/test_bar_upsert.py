"""Partial-bar upsert tests: recent sessions corrected, older rows frozen.

A bar stored before the NSE close (3:30 PM IST) is partial; re-fetching must
overwrite the most recent 2 sessions per symbol instead of being ignored by
the primary key. Older rows must never be overwritten.
"""
from datetime import datetime, timezone

from src import storage
from src.validation import PriceBar


def _bar(day: int, close: float = 100.0, volume: int = 1000, symbol: str = "INFY") -> PriceBar:
    return PriceBar(
        symbol=symbol, exchange="NSE",
        timestamp=datetime(2026, 9, day, tzinfo=timezone.utc),
        open=close - 1.0, high=close + 1.0, low=close - 2.0, close=close,
        volume=volume, source="yahoo", frequency="1d",
    )


def _rows(db, symbol: str = "INFY") -> list[dict]:
    return storage.get_bars(symbol, db_path=db)


def test_partial_bar_updated_not_duplicated(tmp_path):
    """Re-fetch with different close+volume updates the row in place."""
    db = tmp_path / "m.db"
    # Partial bar for the latest session, stored pre-close.
    assert storage.save_bars([_bar(21, close=100.0, volume=1_000)], db) == 1
    # Same session re-fetched after close with final values.
    assert storage.save_bars([_bar(21, close=107.5, volume=90_000)], db) == 0

    rows = _rows(db)
    assert len(rows) == 1  # updated, not duplicated
    assert rows[0]["close"] == 107.5
    assert rows[0]["volume"] == 90_000
    assert storage.count_bars(db) == 1


def test_older_bars_not_overwritten(tmp_path):
    """Only the 2 most recent sessions may change; older rows stay as stored."""
    db = tmp_path / "m.db"
    storage.save_bars(
        [_bar(19, close=101.0), _bar(20, close=102.0), _bar(21, close=103.0)], db
    )
    # Re-fetch claims corrections for ALL three sessions.
    storage.save_bars(
        [_bar(19, close=555.0), _bar(20, close=556.0), _bar(21, close=557.0)], db
    )

    closes = {r["timestamp"][:10]: r["close"] for r in _rows(db)}
    assert closes["2026-09-19"] == 101.0  # outside window -> untouched
    assert closes["2026-09-20"] == 556.0  # 2nd most recent -> corrected
    assert closes["2026-09-21"] == 557.0  # most recent -> corrected


def test_row_count_per_symbol_unchanged_after_upsert(tmp_path):
    """Upserting the same sessions must not add or remove rows."""
    db = tmp_path / "m.db"
    storage.save_bars([_bar(18), _bar(19), _bar(20), _bar(21)], db)
    before = len(_rows(db))
    assert before == 4

    # Same 4 sessions re-fetched with new values.
    new_rows = storage.save_bars(
        [_bar(18, close=201.0), _bar(19, close=202.0),
         _bar(20, close=203.0), _bar(21, close=204.0)], db
    )
    assert new_rows == 0  # updates are not new rows
    after = _rows(db)
    assert len(after) == before == 4
    assert storage.count_bars(db) == 4
    # Latest two really were corrected; the count still matches.
    closes = {r["timestamp"][:10]: r["close"] for r in after}
    assert closes["2026-09-21"] == 204.0
    assert closes["2026-09-18"] == 100.0  # frozen


def test_older_missing_bar_still_inserts(tmp_path):
    """Backfilling history older than the window must still insert new rows."""
    db = tmp_path / "m.db"
    storage.save_bars([_bar(20, close=102.0), _bar(21, close=103.0)], db)
    # A genuinely new, older observation arrives.
    assert storage.save_bars([_bar(10, close=90.0)], db) == 1
    closes = {r["timestamp"][:10]: r["close"] for r in _rows(db)}
    assert closes["2026-09-10"] == 90.0
    assert len(closes) == 3


def test_window_is_per_symbol(tmp_path):
    """Another symbol's sessions never widen this symbol's upsert window."""
    db = tmp_path / "m.db"
    storage.save_bars([_bar(19), _bar(20), _bar(21)], db)
    storage.save_bars([_bar(19, symbol="TCS"), _bar(20, symbol="TCS")], db)

    # Re-fetch INFY: window is its own 2 recent sessions (21, 20).
    storage.save_bars(
        [_bar(19, close=555.0), _bar(20, close=556.0), _bar(21, close=557.0)], db
    )
    infy = {r["timestamp"][:10]: r["close"] for r in _rows(db, "INFY")}
    assert infy["2026-09-19"] == 100.0
    assert infy["2026-09-20"] == 556.0
    assert infy["2026-09-21"] == 557.0

    # TCS untouched (its own window = 20, 19 — but no TCS rows in re-fetch).
    tcs = {r["timestamp"][:10]: r["close"] for r in _rows(db, "TCS")}
    assert tcs == {"2026-09-19": 100.0, "2026-09-20": 100.0}
