from __future__ import annotations

import importlib

import pandas as pd

from ..types import ProviderFetchError

YFINANCE_ADJUSTED_PRICE_BASIS = "yfinance_adjusted_close"
YFINANCE_CLOSE_PRICE_BASIS = "yfinance_close"
OHLCV_COLUMNS = ["open", "high", "low", "close", "volume"]


def _import_yfinance():
    try:
        return importlib.import_module("yfinance")
    except ImportError as exc:
        raise ProviderFetchError(
            "unavailable",
            "yfinance is not installed. Install with "
            "stooq-market-data-fallback[yfinance].",
        ) from exc


def _standardize_yfinance_frame(frame: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    if frame is None or frame.empty:
        raise ProviderFetchError("empty", "yfinance returned no rows.")

    out = frame.copy()
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = [
            "_".join(str(part) for part in col if part != "").strip()
            for col in out.columns
        ]

    column_map = {str(col).strip().lower(): col for col in out.columns}
    required = {"open", "high", "low", "close"}
    if not required.issubset(column_map):
        raise ProviderFetchError("parse_error", "yfinance did not return OHLC columns.")

    price_basis = YFINANCE_CLOSE_PRICE_BASIS
    close_source = column_map["close"]
    if "adj close" in column_map:
        close_source = column_map["adj close"]
        price_basis = YFINANCE_ADJUSTED_PRICE_BASIS

    standardized = pd.DataFrame(index=pd.to_datetime(out.index))
    standardized.index.name = "date"
    standardized["open"] = pd.to_numeric(out[column_map["open"]], errors="coerce")
    standardized["high"] = pd.to_numeric(out[column_map["high"]], errors="coerce")
    standardized["low"] = pd.to_numeric(out[column_map["low"]], errors="coerce")
    standardized["close"] = pd.to_numeric(out[close_source], errors="coerce")
    if "volume" in column_map:
        standardized["volume"] = pd.to_numeric(out[column_map["volume"]], errors="coerce")
    else:
        standardized["volume"] = pd.NA

    standardized = standardized.sort_index()[OHLCV_COLUMNS]
    standardized = standardized.dropna(subset=["open", "high", "low", "close"], how="all")
    if standardized.empty:
        raise ProviderFetchError("empty", "yfinance returned no usable OHLCV rows.")
    return standardized, price_basis


class YFinanceProvider:
    def fetch(
        self,
        symbol: str,
        *,
        start: str | None = None,
        end: str | None = None,
        interval: str = "1d",
    ) -> tuple[pd.DataFrame, str]:
        yf = _import_yfinance()
        try:
            ticker = yf.Ticker(symbol)
            frame = ticker.history(
                start=start,
                end=end,
                interval=interval,
                auto_adjust=False,
            )
            return _standardize_yfinance_frame(frame)
        except ProviderFetchError:
            raise
        except Exception as exc:
            raise ProviderFetchError("error", f"yfinance fetch failed: {exc}") from exc
