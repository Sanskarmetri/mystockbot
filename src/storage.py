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
CREATE TABLE IF NOT EXISTS market_bars (
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume INTEGER NOT NULL,
    source TEXT NOT NULL,
    frequency TEXT NOT NULL,
    retrieved_at TEXT NOT NULL,
    PRIMARY KEY (symbol, exchange, source, frequency, timestamp)
);
CREATE INDEX IF NOT EXISTS idx_bars_sym_time
    ON market_bars(symbol, exchange, frequency, timestamp);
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


# Market bars (Phase 2: validated OHLCV observations, deduped by PK)
# The most recent sessions per symbol are corrected on re-fetch: a bar saved
# before the exchange close would otherwise be permanent (PK insert-only).
_UPSERT_WINDOW = 2


def _parse_stamp(ts: str) -> datetime | None:
    """Parse a stored timestamp for ordering; None if unparseable."""
    try:
        dt = datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _recent_sessions(stamps: set[str], n: int = _UPSERT_WINDOW) -> set[str]:
    """The n most recent distinct timestamps (daily bars: one per session)."""
    parsed = {s: _parse_stamp(s) for s in stamps}
    if all(v is not None for v in parsed.values()):
        return set(sorted(stamps, key=lambda s: parsed[s], reverse=True)[:n])  # type: ignore[arg-type]
    # Unparseable/mixed formats: fall back to ISO-string ordering (consistent
    # within a source group).
    return set(sorted(stamps, reverse=True)[:n])


def _bar_to_row(bar: Any) -> tuple:
    if hasattr(bar, "model_dump"):
        d = bar.model_dump(mode="json")
        ts = d["timestamp"] if isinstance(d["timestamp"], str) else str(d["timestamp"])
        return (
            str(d["symbol"]).upper(), str(d["exchange"]),
            ts, float(d["open"]), float(d["high"]), float(d["low"]),
            float(d["close"]), int(d["volume"]),
            str(d["source"]), str(d.get("frequency", "1d")), _now_iso(),
        )
    if isinstance(bar, dict):
        ts = bar["timestamp"] if isinstance(bar["timestamp"], str) else str(bar["timestamp"])
        return (
            str(bar["symbol"]).upper(), str(bar["exchange"]),
            ts, float(bar["open"]), float(bar["high"]), float(bar["low"]),
            float(bar["close"]), int(bar["volume"]),
            str(bar["source"]), str(bar.get("frequency", "1d")), _now_iso(),
        )
    raise ValueError(f"unsupported bar type: {type(bar)}")


def save_bars(bars: list[Any], db_path: str | Path = "data/mystockbot.db") -> int:
    """Persist bars, correcting only the most recent sessions per symbol.

    For each (symbol, exchange, source, frequency) group, the 2 most recent
    sessions across stored + incoming rows are UPSERTed (OHLCV and
    retrieved_at overwritten with the newly fetched values) so a partial bar
    fetched before the NSE close is replaced instead of being locked in by
    the primary key. Older rows remain INSERT OR IGNORE and are never
    overwritten. Schema and primary key are unchanged (no migration).

    Returns the number of newly inserted rows; updates are not counted, so
    a pure re-save of existing sessions still returns 0.
    """
    if not bars:
        return 0
    init_db(db_path)
    rows = [_bar_to_row(b) for b in bars]
    with _connect(db_path) as conn:
        before = conn.execute("SELECT COUNT(*) AS n FROM market_bars").fetchone()["n"]
        groups: dict[tuple[str, str, str, str], list[tuple]] = {}
        for r in rows:
            groups.setdefault((r[0], r[1], r[8], r[9]), []).append(r)
        insert_sql = """INSERT OR IGNORE INTO market_bars
               (symbol, exchange, timestamp, open, high, low, close, volume,
                source, frequency, retrieved_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)"""
        upsert_sql = """INSERT INTO market_bars
               (symbol, exchange, timestamp, open, high, low, close, volume,
                source, frequency, retrieved_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(symbol, exchange, source, frequency, timestamp)
               DO UPDATE SET open=excluded.open, high=excluded.high,
                low=excluded.low, close=excluded.close,
                volume=excluded.volume, retrieved_at=excluded.retrieved_at"""
        for (sym, exch, src, freq), group in groups.items():
            existing = conn.execute(
                "SELECT timestamp FROM market_bars"
                " WHERE symbol=? AND exchange=? AND source=? AND frequency=?",
                (sym, exch, src, freq),
            ).fetchall()
            stamps = {r[2] for r in group} | {e[0] for e in existing}
            window = _recent_sessions(stamps)
            recent = [r for r in group if r[2] in window]
            older = [r for r in group if r[2] not in window]
            if older:
                conn.executemany(insert_sql, older)
            if recent:
                conn.executemany(upsert_sql, recent)
        conn.commit()
        after = conn.execute("SELECT COUNT(*) AS n FROM market_bars").fetchone()["n"]
    return int(after - before)


