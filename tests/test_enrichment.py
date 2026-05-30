"""Tests for scripts/enrich_stooq_metadata.py — parser only, no network."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from enrich_stooq_metadata import (  # noqa: E402
    OUTPUT_FIELDS,
    STATUS_NOT_FOUND,
    STATUS_PARSE_FAILED,
    STATUS_VERIFIED,
    _name_from_title,
    build_url,
    parse_quote_page,
    stratified_sample,
)

FIXTURES = ROOT / "tests" / "fixtures"


def _load(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_vi_f_parses_to_sp500_vix_cboe():
    html = _load("stooq_vi_f.html")
    parsed = parse_quote_page(html, "vi.f")
    assert parsed["verification_status"] == STATUS_VERIFIED
    assert parsed["verified_name"] == "S&P 500 VIX - CBOE", parsed
    assert parsed["stooq_quote_title"].startswith("VI.F (-3.75%) - S&P 500 VIX - CBOE - Stooq")


def test_not_found_page_yields_status_not_found_without_invented_name():
    html = _load("stooq_not_found.html")
    parsed = parse_quote_page(html, "zzzz")
    assert parsed["verification_status"] == STATUS_NOT_FOUND
    assert parsed["verified_name"] == ""


def test_parse_failed_when_title_is_only_ticker():
    html = "<html><head><title>VI.F</title></head><body></body></html>"
    parsed = parse_quote_page(html, "vi.f")
    assert parsed["verification_status"] == STATUS_PARSE_FAILED
    assert parsed["verified_name"] == ""


def test_legacy_title_format_still_parses():
    html = _load("stooq_legacy_format.html")
    parsed = parse_quote_page(html, "aapl.us")
    assert parsed["verification_status"] == STATUS_VERIFIED
    assert parsed["verified_name"] == "Apple Inc"


def test_empty_html_is_parse_failed_not_verified():
    parsed = parse_quote_page("", "vi.f")
    assert parsed["verification_status"] == STATUS_PARSE_FAILED
    assert parsed["verified_name"] == ""


@pytest.mark.parametrize(
    "title,ps,expected",
    [
        ("VI.F (-3.75%) - S&P 500 VIX - CBOE - Stooq", "vi.f", "S&P 500 VIX - CBOE"),
        ("AAPL.US (+1.23%) - Apple Inc - NASDAQ - Stooq", "aapl.us", "Apple Inc - NASDAQ"),
        ("EURUSD (0.00%) - EUR/USD - Forex - Stooq", "eurusd", "EUR/USD - Forex"),
        ("Stooq - Apple Inc (AAPL.US)", "aapl.us", "Apple Inc"),
        # Edge: ticker-only title — must NOT become verified.
        ("VI.F", "vi.f", ""),
        # Edge: bare "Stooq" — must NOT become verified.
        ("Stooq", "anything", ""),
        # Edge: hyphens inside the name must be preserved.
        ("BRK-B.US (0.00%) - Berkshire Hathaway Inc - Class B - NYSE - Stooq", "brk-b.us",
         "Berkshire Hathaway Inc - Class B - NYSE"),
    ],
)
def test_name_from_title_table(title, ps, expected):
    assert _name_from_title(title, ps.lower()) == expected


def test_output_fields_contract():
    # Guard that the script's CSV schema stays stable so downstream QA
    # asserts and the doc table do not silently drift.
    assert OUTPUT_FIELDS == [
        "provider_symbol",
        "original_asset_class",
        "original_confidence",
        "source_url",
        "fetched_at",
        "stooq_quote_title",
        "verified_name",
        "market_category",
        "verification_status",
        "confidence_after_enrichment",
        "notes",
    ]


def test_build_url_quotes_specials():
    assert build_url("vi.f") == "https://stooq.com/q/?s=vi.f"
    assert build_url("^dji") == "https://stooq.com/q/?s=%5Edji"
    assert build_url("eur/usd") == "https://stooq.com/q/?s=eur%2Fusd"


def test_forced_include_not_in_catalog_becomes_synthetic_row():
    catalog = [
        {"provider_symbol": "a.us", "asset_class": "equity", "confidence": "medium"},
        {"provider_symbol": "b.b", "asset_class": "bond", "confidence": "low"},
    ]
    selected = stratified_sample(catalog, classes=["bond"], per_class=1, include=["vi.f"])
    syms = [r["provider_symbol"] for r in selected]
    assert "vi.f" in syms, syms
    synthetic = next(r for r in selected if r["provider_symbol"] == "vi.f")
    assert synthetic["asset_class"] == ""
    assert synthetic["confidence"] == ""


def test_stratified_sample_caps_per_class_and_is_deterministic():
    catalog = [
        {"provider_symbol": f"{c}{i:03d}", "asset_class": c, "confidence": "low"}
        for c in ("bond", "macro")
        for i in range(50)
    ]
    selected = stratified_sample(catalog, classes=["bond", "macro"], per_class=5, include=[])
    syms = [r["provider_symbol"] for r in selected]
    assert len(syms) == 10
    # Alphabetical first-5 per class
    assert syms[:5] == ["bond000", "bond001", "bond002", "bond003", "bond004"]
    assert syms[5:] == ["macro000", "macro001", "macro002", "macro003", "macro004"]
