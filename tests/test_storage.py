"""Storage round-trip tests (isolated tmp db)."""
from src import storage


def test_watchlist_crud(tmp_path):
    db = tmp_path / "t.db"
    storage.add_watch("RELIANCE", "NSE", db)
    storage.add_watch("reliance", "NSE", db)  # dedupe
    rows = storage.list_watch(db)
    assert len(rows) == 1
    assert rows[0]["symbol"] == "RELIANCE"
    storage.remove_watch("RELIANCE", "NSE", db)
    assert storage.list_watch(db) == []


def test_watch_rejects_bad_exchange(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        storage.add_watch("X", "NYSE", tmp_path / "t.db")


def test_signal_save_and_list(tmp_path):
    db = tmp_path / "t.db"
    payload = {
        "instrument": "INFY",
        "exchange": "NSE",
        "signal": "NO-TRADE",
        "strategy": "placeholder-no-trade",
        "strategy_version": "0.1.0",
        "analysis_timestamp": "2026-01-01T00:00:00+00:00",
        "data_source": "test",
    }
    sid = storage.save_signal(payload, db)
    assert sid == 1
    rows = storage.list_signals(db_path=db)
    assert rows[0]["instrument"] == "INFY"
