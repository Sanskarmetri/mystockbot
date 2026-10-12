"""Market-data package: provider interface + Stooq + service."""
from src.marketdata.base import MarketDataProvider, ProviderResult
from src.marketdata.stooq import StooqProvider
from src.marketdata.service import fetch_and_store

__all__ = ["MarketDataProvider", "ProviderResult", "StooqProvider", "fetch_and_store"]
