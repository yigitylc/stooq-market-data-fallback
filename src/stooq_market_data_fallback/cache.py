from __future__ import annotations

from dataclasses import dataclass

from .types import PriceHistory


@dataclass(frozen=True)
class CacheKey:
    symbol: str
    start: str | None
    end: str | None
    interval: str
    preferred_provider: str


class MemoryPriceCache:
    """Small in-process cache for repeated dashboard calls."""

    def __init__(self) -> None:
        self._items: dict[CacheKey, PriceHistory] = {}

    def get(self, key: CacheKey) -> PriceHistory | None:
        return self._items.get(key)

    def set(self, key: CacheKey, value: PriceHistory) -> None:
        self._items[key] = value

    def clear(self) -> None:
        self._items.clear()


DEFAULT_CACHE = MemoryPriceCache()
