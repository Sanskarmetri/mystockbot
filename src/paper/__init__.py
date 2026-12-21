"""Paper-trading simulation package (virtual money only, no broker/orders)."""
from src.paper.costs import (
    DEFAULT_COST_CONFIG,
    ZERO_COST_CONFIG,
    buy_for_contribution,
    normalize_cost_config,
    trade_costs,
)
from src.paper.portfolio import (
    DISCLAIMER,
    INDEX_AHEAD_MESSAGE,
    get_paper_settings,
    max_drawdown_pct,
    return_pct,
    run_paper_portfolio,
    simulate_paper_portfolio,
)

__all__ = [
    "DEFAULT_COST_CONFIG",
    "DISCLAIMER",
    "INDEX_AHEAD_MESSAGE",
    "ZERO_COST_CONFIG",
    "buy_for_contribution",
    "get_paper_settings",
    "max_drawdown_pct",
    "normalize_cost_config",
    "return_pct",
    "run_paper_portfolio",
    "simulate_paper_portfolio",
    "trade_costs",
]
