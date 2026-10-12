"""SQLite storage for watchlist, signals, paper trades, logs."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS watchlist (
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'NSE',
    added_at TEXT NOT NULL,
    PRIMARY KEY (symbol, exchange)
);
CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    instrument TEXT NOT NULL,
    exchange TEXT NOT NULL,
    signal TEXT NOT NULL,
    strategy TEXT NOT NULL,
    strategy_version TEXT NOT NULL,
    analysis_timestamp TEXT NOT NULL,
    data_source TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS paper_trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    instrument TEXT NOT NULL,
    side TEXT NOT NULL,
    qty REAL NOT NULL,
    price REAL NOT NULL,
    timestamp TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS app_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    level TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def _connect(db_path: str | Path) -> sqlite3.Connection:
    p = Path(db_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str | Path) -> Path:
    p = Path(db_path)
    with _connect(p) as conn:
        conn.executescript(SCHEMA)
        conn.commit()
    return p


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# Watchlist
def add_watch(symbol: str, exchange: str = "NSE", db_path: str | Path = "data/mystockbot.db") -> None:
    symbol = symbol.strip().upper()
    if not symbol:
        raise ValueError("symbol required")
    if exchange not in ("NSE", "BSE"):
        raise ValueError("exchange must be NSE or BSE")
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO watchlist(symbol, exchange, added_at) VALUES (?,?,?)",
            (symbol, exchange, _now_iso()),
        )
        conn.commit()


def list_watch(db_path: str | Path = "data/mystockbot.db") -> list[dict[str, Any]]:
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT symbol, exchange, added_at FROM watchlist ORDER BY symbol").fetchall()
    return [dict(r) for r in rows]


def remove_watch(symbol: str, exchange: str = "NSE", db_path: str | Path = "data/mystockbot.db") -> None:
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            "DELETE FROM watchlist WHERE symbol=? AND exchange=?",
            (symbol.strip().upper(), exchange),
        )
        conn.commit()


# Signals
def save_signal(payload: dict[str, Any], db_path: str | Path = "data/mystockbot.db") -> int:
    required = ("instrument", "exchange", "signal", "strategy", "strategy_version")
    for k in required:
        if not payload.get(k):
            raise ValueError(f"signal payload missing {k}")
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute(
            """INSERT INTO signals
               (instrument, exchange, signal, strategy, strategy_version,
                analysis_timestamp, data_source, payload_json, created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                payload["instrument"],
                payload["exchange"],
                payload["signal"],
                payload["strategy"],
                payload["strategy_version"],
                payload.get("analysis_timestamp", _now_iso()),
                payload.get("data_source", "not-configured"),
                json.dumps(payload, default=str),
                _now_iso(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def list_signals(limit: int = 50, db_path: str | Path = "data/mystockbot.db") -> list[dict[str, Any]]:
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM signals ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["payload"] = json.loads(d["payload_json"])
        except Exception:
            d["payload"] = {}
        out.append(d)
    return out


def log_event(level: str, message: str, db_path: str | Path = "data/mystockbot.db") -> None:
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            "INSERT INTO app_logs(level, message, created_at) VALUES (?,?,?)",
            (level.upper(), message, _now_iso()),
        )
        conn.commit()
