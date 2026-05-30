from __future__ import annotations

from .cache import DEFAULT_CACHE, CacheKey, MemoryPriceCache
from .providers.stooq_provider import STOOQ_DAILY_PRICE_BASIS, StooqProvider
from .providers.yfinance_provider import YFinanceProvider
from .symbols.resolver import resolve_symbol
from .types import (
    AmbiguousSymbolError,
    MarketDataError,
    PriceHistory,
    ProviderAttempt,
    ProviderFetchError,
    SymbolResolutionError,
    UnsupportedIntervalError,
)


def clear_price_cache() -> None:
    DEFAULT_CACHE.clear()


def _with_attempts(
    history: PriceHistory,
    attempts: list[ProviderAttempt],
) -> PriceHistory:
    return PriceHistory(
        data=history.data,
        provider=history.provider,
        provider_symbol=history.provider_symbol,
        input_symbol=history.input_symbol,
        price_basis=history.price_basis,
        interval=history.interval,
        attempted_providers=tuple(attempts),
    )


def _fetch_yfinance(
    symbol: str,
    *,
    start: str | None,
    end: str | None,
    interval: str,
    provider: YFinanceProvider,
    attempts: list[ProviderAttempt],
) -> PriceHistory | None:
    try:
        frame, price_basis = provider.fetch(
            symbol,
            start=start,
            end=end,
            interval=interval,
        )
    except ProviderFetchError as exc:
        attempts.append(ProviderAttempt("yfinance", symbol, exc.status, exc.message))
        return None

    attempts.append(ProviderAttempt("yfinance", symbol, "success", ""))
    return PriceHistory(
        data=frame,
        provider="yfinance",
        provider_symbol=symbol,
        input_symbol=symbol,
        price_basis=price_basis,
        interval=interval,
        attempted_providers=tuple(attempts),
    )


def _fetch_stooq(
    symbol: str,
    *,
    start: str | None,
    end: str | None,
    interval: str,
    provider: StooqProvider,
    attempts: list[ProviderAttempt],
) -> PriceHistory | None:
    if interval != "1d":
        attempts.append(
            ProviderAttempt(
                "stooq",
                None,
                "unsupported_interval",
                "Stooq fallback supports daily OHLCV only.",
            )
        )
        raise UnsupportedIntervalError(
            "Stooq fallback supports daily OHLCV only.",
            attempted_providers=tuple(attempts),
        )

    resolved = resolve_symbol(symbol)
    if resolved.status == "ambiguous":
        attempts.append(
            ProviderAttempt("stooq", None, "ambiguous", "; ".join(resolved.warnings))
        )
        raise AmbiguousSymbolError(
            f"Symbol '{symbol}' resolves to multiple Stooq candidates.",
            attempted_providers=tuple(attempts),
            candidates=resolved.candidates,
        )
    if resolved.status != "match" or not resolved.candidates:
        attempts.append(
            ProviderAttempt(
                "stooq",
                None,
                resolved.status,
                "; ".join(resolved.warnings) or "No deterministic Stooq match.",
            )
        )
        raise SymbolResolutionError(
            f"Symbol '{symbol}' could not be resolved for Stooq fallback.",
            attempted_providers=tuple(attempts),
            candidates=resolved.candidates,
        )

    provider_symbol = resolved.candidates[0].provider_symbol
    try:
        frame = provider.fetch(
            provider_symbol,
            start=start,
            end=end,
            interval=interval,
        )
    except UnsupportedIntervalError:
        raise
    except ProviderFetchError as exc:
        attempts.append(ProviderAttempt("stooq", provider_symbol, exc.status, exc.message))
        return None

    attempts.append(ProviderAttempt("stooq", provider_symbol, "success", ""))
    return PriceHistory(
        data=frame,
        provider="stooq",
        provider_symbol=provider_symbol,
        input_symbol=symbol,
        price_basis=STOOQ_DAILY_PRICE_BASIS,
        interval=interval,
        attempted_providers=tuple(attempts),
    )


def get_price_history(
    symbol: str,
    start: str | None = None,
    end: str | None = None,
    interval: str = "1d",
    preferred_provider: str = "yfinance",
    fallback: bool = True,
    *,
    yfinance_provider: YFinanceProvider | None = None,
    stooq_provider: StooqProvider | None = None,
    cache: MemoryPriceCache | None = DEFAULT_CACHE,
) -> PriceHistory:
    """Fetch standardized OHLCV history with yfinance primary and Stooq fallback."""

    preferred = preferred_provider.strip().lower()
    if preferred not in {"yfinance", "stooq"}:
        raise MarketDataError(f"Unsupported preferred_provider: {preferred_provider}")

    attempts: list[ProviderAttempt] = []
    key = CacheKey(symbol, start, end, interval, preferred)
    if cache is not None:
        cached = cache.get(key)
        if cached is not None:
            cache_attempt = ProviderAttempt("local_cache", cached.provider_symbol, "hit", "")
            return _with_attempts(cached, [cache_attempt, *cached.attempted_providers])
        attempts.append(ProviderAttempt("local_cache", None, "miss", ""))

    yf_provider = yfinance_provider or YFinanceProvider()
    sq_provider = stooq_provider or StooqProvider()

    history: PriceHistory | None = None
    if preferred == "yfinance":
        history = _fetch_yfinance(
            symbol,
            start=start,
            end=end,
            interval=interval,
            provider=yf_provider,
            attempts=attempts,
        )
        if history is None and fallback:
            history = _fetch_stooq(
                symbol,
                start=start,
                end=end,
                interval=interval,
                provider=sq_provider,
                attempts=attempts,
            )
    else:
        history = _fetch_stooq(
            symbol,
            start=start,
            end=end,
            interval=interval,
            provider=sq_provider,
            attempts=attempts,
        )
        if history is None and fallback:
            history = _fetch_yfinance(
                symbol,
                start=start,
                end=end,
                interval=interval,
                provider=yf_provider,
                attempts=attempts,
            )

    if history is not None:
        history = _with_attempts(history, attempts)
        if cache is not None:
            cache.set(key, history)
        return history

    raise MarketDataError(
        f"All configured providers failed for '{symbol}'.",
        attempted_providers=tuple(attempts),
    )
