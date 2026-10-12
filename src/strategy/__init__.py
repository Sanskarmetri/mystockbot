"""Explainable signal engine (no Streamlit, no broker)."""
from src.strategy.baseline import evaluate
from src.strategy.engine import evaluate_symbol, evaluate_symbol_with_config
from src.strategy.models import (
    ConditionResult,
    PortfolioContext,
    Position,
    RiskCheckResult,
    SignalResult,
    StrategyConfig,
)

__all__ = [
    "evaluate",
    "evaluate_symbol",
    "evaluate_symbol_with_config",
    "ConditionResult",
    "PortfolioContext",
    "Position",
    "RiskCheckResult",
    "SignalResult",
    "StrategyConfig",
]
