# Stooq Symbol Taxonomy

Status: filled from Phase-1 scan (2026-05-26).

## Scan summary

| Metric | Value |
|---|---|
| Archives scanned | 5 zips (`d_us_txt`, `d_world_txt`, `d_macro_txt`, `d_jp_txt`, `d_hk_txt`) |
| Files indexed | 39,070 |
| Frequency observed | `daily` (all 39,070 rows) |
| Manifest size | ~16 MB CSV |
| Missing `last_date` | 1 file (`^spx`, 2.1 MB — above the in-zip tail-read cap) |
| Source-of-truth files | `data/interim/stooq_manifest.csv`, `data/catalog/stooq_symbol_master_sample.csv`, `docs/SAMPLE_FILE_INSPECTION.md` |

### Asset-class distribution (confirmed by classifier)

| asset_class | rows | default confidence |
|---|---:|---|
| equity | 15,282 | medium |
| derivative_warrant (HKEX DW) | 7,745 | low |
| cbbc (HKEX Callable Bull/Bear) | 6,477 | low |
| etf | 4,153 | medium |
| option (TSE) | 2,093 | low |
| fx | 1,822 | medium |
| macro | 826 | low |
| bond | 287 | low |
| crypto | 215 | medium |
| index | 65 | medium |
| future (TSE) | 63 | low |
| money_market | 27 | low |
| stooq_stock_index | 13 | low |
| depository_receipt | 1 | low |
| reit | 1 | low |
| unknown | 0 | — |

## File schema (confirmed)

Every Stooq CSV examined begins with the literal header:

```text
<TICKER>,<PER>,<DATE>,<TIME>,<OPEN>,<HIGH>,<LOW>,<CLOSE>,<VOL>,<OPENINT>
```

- `<DATE>` is the **third** column, format `YYYYMMDD`. (Catalog scaffolds that read column 0 are pulling the ticker, not the date.)
- `<PER>` = `D` for daily files; no other periodicity seen.
- `<TIME>` = `000000` for daily series.

## Folder layout (confirmed)

Each archive uses the prefix `<archive>/data/daily/<region>/<class-folder>/<optional numeric subfolder>/<symbol>.txt`. Numeric subfolders (`/1`, `/2`, `/3`, `/4`) split large class folders for filesystem speed; they carry no semantic meaning.

### U.S. stocks and ETFs `[confirmed]`

- `d_us_txt/data/daily/us/nasdaq stocks/{1,2,3,4}/aapl.us.txt`
- `d_us_txt/data/daily/us/nyse stocks/{1,2,3}/brk-b.us.txt`
- `d_us_txt/data/daily/us/nysemkt stocks/...`
- `d_us_txt/data/daily/us/nasdaq etfs/qqq.us.txt`
- `d_us_txt/data/daily/us/nyse etfs/spy.us.txt`

Symbol shape `[inferred, high]`: `<ticker>.us`, lowercase, with hyphens for share classes (`brk-a.us`, `brk-b.us`). The catalog-resolver mapping should therefore use `BRK-B → brk-b.us`, **not** `brk.b.us` as the scaffold docs initially assumed.

### FX `[confirmed]`

- `d_world_txt/data/daily/world/currencies/eurusd.txt`
- `d_world_txt/data/daily/world/currencies/audusd.txt`
- `d_world_txt/data/daily/world/currencies/xagusd.txt` (silver)
- `d_world_txt/data/daily/world/currencies/xauusd.txt` (gold)

Symbol shape `[inferred, high]`: 6-character lowercase alpha string `<base><quote>` (e.g. `eurusd`). Metals (`xag`, `xau`) and minor pairs (`arsbtc`, `arseur`) follow the same form. Some series carry deep histories (silver/gold from 1792–1793).

### Crypto `[confirmed]`

- `d_world_txt/data/daily/world/cryptocurrencies/ada.v.txt`
- `d_world_txt/data/daily/world/cryptocurrencies/btc.v.txt`

Symbol shape `[inferred, high]`: `<ticker>.v`, lowercase. The `.v` suffix marks Stooq's crypto namespace.

### Indices `[confirmed]`

- `d_world_txt/data/daily/world/indices/^dji.txt`
- `d_world_txt/data/daily/world/indices/^dax.txt`
- `d_world_txt/data/daily/world/indices/^spx.txt` (2.1 MB — exceeds the 2 MB in-zip tail cap; `last_date` left blank in manifest)

Symbol shape `[confirmed]`: leading `^` followed by lowercase mnemonic. No extension before `.txt`.

### Stooq stock indices `[confirmed-structurally, descriptions low confidence]`

- 13 files of the form `^_us.txt`, `^_usnq.txt`, `^_de.txt` inside the indices folder (mixed in with regular indices).
- Confidence `low` until each `^_xxx` is verified against Stooq's quote pages. Do not state human-readable descriptions as fact.

### Bonds `[confirmed-structurally]`

