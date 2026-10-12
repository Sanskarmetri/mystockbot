"""Strategy wiring: stored bars -> analysis -> baseline evaluation.

Keeps retrieval, indicator math, and strategy rules in separate modules;
this file only connects them. No Streamlit, no network, no broker logic.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.analysis.report import analyze_symbol
from src.strategy.baseline import evaluate
from src.strategy.models import (
    PortfolioContext,
    Position,
    SignalResult,
    StrategyConfig,
)


def evaluate_symbol(
    symbol: str,
    exchange: str = "NSE",
    source: str | None = None,
    frequency: str = "1d",
    db_path: str | Path = "data/mystockbot.db",
    ttl_minutes: int = 1440,
    strategy_config: StrategyConfig | None = None,
    position: Position | None = None,
    portfolio: PortfolioContext | None = None,
    now: datetime | None = None,
    limit: int = 400,
    **analysis_params: Any,
) -> SignalResult:
    """Full pipeline for one instrument: load -> analyze -> evaluate."""
    ref = now or datetime.now(timezone.utc)
    cfg = strategy_config or StrategyConfig().validate_semantics()
    analysis = analyze_symbol(
        symbol, exchange, source, frequency, db_path, ttl_minutes, limit,
        now=ref, **analysis_params,
    )
    return evaluate(analysis, cfg, position, portfolio, ref)


def evaluate_symbol_with_config(
    app_config: dict[str, Any],
    symbol: str,
    exchange: str = "NSE",
    db_path: str | Path = "data/mystockbot.db",
    position: Position | None = None,
    portfolio: PortfolioContext | None = None,
    now: datetime | None = None,
) -> SignalResult:
    """Convenience wrapper reading data/analysis/strategy sections of config.yaml."""
    data_cfg = app_config.get("data", {})
    analysis_cfg = app_config.get("analysis", {})
    return evaluate_symbol(
        symbol, exchange,
        source=data_cfg.get("default_source", "stooq"),
        frequency=data_cfg.get("default_frequency", "1d"),
        db_path=db_path,
        ttl_minutes=int(data_cfg.get("freshness_ttl_minutes", 1440)),
        strategy_config=StrategyConfig.from_app_config(app_config),
        position=position, portfolio=portfolio, now=now,
        **{k: int(v) for k, v in analysis_cfg.items()},
    )
