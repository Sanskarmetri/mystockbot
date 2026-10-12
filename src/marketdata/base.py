"""Provider interface. App logic depends on this, not on Stooq specifics."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol

from src.validation import PriceBar


@dataclass
class ProviderResult:
    bars: list[PriceBar] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    source: str = ""
    retrieved_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class MarketDataProvider(Protocol):
    name: str

    def get_history(
        self,
        symbol: str,
        exchange: str = "NSE",
        frequency: str = "1d",
        lookback_days: int = 90,
    ) -> ProviderResult:
        ...
