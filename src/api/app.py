"""FastAPI research API reusing existing MyStockBot modules.

Source of truth stays in src/{storage,analysis,strategy,marketdata,validation}.
No order placement, no broker auth, no payments, no credential handling.
Error responses never include secrets or server file paths.
"""
from __future__ import annotations

import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import yaml
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, field_validator

from src import storage
from src.analysis.daily_report import build_daily_report
from src.analysis.report import AnalysisReport, analysis_series, analyze_symbol
from src.config import load_config
from src.logging_utils import get_logger
from src.ml.education import build_how_it_works_payload
from src.ml.learning import build_learning_summary
from src.ml.report import build_ml_api_payload, load_ml_report
from src.marketdata.trading_calendar import (
    bar_staleness,
    holidays_from_config,
    is_provisional_bar,
    last_completed_session,
)
from src.paper import run_paper_portfolio
from src.strategy.engine import evaluate_symbol_with_config
from src.strategy.models import (
    PortfolioContext,
    Position,
    SignalResult,
    StrategyConfig,
)

ROOT = Path(__file__).resolve().parent.parent.parent
DEV_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
]


def _config_path() -> Path:
    env = os.getenv("MYSTOCKBOT_CONFIG")
    return Path(env) if env else ROOT / "config.yaml"


def _load_app_config() -> dict[str, Any]:
    try:
        return load_config(_config_path())
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"configuration unavailable: {e}")


def _db_path(cfg: dict[str, Any]) -> Path:
    env = os.getenv("MYSTOCKBOT_DB")
    if env:
        return Path(env)
    p = Path(cfg.get("storage", {}).get("sqlite_path", "data/mystockbot.db"))
    return p if p.is_absolute() else ROOT / p


_ANALYSIS_DEFAULTS = {
    "sma_short": 20, "sma_long": 50, "rsi_period": 14, "macd_fast": 12,
    "macd_slow": 26, "macd_signal": 9, "atr_period": 14, "volume_window": 20,
}


def _analysis_params(cfg: dict[str, Any]) -> dict[str, int]:
    a_cfg = cfg.get("analysis", {})
    out: dict[str, int] = {}
    for k, default in _ANALYSIS_DEFAULTS.items():
        try:
            v = int(a_cfg.get(k, default))
        except (TypeError, ValueError):
            v = default
        if v > 0:
            out[k] = v
    return out


def _safe_config(cfg: dict[str, Any]) -> dict[str, Any]:
    """Display-safe subset: parameters only, no file paths or endpoints."""
    data = cfg.get("data", {})
    return {
        "app": {k: cfg.get("app", {}).get(k) for k in ("name", "mode", "timezone")},
        "data": {k: data.get(k) for k in (
            "provider", "default_source", "default_frequency",
            "freshness_ttl_minutes", "lookback_days")},
        "analysis": dict(cfg.get("analysis", {})),
        "strategy": {
            "name": cfg.get("strategy", {}).get("name"),
            "version": cfg.get("strategy", {}).get("version"),
            "entry": dict(cfg.get("strategy", {}).get("entry", {})),
            "exit": dict(cfg.get("strategy", {}).get("exit", {})),
        },
        "risk": dict(cfg.get("risk", {})),
    }


# ---------- request models ----------
class WatchAdd(BaseModel):
    symbol: str
    exchange: Literal["NSE", "BSE"] = "NSE"

    @field_validator("symbol")
    @classmethod
    def _upper(cls, v: str) -> str:
        v = v.strip().upper()
        if not v:
            raise ValueError("symbol must be non-empty")
        return v


class EvaluateRequest(BaseModel):
    symbol: str
    exchange: Literal["NSE", "BSE"] = "NSE"
    position: Position | None = None
    portfolio: PortfolioContext | None = None

    @field_validator("symbol")
    @classmethod
    def _upper(cls, v: str) -> str:
        v = v.strip().upper()
        if not v:
            raise ValueError("symbol must be non-empty")
        return v


class RecordRequest(BaseModel):
    result: SignalResult


