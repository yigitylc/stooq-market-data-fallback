from __future__ import annotations

import importlib

import pandas as pd
import pytest

from stooq_market_data_fallback import clear_price_cache, get_price_history
from stooq_market_data_fallback.providers.yfinance_provider import (
    YFINANCE_ADJUSTED_PRICE_BASIS,
    YFinanceProvider,
)
from stooq_market_data_fallback.types import MarketDataError, ProviderFetchError


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open": [100.0],
            "high": [101.0],
            "low": [99.0],
            "close": [100.5],
            "volume": [1000],
        },
        index=pd.to_datetime(["2024-01-02"]),
    )


class YFinanceSuccess:
    def __init__(self) -> None:
        self.called = False

    def fetch(self, symbol, *, start=None, end=None, interval="1d"):
        self.called = True
        return _frame(), YFINANCE_ADJUSTED_PRICE_BASIS


class YFinanceFailure:
    def __init__(self, status: str = "empty") -> None:
        self.status = status

    def fetch(self, symbol, *, start=None, end=None, interval="1d"):
        raise ProviderFetchError(self.status, "yfinance failed in test")


class StooqSuccess:
    def __init__(self) -> None:
        self.called = False
        self.provider_symbol = None

    def fetch(self, provider_symbol, *, start=None, end=None, interval="1d"):
        self.called = True
        self.provider_symbol = provider_symbol
        return _frame()


class StooqFailure:
    def fetch(self, provider_symbol, *, start=None, end=None, interval="1d"):
        raise ProviderFetchError("empty", "stooq failed in test")


def setup_function():
    clear_price_cache()


def test_yfinance_success_does_not_call_stooq():
    yf = YFinanceSuccess()
    stooq = StooqSuccess()
    result = get_price_history(
        "NVDA",
        yfinance_provider=yf,
        stooq_provider=stooq,
        cache=None,
    )
    assert yf.called
    assert not stooq.called
    assert result.provider == "yfinance"
    assert result.price_basis == "yfinance_adjusted_close"


def test_yfinance_empty_calls_stooq_fallback():
    stooq = StooqSuccess()
    result = get_price_history(
        "NVDA",
        yfinance_provider=YFinanceFailure("empty"),
        stooq_provider=stooq,
        cache=None,
    )
    assert stooq.called
    assert stooq.provider_symbol == "nvda.us"
    assert result.provider == "stooq"
    assert result.price_basis == "stooq_close"


def test_both_providers_fail_raises_clean_structured_error():
    with pytest.raises(MarketDataError) as excinfo:
        get_price_history(
            "NVDA",
            yfinance_provider=YFinanceFailure("empty"),
            stooq_provider=StooqFailure(),
            cache=None,
        )
    error = excinfo.value
    assert "All configured providers failed" in str(error)
    assert [attempt.provider for attempt in error.attempted_providers] == [
        "yfinance",
        "stooq",
    ]


def test_missing_yfinance_import_falls_back_gracefully(monkeypatch):
    original_import_module = importlib.import_module

    def fake_import_module(name):
        if name == "yfinance":
            raise ImportError("missing yfinance")
        return original_import_module(name)

    monkeypatch.setattr(
        "stooq_market_data_fallback.providers.yfinance_provider.importlib.import_module",
        fake_import_module,
    )
    stooq = StooqSuccess()
    result = get_price_history(
        "NVDA",
        yfinance_provider=YFinanceProvider(),
        stooq_provider=stooq,
        cache=None,
    )
    assert result.provider == "stooq"
    assert result.provider_symbol == "nvda.us"
    assert result.attempted_providers[0].status == "unavailable"
