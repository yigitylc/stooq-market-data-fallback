from __future__ import annotations

import csv

from stooq_market_data_fallback.symbols.catalog import (
    BANNED_RUNTIME_ASSET_CLASSES,
    RUNTIME_FIELDS,
    load_runtime_catalog,
    packaged_catalog_path,
)


def test_packaged_runtime_catalog_contract():
    path = packaged_catalog_path()
    assert path.exists()

    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == RUNTIME_FIELDS
        assert len(reader.fieldnames or []) == 13
        rows = list(reader)

    assert rows
    assert not {row["asset_class"] for row in rows} & BANNED_RUNTIME_ASSET_CLASSES
    assert all(row["provider_symbol"].strip() for row in rows)
    assert all(row["display_symbol"].strip() for row in rows)


def test_expected_us_symbols_available_when_present_in_source_catalog():
    catalog = load_runtime_catalog()
    expected = {
        "nvda.us": "NVDA",
        "aapl.us": "AAPL",
        "spy.us": "SPY",
        "qqq.us": "QQQ",
    }
    for provider_symbol, display_symbol in expected.items():
        entry = catalog.exact_provider(provider_symbol)
        assert entry is not None
        assert entry.display_symbol == display_symbol
        assert entry.asset_class in {"equity", "etf"}
        assert entry.country == "US"
