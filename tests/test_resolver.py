from __future__ import annotations

import pytest

from stooq_market_data_fallback.symbols.catalog import (
    BANNED_RUNTIME_ASSET_CLASSES,
    load_runtime_catalog,
)
from stooq_market_data_fallback.symbols.resolver import normalize_query, resolve_symbol


@pytest.mark.parametrize(
    ("raw", "provider_symbol"),
    [
        ("NVDA", "nvda.us"),
        ("nvda.us", "nvda.us"),
        ("AAPL", "aapl.us"),
        ("SPY", "spy.us"),
        ("QQQ", "qqq.us"),
        ("USDJPY", "usdjpy"),
        ("USD/JPY", "usdjpy"),
        ("USDJPY=X", "usdjpy"),
    ],
)
def test_resolver_normalization(raw, provider_symbol):
    result = resolve_symbol(raw)
    assert result.status == "match"
    assert result.candidates[0].provider_symbol == provider_symbol


def test_normalize_query_collapses_spaces_and_case():
    assert normalize_query("  Usd Jpy =X ") == "usdjpy=x"


def test_banned_asset_classes_are_not_loaded_for_runtime_resolution():
    catalog = load_runtime_catalog()
    assert not {entry.asset_class for entry in catalog.entries} & BANNED_RUNTIME_ASSET_CLASSES


def test_ambiguous_symbol_exposes_candidates_instead_of_guessing():
    result = resolve_symbol("DAX")
    assert result.status == "ambiguous"
    provider_symbols = {candidate.provider_symbol for candidate in result.candidates}
    assert "^dax" in provider_symbols
    assert "dax.us" in provider_symbols
