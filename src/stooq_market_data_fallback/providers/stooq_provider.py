from __future__ import annotations

from io import StringIO
from urllib.parse import quote
from urllib.request import urlopen

import pandas as pd

from ..types import ProviderFetchError, UnsupportedIntervalError

STOOQ_DAILY_PRICE_BASIS = "stooq_close"
STOOQ_DAILY_URL = "https://stooq.com/q/d/l/?s={provider_symbol}&i=d"
OHLCV_COLUMNS = ["open", "high", "low", "close", "volume"]


def parse_stooq_csv(csv_text: str) -> pd.DataFrame:
    text = csv_text.strip()
    if not text:
        raise ProviderFetchError("empty", "Stooq returned an empty response.")

    frame = pd.read_csv(StringIO(text))
    frame.columns = [str(col).strip().lower() for col in frame.columns]
    required = {"date", "open", "high", "low", "close"}
    if not required.issubset(set(frame.columns)):
        raise ProviderFetchError("parse_error", "Stooq CSV did not contain OHLC columns.")

    if "volume" not in frame.columns:
        frame["volume"] = pd.NA

    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame = frame.dropna(subset=["date"])
    if frame.empty:
        raise ProviderFetchError("empty", "Stooq returned no dated rows.")

    for column in OHLCV_COLUMNS:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")

    frame = frame.set_index("date").sort_index()
    frame.index.name = "date"
    frame = frame[OHLCV_COLUMNS]
    frame = frame.dropna(subset=["open", "high", "low", "close"], how="all")
    if frame.empty:
        raise ProviderFetchError("empty", "Stooq returned no usable OHLCV rows.")
    return frame


def _filter_dates(
    frame: pd.DataFrame,
    start: str | None,
    end: str | None,
) -> pd.DataFrame:
    out = frame
    if start:
        out = out[out.index >= pd.Timestamp(start)]
    if end:
        out = out[out.index <= pd.Timestamp(end)]
    if out.empty:
        raise ProviderFetchError("empty", "Stooq returned no rows in the requested range.")
    return out


class StooqProvider:
    price_basis = STOOQ_DAILY_PRICE_BASIS

    def __init__(self, timeout: int = 15) -> None:
        self.timeout = timeout

    def build_url(self, provider_symbol: str) -> str:
        return STOOQ_DAILY_URL.format(provider_symbol=quote(provider_symbol, safe=".^"))

    def fetch_csv(self, provider_symbol: str) -> str:
        url = self.build_url(provider_symbol)
        with urlopen(url, timeout=self.timeout) as response:  # noqa: S310
            return response.read().decode("utf-8")

    def fetch(
        self,
        provider_symbol: str,
        *,
        start: str | None = None,
        end: str | None = None,
        interval: str = "1d",
    ) -> pd.DataFrame:
        if interval != "1d":
            raise UnsupportedIntervalError(
                "Stooq fallback supports daily OHLCV only.",
            )
        try:
            frame = parse_stooq_csv(self.fetch_csv(provider_symbol))
            return _filter_dates(frame, start, end)
        except UnsupportedIntervalError:
            raise
        except ProviderFetchError:
            raise
        except Exception as exc:  # pragma: no cover - network errors vary
            raise ProviderFetchError("error", f"Stooq fetch failed: {exc}") from exc
