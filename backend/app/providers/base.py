from __future__ import annotations

from abc import ABC, abstractmethod

from app.engine.candle_builder import CandleAggregator
from app.models import ProviderId, ProviderStatus


class MarketDataProvider(ABC):
    provider_id: ProviderId

    def __init__(self, aggregator: CandleAggregator) -> None:
        self._aggregator = aggregator

    @abstractmethod
    async def connect(self) -> None:
        """Authenticate, load NSE EQ universe, and begin streaming ticks."""

    @abstractmethod
    async def disconnect(self) -> None:
        """Stop streaming and clean up connections."""

    @abstractmethod
    def status(self) -> ProviderStatus:
        """Return current connection & universe status."""

    def ensure_circuits(self, symbols: list[str]) -> None:
        """Optional hook to lazy-fetch circuit limits for candidate symbols."""
        return None