def get_bars(
    symbol: str,
    exchange: str = "NSE",
    source: str | None = None,
    frequency: str = "1d",
    limit: int = 365,
    db_path: str | Path = "data/mystockbot.db",
) -> list[dict[str, Any]]:
    init_db(db_path)
    q = ("SELECT symbol, exchange, timestamp, open, high, low, close, volume,"
         " source, frequency, retrieved_at FROM market_bars"
         " WHERE symbol=? AND exchange=? AND frequency=?")
    args: list[Any] = [symbol.strip().upper(), exchange, frequency]
    if source:
        q += " AND source=?"
        args.append(source)
    q += " ORDER BY timestamp ASC LIMIT ?"
    args.append(limit)
    with _connect(db_path) as conn:
        rows = conn.execute(q, args).fetchall()
    return [dict(r) for r in rows]


def get_latest_bar(
    symbol: str,
    exchange: str = "NSE",
    source: str | None = None,
    frequency: str = "1d",
    db_path: str | Path = "data/mystockbot.db",
) -> dict[str, Any] | None:
    init_db(db_path)
    q = ("SELECT symbol, exchange, timestamp, open, high, low, close, volume,"
         " source, frequency, retrieved_at FROM market_bars"
         " WHERE symbol=? AND exchange=? AND frequency=?")
    args: list[Any] = [symbol.strip().upper(), exchange, frequency]
    if source:
        q += " AND source=?"
        args.append(source)
    q += " ORDER BY timestamp DESC LIMIT 1"
    with _connect(db_path) as conn:
        row = conn.execute(q, args).fetchone()
    return dict(row) if row else None


def count_bars(db_path: str | Path = "data/mystockbot.db") -> int:
    init_db(db_path)
    with _connect(db_path) as conn:
        return int(conn.execute("SELECT COUNT(*) AS n FROM market_bars").fetchone()["n"])


# Strategy signals (Phase 4: deduped persistence reusing the signals table)
_DEDUPE_KEYS = (
    "instrument", "exchange", "signal", "strategy", "strategy_version",
    "market_data_timestamp", "rule_count", "data_source",
)


def _dedupe_fingerprint(payload: dict[str, Any]) -> tuple:
    cond = (
        tuple(payload.get("conditions_passed", [])),
        tuple(payload.get("conditions_failed", [])),
    )
    return tuple(payload.get(k, "") for k in _DEDUPE_KEYS) + (cond,)


def save_signal_deduped(
    payload: dict[str, Any], db_path: str | Path = "data/mystockbot.db"
) -> tuple[int, bool]:
    """Save unless an identical evaluation already exists.

    Identical = same instrument/exchange/signal/strategy/version,
    market-data timestamp, rule count, data source, and condition sets.
    Returns (row_id, inserted). Uses a transaction; never stores secrets
    (payloads must not contain credentials — enforced by callers).
    """
    for k in ("instrument", "exchange", "signal", "strategy", "strategy_version"):
        if not payload.get(k):
            raise ValueError(f"signal payload missing {k}")
    init_db(db_path)
    fp = _dedupe_fingerprint(payload)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """SELECT id, payload_json FROM signals
               WHERE instrument=? AND exchange=? AND strategy=? AND strategy_version=?
               ORDER BY id DESC LIMIT 20""",
            (payload.get("instrument"), payload.get("exchange"),
             payload.get("strategy"), payload.get("strategy_version")),
        ).fetchall()
        for r in rows:
            try:
                if _dedupe_fingerprint(json.loads(r["payload_json"])) == fp:
                    return int(r["id"]), False
            except Exception:
                continue
        cur = conn.execute(
            """INSERT INTO signals
               (instrument, exchange, signal, strategy, strategy_version,
                analysis_timestamp, data_source, payload_json, created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                payload["instrument"], payload["exchange"], payload["signal"],
                payload["strategy"], payload["strategy_version"],
                payload.get("analysis_timestamp", _now_iso()),
                payload.get("data_source", ""),
                json.dumps(payload, default=str, sort_keys=True),
                _now_iso(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid), True
