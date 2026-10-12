"""Provider error types. All failures are explicit — never silent."""
from __future__ import annotations


class ProviderError(Exception):
    """Base class for market-data provider failures."""


class NetworkError(ProviderError):
    pass


class RateLimitError(ProviderError):
    pass


class SymbolNotFoundError(ProviderError):
    pass


class EmptyResponseError(ProviderError):
    pass


class BlockedError(ProviderError):
    """Server returned a bot-check/HTML page instead of data (HTTP 200)."""
