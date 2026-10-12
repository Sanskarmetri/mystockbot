"""Pydantic models for validation. Deterministic, no AI overrides."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

SignalType = Literal["BUY", "SELL", "HOLD", "NO-TRADE"]
EXECUTION_STATUS = "NOT EXECUTED — USER DECISION REQUIRED"


class Instrument(BaseModel):
    symbol: str = Field(min_length=1)
    exchange: Literal["NSE", "BSE"] = "NSE"

    @field_validator("symbol")
    @classmethod
    def upper_symbol(cls, v: str) -> str:
        v = v.strip().upper()
        if not v:
            raise ValueError("symbol must be non-empty")
        return v


class PriceBar(BaseModel):
    symbol: str
    exchange: Literal["NSE", "BSE"] = "NSE"
    timestamp: datetime
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)
    volume: int = Field(ge=0)
    source: str = Field(min_length=1)
    frequency: str = Field(default="1d", min_length=1)

    @model_validator(mode="after")
    def check_ohlc(self) -> "PriceBar":
        if self.high < self.low:
            raise ValueError("high must be >= low")
        if not (self.low <= self.open <= self.high):
            raise ValueError("open outside low-high range")
        if not (self.low <= self.close <= self.high):
            raise ValueError("close outside low-high range")
        return self


class SignalReport(BaseModel):
    """Matches spec §8 recommendation format."""

    instrument: str
    exchange: Literal["NSE", "BSE"] = "NSE"
    analysis_timestamp: datetime
    data_source: str
    data_freshness: str
    market_conditions: str = ""
    strategy: str
    strategy_version: str
    signal: SignalType
    supporting_evidence: list[str] = Field(default_factory=list)
    entry_condition: str = ""
    invalidation_condition: str = ""
    exit_target: str = ""
    expected_holding_period: str = ""
    estimated_costs: str = ""
    position_size_notes: str = ""
    potential_loss: str = ""
    key_risks: str = ""
    invalidation_reasons: str = ""
    reason: str = ""
    data_quality_warnings: str = ""
    execution_status: Literal["NOT EXECUTED — USER DECISION REQUIRED"] = (
        "NOT EXECUTED — USER DECISION REQUIRED"
    )

    @field_validator("instrument")
    @classmethod
    def upper_instrument(cls, v: str) -> str:
        v = v.strip().upper()
        if not v:
            raise ValueError("instrument must be non-empty")
        return v


def make_no_trade(
    instrument: str,
    exchange: str = "NSE",
    strategy: str = "placeholder-no-trade",
    strategy_version: str = "0.1.0",
    reason: str = "Phase 1: analysis engine not yet implemented.",
    data_source: str = "not-configured",
) -> SignalReport:
    """Phase 1 helper: every recommendation is NO-TRADE by construction."""
    now = datetime.now().astimezone()
    return SignalReport(
        instrument=instrument,
        exchange=exchange,  # type: ignore[arg-type]
        analysis_timestamp=now,
        data_source=data_source,
        data_freshness="stale — no live feed in Phase 1",
        market_conditions="unknown — market engine not implemented",
        strategy=strategy,
        strategy_version=strategy_version,
        signal="NO-TRADE",
        supporting_evidence=[],
        reason=reason,
        data_quality_warnings="No validated market data in Phase 1.",
    )
