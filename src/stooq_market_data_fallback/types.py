from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import pandas as pd

ResolveStatus = Literal["match", "ambiguous", "no_match", "blocked_low_confidence"]
MatchKind = Literal["exact_provider", "exact_alias", "normalized", "suggested"]


@dataclass(frozen=True)
class CatalogEntry:
    provider: str
    provider_symbol: str
    display_symbol: str
    name: str
    asset_class: str
    subclass: str
    country: str
    exchange: str
    alias_1: str
    alias_2: str
    alias_3: str
    confidence: str
    notes: str

    def aliases(self) -> tuple[tuple[str, str], ...]:
        return tuple(
            (field_name, value)
            for field_name, value in (
                ("display_symbol", self.display_symbol),
                ("alias_1", self.alias_1),
                ("alias_2", self.alias_2),
                ("alias_3", self.alias_3),
            )
            if value
        )


@dataclass(frozen=True)
class ResolveCandidate:
    provider_symbol: str
    display_symbol: str
    name: str
    asset_class: str
    subclass: str
    country: str
    exchange: str
    confidence: str
    notes: str
    matched_via: str


@dataclass(frozen=True)
class ResolveResult:
    status: ResolveStatus
    candidates: tuple[ResolveCandidate, ...] = ()
    match_kind: MatchKind | None = None
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProviderAttempt:
    provider: str
    provider_symbol: str | None
    status: str
    message: str = ""


@dataclass(frozen=True)
class PriceHistory:
    data: pd.DataFrame
    provider: str
    provider_symbol: str
    input_symbol: str
    price_basis: str
    interval: str
    attempted_providers: tuple[ProviderAttempt, ...] = field(default_factory=tuple)


class MarketDataError(RuntimeError):
    """Base public runtime error with structured provider diagnostics."""

    def __init__(
        self,
        message: str,
        *,
        attempted_providers: tuple[ProviderAttempt, ...] = (),
        candidates: tuple[ResolveCandidate, ...] = (),
    ) -> None:
        super().__init__(message)
        self.attempted_providers = attempted_providers
        self.candidates = candidates


class SymbolResolutionError(MarketDataError):
    """Raised when a symbol cannot be deterministically resolved."""


class AmbiguousSymbolError(SymbolResolutionError):
    """Raised when a symbol maps to multiple provider symbols."""


class UnsupportedIntervalError(MarketDataError):
    """Raised when a provider cannot support the requested interval."""


class ProviderFetchError(RuntimeError):
    """Internal provider error used before public fallback handling."""

    def __init__(self, status: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