class StrategyUpdate(BaseModel):
    """Partial strategy/risk update; unknown keys rejected, values validated."""

    model_config = {"extra": "forbid"}
    rsi_min: float | None = None
    rsi_overbought: float | None = None
    require_macd: bool | None = None
    require_volume_confirm: bool | None = None
    volume_min_ratio: float | None = None
    min_bars: int | None = None
    exit_on_trend_break: bool | None = None
    exit_on_macd_cross_down: bool | None = None
    exit_rsi_floor: float | None = None
    max_position_pct: float | None = None
    max_total_exposure_pct: float | None = None
    max_concurrent_positions: int | None = None
    max_risk_per_trade_pct: float | None = None
    max_atr_pct: float | None = None
    atr_stop_mult: float | None = None


_ENTRY_KEYS = {"rsi_min", "rsi_overbought", "require_macd",
               "require_volume_confirm", "volume_min_ratio", "min_bars"}
_EXIT_KEYS = {"exit_on_trend_break": "exit_trend_break",
              "exit_on_macd_cross_down": "exit_macd_cross_down",
              "exit_rsi_floor": "exit_rsi_floor"}
_RISK_KEYS = {"max_position_pct", "max_total_exposure_pct",
              "max_concurrent_positions", "max_risk_per_trade_pct",
              "max_atr_pct", "atr_stop_mult"}


