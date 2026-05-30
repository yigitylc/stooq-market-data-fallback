from __future__ import annotations

from pathlib import Path

import pytest

from stooq_market_data_fallback.providers.stooq_provider import StooqProvider, parse_stooq_csv
from stooq_market_data_fallback.types import UnsupportedIntervalError

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_parse_stooq_csv_fixture():
    frame = parse_stooq_csv((FIXTURES / "stooq_daily_sample.csv").read_text())
    assert list(frame.columns) == ["open", "high", "low", "close", "volume"]
    assert len(frame) == 2
    assert frame.iloc[0]["close"] == 104.0


def test_stooq_provider_rejects_non_daily_interval_before_fetching():
    provider = StooqProvider()
    with pytest.raises(UnsupportedIntervalError):
        provider.fetch("nvda.us", interval="1h")
