"""Typed strategy models. No Streamlit, no network, no broker logic.

Signal vocabulary (consistent everywhere): BUY, SELL, HOLD, NO-TRADE.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

Signal = Literal["BUY", "SELL", "HOLD", "NO-TRADE"]
EXECUTION_STATUS = "NOT EXECUTED — USER DECISION REQUIRED"
NOT_BACKTESTED = (
    "Experimental research signal — the strategy has NOT been validated "
    "through historical backtesting and is not a guarantee of future returns."
)

STRATEGY_NAME = "trend-follow-baseline"
STRATEGY_VERSION = "0.1.0"


class StrategyConfig(BaseModel):
    """Validated baseline strategy + risk configuration."""

    strategy_name: str = STRATEGY_NAME
    strategy_version: str = STRATEGY_VERSION
    # Entry thresholds
    rsi_min: float = 50.0
    rsi_overbought: float = 70.0
    require_macd: bool = True
    require_volume_confirm: bool = False
    volume_min_ratio: float = 1.2
    min_bars: int = 50
    # Exit triggers (evaluated only when a position is supplied)
    exit_on_trend_break: bool = True
    exit_on_macd_cross_down: bool = True
    exit_rsi_floor: float | None = 30.0
    # Risk limits
    max_position_pct: float = 5.0
    max_total_exposure_pct: float = 25.0
    max_concurrent_positions: int = 10
    max_risk_per_trade_pct: float = 1.0
    max_atr_pct: float = 10.0
    atr_stop_mult: float = 2.0

    @field_validator("strategy_name")
    @classmethod
    def _non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("strategy_name must be non-empty")
        return v.strip()

    def validate_semantics(self) -> "StrategyConfig":
        problems: list[str] = []
        if not (0 <= self.rsi_min < self.rsi_overbought <= 100):
            problems.append(
                f"require 0 <= rsi_min < rsi_overbought <= 100 "
                f"(got {self.rsi_min}, {self.rsi_overbought})"
            )
        if self.exit_rsi_floor is not None and not (0 <= self.exit_rsi_floor <= 100):
            problems.append(f"exit_rsi_floor must be within 0..100 (got {self.exit_rsi_floor})")
        for name in ("max_position_pct", "max_total_exposure_pct", "max_risk_per_trade_pct",
                     "max_atr_pct"):
            if not (0 < getattr(self, name) <= 100):
                problems.append(f"{name} must be within (0, 100] (got {getattr(self, name)})")
        if self.max_concurrent_positions < 1:
            problems.append("max_concurrent_positions must be >= 1")
        if self.atr_stop_mult <= 0:
            problems.append("atr_stop_mult must be > 0")
        if self.volume_min_ratio <= 0:
            problems.append("volume_min_ratio must be > 0")
        if self.min_bars < 1:
            problems.append("min_bars must be >= 1")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @classmethod
    def from_app_config(cls, cfg: dict[str, Any]) -> "StrategyConfig":
        """Build from config.yaml sections: strategy/entry/exit + risk."""
        strat = dict(cfg.get("strategy", {}))
        entry = dict(strat.pop("entry", {}))
        exit_ = dict(strat.pop("exit", {}))
        risk = dict(cfg.get("risk", {}))
        merged: dict[str, Any] = {**entry, **exit_, **risk}
        # Map config key names to model fields.
        keymap = {
            "name": "strategy_name",
            "version": "strategy_version",
            "exit_trend_break": "exit_on_trend_break",
            "exit_macd_cross_down": "exit_on_macd_cross_down",
        }
        for old, new in keymap.items():
            if old in strat:
                merged[new] = strat.pop(old)
        merged.update({k: v for k, v in strat.items()
                       if k in cls.model_fields and k not in merged})
        obj = cls(**{k: v for k, v in merged.items() if k in cls.model_fields})
        return obj.validate_semantics()


class Position(BaseModel):
    """Explicitly user-supplied existing holding. Never fabricated."""

    symbol: str
    exchange: Literal["NSE", "BSE"] = "NSE"
    entry_price: float = Field(gt=0)
    quantity: float = Field(gt=0)
    entry_timestamp: datetime

    @field_validator("symbol")
    @classmethod
    def _upper(cls, v: str) -> str:
        v = v.strip().upper()
        if not v:
            raise ValueError("symbol must be non-empty")
        return v


class PortfolioContext(BaseModel):
    """Optional portfolio snapshot. Missing fields stay NOT EVALUATED."""

    available_capital: float | None = None
    current_exposure_pct: float | None = None
    open_positions_count: int | None = None

    @field_validator("available_capital", "current_exposure_pct")
    @classmethod
    def _non_negative(cls, v: float | None) -> float | None:
        if v is not None and v < 0:
            raise ValueError("portfolio values must be >= 0")
        return v

    @field_validator("open_positions_count")
    @classmethod
    def _non_negative_int(cls, v: int | None) -> int | None:
        if v is not None and v < 0:
            raise ValueError("open_positions_count must be >= 0")
        return v


class ConditionResult(BaseModel):
    name: str
    passed: bool
    mandatory: bool = True
    detail: str = ""


class RiskCheckResult(BaseModel):
    name: str
    passed: bool
    evaluated: bool = True  # False -> NOT EVALUATED (missing inputs)
    detail: str = ""


class SignalResult(BaseModel):
    symbol: str
    exchange: str = "NSE"
    signal: Signal
    strategy_name: str = STRATEGY_NAME
    strategy_version: str = STRATEGY_VERSION
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    market_data_timestamp: datetime | None = None
    data_source: str = ""
    data_freshness: str = "no data"
    indicators: dict[str, float | None] = Field(default_factory=dict)
    conditions_passed: list[ConditionResult] = Field(default_factory=list)
    conditions_failed: list[ConditionResult] = Field(default_factory=list)
    risk_checks: list[RiskCheckResult] = Field(default_factory=list)
    rule_completion: float = 0.0  # fraction of mandatory entry rules passing
    rule_count: str = "0/0"  # e.g. "4/6 mandatory entry rules passed"
    illustrative_qty: int | None = None  # estimate only, never an order
    reason: str = ""
    explanation: str = ""
    warnings: list[str] = Field(default_factory=list)
    disclaimer: str = NOT_BACKTESTED
    execution_status: Literal["NOT EXECUTED — USER DECISION REQUIRED"] = (
        "NOT EXECUTED — USER DECISION REQUIRED"
    )

    def to_signal_payload(self) -> dict[str, Any]:
        """Canonical dict for the existing `signals` table (dedupe-friendly)."""
        return {
            "instrument": self.symbol,
            "exchange": self.exchange,
            "signal": self.signal,
            "strategy": self.strategy_name,
            "strategy_version": self.strategy_version,
            "analysis_timestamp": self.evaluated_at.isoformat(),
            "data_source": self.data_source,
            "market_data_timestamp": (
                self.market_data_timestamp.isoformat()
                if self.market_data_timestamp else ""
            ),
            "rule_completion": self.rule_completion,
            "rule_count": self.rule_count,
            "conditions_passed": [c.name for c in self.conditions_passed],
            "conditions_failed": [c.name for c in self.conditions_failed],
            "risk_checks": [
                {"name": r.name, "passed": r.passed, "evaluated": r.evaluated,
                 "detail": r.detail} for r in self.risk_checks
            ],
            "indicators": dict(self.indicators),
            "reason": self.reason,
            "warnings": self.warnings,
        }
