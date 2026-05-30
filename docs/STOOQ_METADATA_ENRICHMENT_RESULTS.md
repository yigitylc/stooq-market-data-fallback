# Stooq Metadata Enrichment — Phase 3 Results

Status: Phase-3 complete (2026-05-26).

This document records the outcome of the Phase-3 enrichment run against `https://stooq.com/q/?s=<provider_symbol>` for a stratified sample of 161 catalog rows. Process and parser are documented in `STOOQ_METADATA_ENRICHMENT.md`.

## 1. Headline result

| metric | value |
|---|---:|
| Sample size | 161 |
| Network fetches | 160 |
| Cache hits | 1 (`vi.f` from Gate-1 probe) |
| `verified` | **161 (100%)** |
| `not_found` | 0 |
| `parse_failed` | 0 |
| `http_error` | 0 |
| Wall-clock | 626.4 s (~10.4 min) |
| Output | `data/catalog/stooq_metadata_enriched_sample.csv` (28,472 bytes) |
| Invariant | 0 rows have a `verified_name` without `verification_status=verified` |

No early-stop trigger fired; robots.txt allowed `/q/` throughout the run.

## 2. Per-class outcomes

| `original_asset_class` | rows in sample | verified | example resolved name |
|---|---:|---:|---|
| `macro` | 30 | 30 | `U.S.: ADP Employment Change` (`adpeus.m`) |
| `bond` | 30 | 30 | `Austria 10-Year Government Bond Yield` (`10yaty.b`) |
| `money_market` | 27 | 27 | `BUBOR HUF 1M` (`huohuf1m`) — full table in `STOOQ_MONEY_MARKET_MAPPING.md` |
| `stooq_stock_index` | 13 | 13 | `Stooq Germany All Stocks Price Index` (`^_de`) |
| `index` | 30 | 30 | `AEX Index - Netherlands` (`^aex`) |
| `future` | 30 | 30 | `Nikkei 225 VI Future May 2026` (`161050015.jp`) |
| *(synthetic)* | 1 | 1 | `S&P 500 VIX - CBOE` (`vi.f`) |
| **total** | **161** | **161** | — |

## 3. Items resolved from `OPEN_QUESTIONS.md`

The Phase-1 list of high-priority unknowns shrank measurably:

- **Bond decoding.** The pattern `10y<country2>y.b` is "<Country> 10-Year Government Bond Yield". Tenor token (`10y`, `1m`, …) and country code (`at`, `au`, `be`, …) confirmed via Stooq titles.
- **Money-market decoding.** Five benchmark families across two currencies, fully decomposed in `STOOQ_MONEY_MARKET_MAPPING.md`.
- **Macro series codes.** Every probed macro series carried a published title (`<Country>: <Indicator>` shape). The 30-row sample is enough to write a verifiable lookup; full coverage of the remaining 796 macro rows is a future enrichment pass.
- **Stooq stock indices `^_xxx`.** Every `^_<country>` symbol maps to "Stooq <Country> All Stocks Price Index". The underscore prefix marks Stooq's composite indices, not the country-listed indices.
- **Futures naming.** Japanese contract codes (`161050015.jp` etc.) resolve to Nikkei-family futures with month/year embedded.

These resolutions should be reflected in the next revision of `docs/STOOQ_SYMBOL_TAXONOMY.md`.

## 4. Items still open

Tracked in `OPEN_QUESTIONS.md`. Items quote-page enrichment **cannot** resolve, restated for clarity:

- Adjusted vs unadjusted OHLCV semantics.
- Per-class update schedule and timezone.
- Tick size, contract specs (futures, options, CBBCs, DWs).
- Dividend / split handling.
- Intraday URL pattern (the `/q/?s=` URL serves a quote page, not raw intraday bars).
- `market_category` as a structured field. The last dash-segment of a title sometimes looks like an exchange (`CBOE`, `NASDAQ`), but for many rows it is part of the name (`S&P 500 VIX - CBOE` is the product, not a name + category split). Left blank by policy.
- The token `CI` on `plsplnci` (POLSTR PLN CI).
- The relationship between plain `POLSTR PLN` / `WIRON PLN` headline rows and their tenored siblings.

## 5. Artifacts produced by Phase 3

| path | content | status |
|---|---|---|
| `data/catalog/stooq_metadata_enriched_sample.csv` | 161 enrichment rows | created |
| `data/catalog/stooq_money_market_aliases.csv` | 27 money-market rows with structured aliases | created |
| `data/interim/stooq_html/` | cached HTML responses (gitignored) | populated |
| `docs/STOOQ_METADATA_ENRICHMENT.md` | process / parser documentation | Phase-3 Gate-1 |
| `docs/STOOQ_MONEY_MARKET_MAPPING.md` | money-market decomposition + alias policy | created |
| `docs/STOOQ_METADATA_ENRICHMENT_RESULTS.md` | this file | created |
| `scripts/enrich_stooq_metadata.py` | enrichment tool (stdlib only) | Phase-3 Gate-1 |
| `tests/test_enrichment.py` | 16-case parser + sampler test | Phase-3 Gate-1 |

## 6. Recommended next steps (none auto-applied)

1. **Roll resolved items back into `docs/STOOQ_SYMBOL_TAXONOMY.md`.** The bond, money-market, stooq_stock_index, and macro sections can move from "structural-only" to "verified, with citation to the Phase-3 sample".
2. **Re-run the catalog QA tests.** No catalog rows changed in Phase 3, so `tests/test_catalog_rules.py` still passes — but a future enrichment-aware catalog rebuild should include money_market alias collisions in its collision-audit gate.
3. **Plan a Phase-4 enrichment** that extends the macro sample from 30 → 826 rows. The same script (`--sample-list`) handles it. Estimate: ~1.5 s × 826 = ~21 min at the current sleep cadence.
4. **Decide on the `vi.f` problem.** The CBOE VIX future is a Stooq-hosted symbol absent from our scanned archives. Either fold it (and similar `*.f` futures) into a manually-curated overlay catalog, or add the CBOE archive to the scan.

## 7. Hard rules — final compliance check

- Raw `.zip` archives: untouched.
- Production Streamlit repo: untouched.
- No invented descriptions: 0 invariant violations across 161 rows.
- No mass scrape: 161 ≤ approved cap of 200; sequential GETs; 1.5 s sleep; robots.txt respected.
- No retry storms: `--error-cap 5` armed but never triggered.
