# Open Questions

Use this file to track unresolved Stooq naming questions.

## High-priority unknowns

- How to reliably map Stooq bond symbols like `1musy.b` to human-readable instruments?
- How to reliably map money-market symbols like `plbpln1m` and `huohuf1m`?
- How to resolve macro series like `s20yus.m`, `rsayus.m`, etc.?
- Which Stooq symbols are adjusted vs unadjusted?
- What is the exact update schedule and timezone per asset class?
- Are intraday datasets accessible through the same dynamic URL pattern?

## Resolved in Phase-1 scan (2026-05-26)

- BRK-B is stored as `brk-b.us`, **not** `brk.b.us`. Stooq uses a single hyphen for share-class differentiation. The catalog resolver must convert user-input `.` to `-` before lookup for US equities.
- Stooq CSV schema is `<TICKER>,<PER>,<DATE>,<TIME>,<OHLC>,<VOL>,<OPENINT>`; `<DATE>` (YYYYMMDD) is at column index **2**, not column 0. The original scaffold scanner read column 0 and stored tickers in the date columns — fixed.
- Five archive bundles cover the dataset today: `d_us_txt`, `d_world_txt`, `d_macro_txt`, `d_jp_txt`, `d_hk_txt`. All 39,070 files are daily.
- HK derivatives (`hkex cbbcs`, `hkex dws`) and TSE derivatives (`tse options`, `tse futures`) are present but were silently bucketed as `unknown` by the original classifier — now split into discrete asset classes.

## Surfaced by the Phase-1 scan

- **Stooq stock indices `^_xxx`**: 13 files share the indices folder with regular indices but begin with `^_` (e.g. `^_us`, `^_usnq`, `^_de`). Meaning of the underscore prefix is unconfirmed — likely a Stooq composite, but needs verification against quote pages.
- **`^spx` (S&P 500)** uncompresses to 2.1 MB inside `d_world_txt.zip`, exceeding the in-zip tail-read cap (2 MB). The manifest therefore lists `^spx` with an empty `last_date`. Decide whether to lift the cap for that one file, extract it separately, or accept the gap.
- **Region inference for macro/us files**: the scanner labels `data/daily/macro/us/<series>.m` as `region=us` rather than `region=macro`, because `us` is checked before `macro` in the region-token list. Document this in the resolver spec or change the precedence.
- **HKEX CBBC / DW lifecycle**: 14,222 of the HK files (about 36% of the whole dataset) are short-lived structured products. The resolver should treat their mappings as **ephemeral**: do not memoize across data refreshes, and surface them only behind an explicit "advanced" flag in the dashboard.
- **TSE options / futures contract decoding**: 2,156 contracts have encoded codes (e.g. `tse options/<code>.jp`). A deterministic resolver cannot reliably map a user query to a single contract; treat as low-confidence catalog rows only.
- **HKEX treasury bonds in HK archive**: 3 files (`4273.hk`, `4286.hk`, `86618.hk`) sit in `hkex treasury bonds/` and were classified as `bond`. These trade on HKEX and may be more accurately modeled as "exchange-traded bond proxies" — confirm with Stooq quote pages.
- **Macro series code lookup**: 826 macro files use opaque codes such as `cpabat.m`, `cphmat.m`, `cpiyus.m`. Building a code-to-description table is required for any user-facing macro picker; current catalog deliberately leaves `notes` empty rather than guess.
- **Long-history reconstructions**: gold/silver FX since 1792/1793, US CPI since 1801, US 10Y bond since 1871, `^spx` since 1789. These are real Stooq series, not bad data. Resolver/dashboard should not silently truncate them on display.

## Verification methods

- Stooq quote pages
- folder metadata if available
- header/first rows
- external metadata sources
- manually curated mapping for obscure macro/bond/money-market series
