"""API tests — TestClient against isolated tmp config + DB, no network."""
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
# Seed bars ending today so freshness gates pass under real clock time.
BASE = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0,
                                          microsecond=0) - timedelta(days=79)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    cfg_copy = tmp_path / "config.yaml"
    shutil.copy(ROOT / "config.yaml", cfg_copy)
    monkeypatch.setenv("MYSTOCKBOT_CONFIG", str(cfg_copy))
    monkeypatch.setenv("MYSTOCKBOT_DB", str(tmp_path / "t.db"))
    from src.api.app import create_app
    from src.config import load_config
    app_cfg = load_config(cfg_copy)
    with TestClient(create_app()) as c:
        c.app_cfg_source = app_cfg["data"].get("default_source", "yahoo")
        yield c


def _bars(symbol="T", n=80, start=100.0, step=1.0):
    from src.validation import PriceBar
    return [PriceBar(symbol=symbol, exchange="NSE", timestamp=BASE + timedelta(days=i),
                     open=start + i * step, high=start + i * step + 1.0,
                     low=start + i * step - 1.0, close=start + i * step,
                     volume=1000, source="SRC", frequency="1d") for i in range(n)]


def _seed(client, symbol="T", n=80, **kw):
    from src import storage
    import os
    bars = [b.model_copy(update={"source": client.app_cfg_source})
            for b in _bars(symbol, n, **kw)]
    storage.save_bars(bars, os.environ["MYSTOCKBOT_DB"])


def test_health_ok_and_safe():
    from src.api.app import create_app
    with TestClient(create_app()) as c:
        r = c.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["provider"]
    assert "sqlite" not in r.text and "/data/" not in r.text


def test_watchlist_crud(client):
    assert client.get("/api/watchlist").json() == {"watchlist": []}
    r = client.post("/api/watchlist", json={"symbol": "reliance", "exchange": "NSE"})
    assert r.status_code == 201 and r.json()["added"]["symbol"] == "RELIANCE"
    assert len(client.get("/api/watchlist").json()["watchlist"]) == 1
    assert client.post("/api/watchlist", json={"symbol": "x", "exchange": "ZZ"}).status_code == 422
    assert client.post("/api/watchlist", json={"symbol": "  "}).status_code == 422
    d = client.delete("/api/watchlist/RELIANCE?exchange=NSE")
    assert d.status_code == 200
    assert client.delete("/api/watchlist/RELIANCE?exchange=NSE").status_code == 404
    assert client.delete("/api/watchlist/X?exchange=ZZ").status_code == 400


def test_bars_empty_then_seeded(client):
    r = client.get("/api/market/bars?symbol=T")
    assert r.status_code == 200 and r.json()["count"] == 0
    assert "not live" in r.json()["notice"]
    _seed(client, n=10)
    r = client.get("/api/market/bars?symbol=T")
    assert r.json()["count"] == 10 and r.json()["latest"]["close"] == 109.0
    assert client.get("/api/market/bars?symbol=T&exchange=ZZ").status_code == 400


def test_market_status(client):
    client.post("/api/watchlist", json={"symbol": "T"})
    s = client.get("/api/market/status").json()
    assert s["items"][0]["has_data"] is False
    _seed(client, n=60)
    s = client.get("/api/market/status").json()
    assert s["items"][0]["has_data"] is True
    assert s["items"][0]["freshness"] and "close" in s["items"][0]


def test_analysis_insufficient_and_series(client):
    _seed(client, n=5)
    a = client.get("/api/analysis?symbol=T").json()
    assert a["bar_count"] == 5 and a["sma_short"] is None and a["warnings"]
    s = client.get("/api/analysis/series?symbol=T").json()
    assert s["count"] == 5 and len(s["timestamps"]) == 5 and len(s["close"]) == 5


def test_analysis_sufficient(client):
    _seed(client, n=80)
    a = client.get("/api/analysis?symbol=T").json()
    assert a["sma_short"] is not None and a["rsi"] is not None


def test_evaluate_no_trade_and_hold(client):
    _seed(client, n=80)  # steady rise; default RSI cap 70 -> NO-TRADE
    r = client.post("/api/signals/evaluate", json={"symbol": "T"}).json()
    assert r["signal"] == "NO-TRADE"
    assert r["execution_status"] == "NOT EXECUTED — USER DECISION REQUIRED"
    assert "NOT a profit probability" in r["explanation"]
    h = client.post("/api/signals/evaluate", json={
        "symbol": "T",
        "position": {"symbol": "T", "exchange": "NSE", "entry_price": 120.0,
                     "quantity": 10.0, "entry_timestamp": BASE.isoformat()}}).json()
    assert h["signal"] == "HOLD"
    bad = client.post("/api/signals/evaluate", json={
        "symbol": "T",
        "position": {"symbol": "T", "exchange": "NSE", "entry_price": -5,
                     "quantity": 10.0, "entry_timestamp": BASE.isoformat()}})
    assert bad.status_code == 422


def test_record_dedupe_and_history(client):
    _seed(client, n=80)
    res = client.post("/api/signals/evaluate", json={"symbol": "T"}).json()
    r1 = client.post("/api/signals/record", json={"result": res}).json()
    r2 = client.post("/api/signals/record", json={"result": res}).json()
    assert r1["inserted"] is True and r2 == {"id": r1["id"], "inserted": False}
    hist = client.get("/api/signals/history").json()["signals"]
    assert len(hist) == 1 and hist[0]["signal"] == "NO-TRADE"


def test_config_and_strategy_safe(client):
    cfg = client.get("/api/config").json()
    assert cfg["strategy"]["name"] == "trend-follow-baseline"
    assert "sqlite" not in str(cfg) and "stooq_base_url" not in str(cfg)
    s = client.get("/api/strategy").json()
    assert s["backtested"] is False and s["experimental"] is True


def test_strategy_update_valid_invalid(client, tmp_path):
    r = client.put("/api/config/strategy", json={"rsi_overbought": 75.0})
    assert r.status_code == 200
    assert r.json()["strategy"]["entry"]["rsi_overbought"] == 75.0
    assert Path(str(tmp_path / "config.yaml") + ".bak").exists()
    bad = client.put("/api/config/strategy", json={"rsi_min": 90.0, "rsi_overbought": 70.0})
    assert bad.status_code == 422
    unknown = client.put("/api/config/strategy", json={"nope": 1})
    assert unknown.status_code == 422
    empty = client.put("/api/config/strategy", json={})
    assert empty.status_code == 400
    # Real repo config untouched.
    assert (ROOT / "config.yaml").read_text().count("rsi_overbought: 70.0") == 1