- 284 files in `d_world_txt/data/daily/world/bonds/` with form `<n><tenor><currency>y.b.txt` (e.g. `10yusy.b`, `1musy.b`).
- 3 files in `d_hk_txt/data/daily/hk/hkex treasury bonds/` with HK stock-code form (`4273.hk`, `4286.hk`, `86618.hk`).
- Confidence `low`. Token decomposition (tenor/currency) is naming-pattern guess; do not commit to human-readable bond descriptions without external verification.

### Money market `[confirmed-structurally]`

- 27 files in `d_world_txt/data/daily/world/money market/` of form `<country><currency><tenor>` (e.g. `plbpln1m`, `huohuf1m`).
- Confidence `low`. Avoid inferring human-readable descriptions.

### Macro `[confirmed-structurally]`

- 826 files in `d_macro_txt/data/daily/macro/<country>/<series>.m.txt`.
- Country subfolders seen: `us`, `uk`, `ca`, `jp`, `de`, `eu`, `it`, `au`, and more.
- Symbol shape: `<series-code>.m` (e.g. `cpabat.m`, `cpiyus.m`).
- Confidence `low`. Series codes need external mapping (e.g. CPI variant, GDP, rates). Some macro series go back to 1801 (`cpiyus.m`), 1789 (`^spx`), 1792 (gold/silver) — the scan validated these as legitimate Stooq long-history reconstructions, not data errors.

### Hong Kong (HKEX) `[confirmed]`

- `d_hk_txt/data/daily/hk/hkex stocks/{1,2}/0001.hk.txt`
- `d_hk_txt/data/daily/hk/hkex etfs/...`
- `d_hk_txt/data/daily/hk/hkex dws/{1..4}/...` — derivative warrants (7,745 files)
- `d_hk_txt/data/daily/hk/hkex cbbcs/{1..4}/...` — callable bull/bear contracts (6,477 files)
- `d_hk_txt/data/daily/hk/hkex treasury bonds/...` (3 files)
- `d_hk_txt/data/daily/hk/hkex reits/...` (1 file)
- `d_hk_txt/data/daily/hk/hkex drs/...` (1 file)

Symbol shape `[inferred, high]`: numeric ticker padded to 4 digits + `.hk` for stocks/ETFs; longer numeric codes for treasury bonds / structured products. CBBCs and DWs are short-lived contracts; a deterministic resolver should treat their mappings as **ephemeral** (do not memoize across data refreshes).

### Japan (TSE) `[confirmed]`

- `d_jp_txt/data/daily/jp/tse stocks/{1,2}/<code>.jp.txt`
- `d_jp_txt/data/daily/jp/tse etfs/...`
- `d_jp_txt/data/daily/jp/tse options/{1,2}/...` (2,093 files)
- `d_jp_txt/data/daily/jp/tse futures/...` (63 files)

Symbol shape `[inferred, high]`: numeric ticker + `.jp` for stocks/ETFs. Options/futures use longer encoded contract IDs; treat as low-confidence for resolver design.

## Confirmed facts

- CSV schema `<TICKER>,<PER>,<DATE>,<TIME>,<OHLC>,<VOL>,<OPENINT>` with DATE at column index 2 (YYYYMMDD).
- All archives shipped today are `daily` only.
- Folder taxonomy at depth 5 maps cleanly to asset class via case-insensitive substring match on `nasdaq stocks`, `nyse stocks`, `nysemkt stocks`, `nasdaq etfs`, `nyse etfs`, `nysemkt etfs`, `cryptocurrencies`, `currencies`, `money market`, `bonds`, `stooq stocks indices`, `indices`, `macro`, `hkex stocks`, `hkex etfs`, `hkex dws`, `hkex cbbcs`, `hkex treasury bonds`, `hkex reits`, `hkex drs`, `tse stocks`, `tse etfs`, `tse options`, `tse futures`.
- Suffix `.us`/`.hk`/`.jp` denotes listing exchange. `.v` denotes crypto. `.b` denotes bond series. `.m` denotes macro series.
- Provider symbol = filename with `.txt` stripped (e.g. `aapl.us.txt` → `aapl.us`).
- BRK-B trades as `brk-b.us` in Stooq (hyphenated), not `brk.b.us`.

## Inferences

- `[inferred, high]` US equity/ETF symbol map: `<TICKER> → <ticker>.us` with `.` in user input replaced by `-` for share classes.
- `[inferred, high]` FX symbol map: `<BASE>/<QUOTE>` or `<BASE><QUOTE>` or `<BASE><QUOTE>=X` → lowercase 6-char `basequote`.
- `[inferred, high]` Crypto symbol map: `<TICKER>` or `<TICKER>-USD` → `<ticker>.v`.
- `[inferred, high]` Index symbol map: `^<MNEMONIC>` (or bare `DJI`/`DAX`/`NDX`) → `^<mnemonic>`.
- `[inferred, medium]` HK equity map: 4-digit numeric → `<code>.hk`.
- `[inferred, medium]` JP equity map: numeric code → `<code>.jp`.
- `[inferred, low]` Bond/money_market/macro: structural classification only; resolver should fall back to an explicit allow-list for these.

## Unknowns

Tracked in [`OPEN_QUESTIONS.md`](OPEN_QUESTIONS.md).