def create_app() -> FastAPI:
    app = FastAPI(title="MyStockBot Research API", version="0.1.0")
    log = get_logger("mystockbot.api", log_file=str(ROOT / "logs" / "mystockbot.log"))
    app.add_middleware(
        CORSMiddleware,
        allow_origins=DEV_ORIGINS,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        cfg = _load_app_config()
        return {
            "status": "ok",
            "app": cfg.get("app", {}).get("name", "MyStockBot"),
            "mode": cfg.get("app", {}).get("mode", "research-only"),
            "strategy": cfg.get("strategy", {}).get("name", ""),
            "strategy_version": cfg.get("strategy", {}).get("version", ""),
            "provider": cfg.get("data", {}).get("provider", ""),
            "time": datetime.now(timezone.utc).isoformat(),
        }

    @app.get("/api/watchlist")
    def watchlist() -> dict[str, Any]:
        cfg = _load_app_config()
        return {"watchlist": storage.list_watch(_db_path(cfg))}

    @app.post("/api/watchlist", status_code=201)
    def watch_add(body: WatchAdd) -> dict[str, Any]:
        cfg = _load_app_config()
        db = _db_path(cfg)
        try:
            storage.add_watch(body.symbol, body.exchange, db)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {"added": {"symbol": body.symbol, "exchange": body.exchange}}

    @app.delete("/api/watchlist/{symbol}")
    def watch_remove(symbol: str, exchange: str = Query(default="NSE")) -> dict[str, Any]:
        cfg = _load_app_config()
        db = _db_path(cfg)
        if exchange not in ("NSE", "BSE"):
            raise HTTPException(status_code=400, detail="exchange must be NSE or BSE")
        before = {(w["symbol"], w["exchange"]) for w in storage.list_watch(db)}
        storage.remove_watch(symbol, exchange, db)
        if (symbol.strip().upper(), exchange) not in before:
            raise HTTPException(status_code=404, detail=f"{symbol} not in watchlist")
        return {"removed": {"symbol": symbol.strip().upper(), "exchange": exchange}}

    @app.get("/api/market/status")
    def market_status() -> dict[str, Any]:
        cfg = _load_app_config()
        db = _db_path(cfg)
        data = cfg.get("data", {})
        ttl = int(data.get("freshness_ttl_minutes", 1440))
        ref = datetime.now(timezone.utc)
        holidays = holidays_from_config(cfg)
        last_completed = last_completed_session(ref, holidays)
        items = []
        for w in storage.list_watch(db):
            latest = storage.get_latest_bar(
                w["symbol"], w["exchange"], data.get("default_source"),
                data.get("default_frequency", "1d"), db_path=db)
            if latest:
                from src.validation import freshness_label, is_stale
                try:
                    ts = datetime.fromisoformat(latest["timestamp"])
                    fresh, stale = freshness_label(ts, ttl), is_stale(ts, ttl)
                except Exception:
                    fresh, stale = "unknown timestamp", True
                provisional = is_provisional_bar(latest["timestamp"], latest.get("retrieved_at"))
                try:
                    td = bar_staleness(latest["timestamp"], ref, holidays)
                except Exception:
                    td = {"latest_session": None, "trading_days_behind": None,
                          "stale_vs_trading_day": False}
                items.append({"symbol": w["symbol"], "exchange": w["exchange"],
                              "has_data": True, "close": latest["close"],
                              "timestamp": latest["timestamp"],
                              "source": latest["source"],
                              "frequency": latest["frequency"],
                              "freshness": fresh, "stale": stale,
                              # Additive fields (existing keys unchanged)
                              "provisional": provisional,
                              "stale_vs_trading_day": td["stale_vs_trading_day"],
                              "latest_session": td["latest_session"],
                              "trading_days_behind": td["trading_days_behind"]})
            else:
                items.append({"symbol": w["symbol"], "exchange": w["exchange"],
                              "has_data": False, "close": None, "timestamp": None,
                              "source": data.get("default_source", ""),
                              "frequency": data.get("default_frequency", "1d"),
                              "freshness": "no data", "stale": True,
                              # Additive fields (existing keys unchanged)
                              "provisional": False, "stale_vs_trading_day": False,
                              "latest_session": None, "trading_days_behind": None})
        stale_symbols = [i["symbol"] for i in items if i["stale_vs_trading_day"]]
        provisional_symbols = [i["symbol"] for i in items if i["provisional"]]
        if stale_symbols:
            log.warning(
                "staleness: %s latest bar(s) behind the last completed NSE session %s",
                ", ".join(stale_symbols), last_completed.isoformat())
        return {"provider": data.get("provider", ""), "items": items,
                # Additive top-level fields (existing keys unchanged)
                "last_completed_session": last_completed.isoformat(),
                "stale_vs_trading_day": bool(stale_symbols),
                "stale_symbols": stale_symbols,
                "provisional_symbols": provisional_symbols}

    @app.get("/api/market/bars")
    def market_bars(symbol: str = Query(...), exchange: str = Query(default="NSE"),
                    limit: int = Query(default=365, ge=1, le=2000)) -> dict[str, Any]:
        cfg = _load_app_config()
        data = cfg.get("data", {})
        if exchange not in ("NSE", "BSE"):
            raise HTTPException(status_code=400, detail="exchange must be NSE or BSE")
        db = _db_path(cfg)
        bars = storage.get_bars(symbol.strip().upper(), exchange,
                                data.get("default_source"),
                                data.get("default_frequency", "1d"),
                                limit, db_path=db)
        latest = storage.get_latest_bar(symbol.strip().upper(), exchange,
                                        data.get("default_source"),
                                        data.get("default_frequency", "1d"), db_path=db)
        return {"symbol": symbol.strip().upper(), "exchange": exchange,
                "source": data.get("default_source", ""),
                "frequency": data.get("default_frequency", "1d"),
                "count": len(bars), "bars": bars, "latest": latest,
                "notice": ("no stored bars — fetch via dashboard or provider; "
                           "daily EOD data, not live" if not bars else "")}

    @app.get("/api/analysis", response_model=AnalysisReport)
    def analysis(symbol: str = Query(...),
                 exchange: str = Query(default="NSE")) -> AnalysisReport:
        cfg = _load_app_config()
        if exchange not in ("NSE", "BSE"):
            raise HTTPException(status_code=400, detail="exchange must be NSE or BSE")
        data = cfg.get("data", {})
        try:
            return analyze_symbol(
                symbol.strip().upper(), exchange, data.get("default_source"),
                data.get("default_frequency", "1d"), _db_path(cfg),
                int(data.get("freshness_ttl_minutes", 1440)),
                **_analysis_params(cfg))
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"analysis failed: {e}")

    @app.get("/api/analysis/series")
    def analysis_series_view(symbol: str = Query(...),
                             exchange: str = Query(default="NSE")) -> dict[str, Any]:
        cfg = _load_app_config()
        if exchange not in ("NSE", "BSE"):
            raise HTTPException(status_code=400, detail="exchange must be NSE or BSE")
        data = cfg.get("data", {})
        db = _db_path(cfg)
        rows = storage.get_bars(symbol.strip().upper(), exchange,
                                data.get("default_source"),
                                data.get("default_frequency", "1d"), 400, db_path=db)
        series = analysis_series(rows, **_analysis_params(cfg))

        def clean(values: list[Any]) -> list[Any]:
            out = []
            for v in values:
                try:
                    f = float(v)
                    out.append(None if math.isnan(f) else f)
                except (TypeError, ValueError):
                    out.append(None)
            return out

        return {
            "symbol": symbol.strip().upper(), "count": len(rows),
            "timestamps": [t.isoformat() for t in series.get("timestamps", [])],
            "close": clean(list(series.get("close", []))),
            "high": clean(list(series.get("high", []))),
            "low": clean(list(series.get("low", []))),
            "volume": clean(list(series.get("volume", []))),
            "sma_short": clean(list(series.get("sma_short", []))),
            "sma_long": clean(list(series.get("sma_long", []))),
            "rsi": clean(list(series.get("rsi", []))),
            "macd": clean(list(series.get("macd", []))),
            "macd_signal": clean(list(series.get("macd_signal", []))),
            "macd_hist": clean(list(series.get("macd_hist", []))),
            "atr": clean(list(series.get("atr", []))),
            "vol_avg": clean(list(series.get("vol_avg", []))),
        }

    # ---- Paper portfolio: virtual money only, no broker, no order placement ----
    def _paper_summary() -> dict[str, Any]:
        cfg = _load_app_config()
        try:
            return run_paper_portfolio(cfg, _db_path(cfg), persist=True)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"invalid paper configuration: {e}")
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"paper simulation failed: {e}")

    @app.get("/api/paper/summary")
    def paper_summary() -> dict[str, Any]:
        return _paper_summary()

    @app.get("/api/paper/portfolio")
    def paper_portfolio() -> dict[str, Any]:
        return _paper_summary()

    @app.post("/api/paper/run")
    def paper_run() -> dict[str, Any]:
        return _paper_summary()

    @app.get("/api/paper/trades")
    def paper_trades(track: str | None = Query(default=None)) -> dict[str, Any]:
        cfg = _load_app_config()
        try:
            rows = storage.list_paper_trades(track, db_path=_db_path(cfg))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {"trades": rows, "count": len(rows)}

    @app.get("/api/paper/snapshots")
    def paper_snapshots(track: str | None = Query(default=None)) -> dict[str, Any]:
        cfg = _load_app_config()
        try:
            rows = storage.list_paper_snapshots(track, db_path=_db_path(cfg))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {"snapshots": rows, "count": len(rows)}

    @app.get("/api/analysis/report")
    def analysis_report() -> dict[str, Any]:
        """Additive: ranked daily report for the whole watchlist (rules + risk levels)."""
        cfg = _load_app_config()
        try:
            return build_daily_report(cfg, _db_path(cfg))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"invalid report configuration: {e}")
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"daily report failed: {e}")

    @app.get("/api/ml/report")
    def ml_report(symbol: str | None = Query(default=None)) -> dict[str, Any]:
        """Additive: per-symbol ML view only when best model beat all OOS baselines.

        Without ``symbol`` returns a summary + sanitized per-symbol views.
        A symbol with no proven edge returns the exact message
        ``"No reliable ML edge found"`` and no model metrics.
        """
        cfg = _load_app_config()
        sym = symbol.strip().upper() if symbol and symbol.strip() else None
        try:
            return build_ml_api_payload(load_ml_report(cfg), sym)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"ML report unavailable: {e}")

    @app.get("/api/ml/how-it-works")
    def ml_how_it_works() -> dict[str, Any]:
        """Additive educational payload: pipeline profile, explainability, demos.

        Existing ``/api/ml/report`` contract is untouched. Missing artifacts are
        returned honestly as ``available: false``; no server file paths leak.
        """
        cfg = _load_app_config()
        try:
            return build_how_it_works_payload(cfg)
        except Exception as e:
            raise HTTPException(
                status_code=500, detail=f"how-it-works artifacts unavailable: {e}"
            )

    @app.get("/api/learning/summary")
    def learning_summary() -> dict[str, Any]:
        """Additive read-only learning dashboard payload from saved reports.

        Existing routes and contracts are untouched. Missing artifacts are
        returned per-section as ``"not generated yet"``; nothing is fetched,
        retrained, recomputed or ordered.
        """
        cfg = _load_app_config()
        try:
            return build_learning_summary(cfg, db_path=_db_path(cfg))
        except Exception as e:
            raise HTTPException(
                status_code=500, detail=f"learning summary unavailable: {e}"
            )

    @app.post("/api/signals/evaluate", response_model=SignalResult)
    def signal_evaluate(body: EvaluateRequest) -> SignalResult:
        cfg = _load_app_config()
        try:
            return evaluate_symbol_with_config(
                cfg, body.symbol, body.exchange, _db_path(cfg),
                position=body.position, portfolio=body.portfolio)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"evaluation failed: {e}")

    @app.post("/api/signals/record")
    def signal_record(body: RecordRequest) -> dict[str, Any]:
        cfg = _load_app_config()
        try:
            row_id, inserted = storage.save_signal_deduped(
                body.result.to_signal_payload(), _db_path(cfg))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {"id": row_id, "inserted": inserted}

    @app.get("/api/signals/history")
    def signal_history(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
        cfg = _load_app_config()
        return {"signals": storage.list_signals(limit, db_path=_db_path(cfg))}

    @app.get("/api/strategy")
    def strategy_info() -> dict[str, Any]:
        cfg = _load_app_config()
        strat = cfg.get("strategy", {})
        return {
            "name": strat.get("name", ""),
            "version": strat.get("version", ""),
            "experimental": True,
            "backtested": False,
            "entry": dict(strat.get("entry", {})),
            "exit": dict(strat.get("exit", {})),
            "risk": dict(cfg.get("risk", {})),
            "notice": ("Experimental baseline — NOT validated through historical "
                       "backtesting. Not a profit forecast."),
        }

    @app.get("/api/config")
    def config_view() -> dict[str, Any]:
        return _safe_config(_load_app_config())

    @app.put("/api/config/strategy")
    def strategy_update(body: StrategyUpdate) -> dict[str, Any]:
        path = _config_path()
        try:
            with open(path, encoding="utf-8") as f:
                raw: dict[str, Any] = yaml.safe_load(f) or {}
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"configuration unavailable: {e}")
        updates = body.model_dump(exclude_none=True)
        if not updates:
            raise HTTPException(status_code=400, detail="no fields to update")
        strat = dict(raw.get("strategy", {}))
        entry = dict(strat.get("entry", {}))
        exit_ = dict(strat.get("exit", {}))
        risk = dict(raw.get("risk", {}))
        for k, v in updates.items():
            if k in _ENTRY_KEYS:
                entry[k] = v
            elif k in _EXIT_KEYS:
                exit_[_EXIT_KEYS[k]] = v
            elif k in _RISK_KEYS:
                risk[k] = v
        strat["entry"], strat["exit"] = entry, exit_
        raw["strategy"], raw["risk"] = strat, risk
        try:
            StrategyConfig.from_app_config(raw)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=f"invalid configuration: {e}")
        try:
            backup = path.with_suffix(".yaml.bak")
            backup.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
            with open(path, "w", encoding="utf-8") as f:
                yaml.safe_dump(raw, f, sort_keys=False, default_flow_style=False)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"configuration save failed: {e}")
        return _safe_config(raw)

    return app


app = create_app()


if __name__ == "__main__":  # pragma: no cover
    import uvicorn
    uvicorn.run("src.api.app:app", host="127.0.0.1", port=8000)
