# Stooq Metadata Enrichment

Status: Phase-3 design + Gate-1 parser implementation (2026-05-26).

Companion to `STOOQ_SYMBOL_TAXONOMY.md` and `OPEN_QUESTIONS.md`. Documents how human-readable names for low-confidence Stooq symbols (macro, bond, money_market, stooq_stock_index, index, future, …) are verified against Stooq's own quote pages — without guessing.

## 1. Goal and non-goals

**Goal.** For a stratified sample of low-confidence catalog rows, fetch the Stooq quote page `https://stooq.com/q/?s=<provider_symbol>` once, parse the page `<title>` for a verified human-readable name, and write a side-car CSV (`data/catalog/stooq_metadata_enriched_sample.csv`) that the runtime resolver / UI can consult without re-fetching.

**Non-goals.**

- No invented descriptions. If the page does not yield a parseable, non-trivial name, the row is `not_found` / `parse_failed` / `http_error` and `verified_name` stays empty.
- No mass scrape. The first run touches **≤ 200 URLs** total (target: 180).
- No production-repo edits. The catalog itself is untouched; enrichment is additive in a separate file.
- No runtime LLM. The parser is deterministic regex on stdlib `urllib` + `re` + `html`.

## 2. Process

```
catalog (39,070 rows)
        │
        ▼
   stratified sample by asset_class (--per-class 30, plus forced --include vi.f)
        │   (deterministic: alphabetical within class; reproducible)
        ▼
data/interim/enrichment_sample_symbols.txt   ◄── reviewed by user (Gate 2)
        │
        ▼
for each symbol, in order:
   sleep 1.5 s ± 0.3 s
   GET https://stooq.com/q/?s=<provider_symbol>      (UA: stooq-symbol-lab/0.1)
   cache raw HTML → data/interim/stooq_html/         (gitignored)
   parse <title> → verified_name
        │
        ▼
data/catalog/stooq_metadata_enriched_sample.csv
```

Resolution policy:

- **robots.txt** is fetched once at the start of every run. If it disallows `/q/`, the run aborts without making a single content request.
- **Cache:** the raw HTML for each probed symbol lives at `data/interim/stooq_html/<sha1>_<provider_symbol>.html`. Re-running with the same sample list does **not** re-fetch unless `--refresh` is passed.
- **Failure modes:**
  - `http_error` — request returned non-200 or a transport-level error.
  - `not_found` — page returned 200 but the body has a "No data" / "Brak danych" / "nie znaleziono" marker, **or** the title is just "Stooq" or just the ticker.
  - `parse_failed` — page returned 200, no "not found" markers, but the parser couldn't pull a non-trivial name from `<title>` / `<h1>` / `<h2>`.
  - `verified` — parser produced a non-trivial name distinct from the ticker.

## 3. Title parser

Two Stooq title layouts have been observed in this lab. The parser handles both with one shared splitter and trims scaffolding from each end.

### Primary layout (current live pages, confirmed 2026-05-26)

```
<TICKER> (<change_pct>) - <NAME [- MARKET ...]> - Stooq
```

Example:

```
VI.F (-3.75%) - S&P 500 VIX - CBOE - Stooq
```

Algorithm (`_name_from_title` in `scripts/enrich_stooq_metadata.py`):

1. Split on `" - "` into segments.
2. Drop any leading or trailing segment that is exactly `"Stooq"` (case-insensitive).
3. If the new leading segment is the ticker (with an optional parenthetical like `(-3.75%)`), drop it.
4. Strip a trailing `"(<TICKER>)"` from the joined result.
5. If what remains is non-empty and not equal to `"Stooq"` or to the bare ticker, that is the verified name.

For `vi.f` the output is `S&P 500 VIX - CBOE` — internal hyphen preserved, exchange suffix kept (Stooq treats `CBOE` as part of the name, so the resolver treats it the same).

### Legacy layout (kept as a free fallback by the same algorithm)

```
Stooq - <NAME> (<TICKER>)
```

Step 2 strips the leading `"Stooq"` segment; step 4 strips the trailing `"(<TICKER>)"`. No separate code path is needed — the table-driven test
`tests/test_enrichment.py::test_name_from_title_table` pins both layouts.

## 4. Output schema

CSV at `data/catalog/stooq_metadata_enriched_sample.csv` — one row per probed symbol:

| column | content |
|---|---|
| `provider_symbol` | exact catalog value (lowercase, e.g. `vi.f`) |
| `original_asset_class` | catalog value |
| `original_confidence` | catalog value |
| `source_url` | `https://stooq.com/q/?s=<provider_symbol>` |
| `fetched_at` | UTC ISO 8601 |
| `stooq_quote_title` | raw cleaned `<title>` text (no tags, whitespace collapsed) |
| `verified_name` | parser output — empty unless `verification_status == "verified"` |
| `market_category` | empty for now (see §6) |
| `verification_status` | `verified` / `not_found` / `parse_failed` / `http_error` |
| `confidence_after_enrichment` | `"high"` when verified, otherwise the original confidence |
| `notes` | short reason text on failure rows; empty on verified rows |

## 5. What the Stooq quote page CAN tell us

- A human-readable name confirmed by Stooq itself for the queried symbol (e.g. `S&P 500 VIX - CBOE` for `vi.f`).
- That a symbol exists on Stooq, even when it is **not** in our local archives (the `vi.f` test case is precisely this: a CBOE VIX future that lives only on Stooq's hosted catalog).
- Indirect exchange / market hints (often the last dash-separated segment of the title, e.g. `CBOE` for `vi.f`, `Forex` for `EURUSD`).

## 6. What the Stooq quote page CANNOT tell us

The following remain unresolved by this enrichment pass and stay in `OPEN_QUESTIONS.md`:

- **Adjusted vs unadjusted** OHLCV. Title doesn't say; the OHLCV table itself doesn't either.
- **Update schedule and timezone** per asset class.
- **Tick size / contract specs** for futures, options, CBBCs, DWs.
- **Dividend / split handling** for equities.
- **Intraday URL pattern** for any class.
- **A reliable `market_category` token.** The last title segment looks like an exchange for some classes (`CBOE`, `NASDAQ`, `NYSE`) but is part of the name for others (`S&P 500 VIX - CBOE` is the actual product name on Stooq). Splitting it out would invent structure that isn't there — left blank by policy.
- **Long descriptions** (e.g. "Cboe Volatility Index futures contract on the S&P 500, settled in cash"). The quote page doesn't carry this; it would need an external source.

## 7. CLI and commands

```powershell
$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"

# Gate 1: smoke probe (single GET, no scrape) — confirms parser on live HTML.
& $py scripts/enrich_stooq_metadata.py --probe vi.f

# Gate 1: parser tests against fixture HTML.
& $py -m pytest -q tests/test_enrichment.py

# Gate 2 prep: build the stratified sample list, NO network call.
& $py scripts/enrich_stooq_metadata.py `
      --catalog data/catalog/stooq_symbol_master.csv `
      --classes macro,bond,money_market,stooq_stock_index,index,future `
      --per-class 30 --include vi.f `
      --dry-run `
      --sample-out data/interim/enrichment_sample_symbols.txt

# Gate 2: the actual run, gated on user approval of the sample list.
& $py scripts/enrich_stooq_metadata.py `
      --sample-list data/interim/enrichment_sample_symbols.txt `
      --sleep 1.5 --jitter 0.3 --max-requests 200 `
      --out data/catalog/stooq_metadata_enriched_sample.csv

# Post-run QA: vi.f verified + no invented names + parse failures unresolved.
& $py -m pytest -q tests/test_enrichment.py
& $py -c "import csv; rows=list(csv.DictReader(open('data/catalog/stooq_metadata_enriched_sample.csv',encoding='utf-8'))); \
          assert any(r['provider_symbol']=='vi.f' and 'S&P 500 VIX' in r['verified_name'] for r in rows), 'vi.f verification failed'; \
          bad=[r for r in rows if r['verification_status']!='verified' and r['verified_name']]; \
          assert not bad, f'{len(bad)} rows have a name without verified status'; \
          print('QA OK:', len(rows), 'rows')"
```

## 8. Gates

- **Gate 1 — parser ready (this commit).**
  - Script importable: `scripts/enrich_stooq_metadata.py`.
  - Tests pinned: `tests/test_enrichment.py` (14 cases incl. fixture for `vi.f` and the legacy layout).
  - `robots.txt` allows `/q/` (verified live, 2026-05-26).
  - Live probe for `vi.f` returns `verified_name = "S&P 500 VIX - CBOE"`.

- **Gate 2 — sample list approved (next).**
  - Generate the 180-symbol list with `--dry-run`, submit for user review.

- **Gate 3 — full sample run.**
  - After user approves the list, the actual 180-request scrape (~4.5 min at 1.5 s sleep).

- **Gate 4 — QA + summary.**
  - `pytest`, the inline QA assertion, plus a per-class verification-rate summary.

## 9. Hard rules (carried from `CLAUDE.md`)

- Raw `.zip` archives untouched.
- Production Streamlit repo untouched.
- No invented descriptions. Enforced by the parser (only `verified` populates `verified_name`) and by the post-run QA assertion.
- No mass scrape. Hard cap, sequential GETs, polite UA, robots.txt respected, on-disk cache so reruns don't re-fetch.
