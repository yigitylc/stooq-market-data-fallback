# Stooq Money-Market Symbol Mapping

Status: Phase-3 enrichment (2026-05-26). Verified against live Stooq quote pages.

Source artifact: `data/catalog/stooq_money_market_aliases.csv` (27 rows).
Upstream: `data/catalog/stooq_metadata_enriched_sample.csv`.

## 1. What this file resolves

The Phase-1 catalog scan classified 27 files under `d_world_txt/data/daily/world/money market/` as `asset_class=money_market` but left them at `confidence=low` with no human-readable name. The Phase-3 quote-page enrichment confirmed every one of them as a published reference-rate series, with no parse failures and no invented names.

The 27 rows decompose into **5 benchmark families across 2 currencies**:

| family | currency | row count | what it is |
|---|---|---:|---|
| BUBOR | HUF | 9 | Budapest Interbank Offered Rate — Hungarian Forint |
| WIBOR | PLN | 5 | Warsaw Interbank Offered Rate — Polish Złoty |
| POLSTR | PLN | 5 | Polish Overnight Sales Transactions Reference — Polish złoty risk-free rate |
| WIBID | PLN | 4 | Warsaw Interbank Bid Rate — Polish Złoty |
| WIRON | PLN | 4 | Warsaw Interest Rate Overnight — Polish Złoty (reform rate) |
| **total** | — | **27** | — |

## 2. Symbol decomposition rule

Every verified name follows one of three shapes:

```
<FAMILY> <CCY> <NUMERIC_TENOR>     e.g. "BUBOR HUF 1M", "WIBOR PLN 3M"
<FAMILY> <CCY> <KEYWORD_TENOR>     e.g. "WIBID PLN Overnight", "POLSTR PLN CI"
<FAMILY> <CCY>                     e.g. "POLSTR PLN", "WIRON PLN"  (no tenor)
```

`<FAMILY>` is a 4–7 letter uppercase mnemonic. `<CCY>` is the 3-letter ISO currency code. `<NUMERIC_TENOR>` follows `\d+[A-Z]+` (`1W`, `2W`, `1M`, `2M`, `3M`, `6M`, `9M`, `1Y` observed). `<KEYWORD_TENOR>` is `Overnight` or `CI` — `CI` appears on POLSTR only and its meaning is **not** explicit in the Stooq page; we leave it as a literal token rather than guess.

The corresponding `provider_symbol` follows a parallel pattern:

```
<2_letter_country><1_letter_subtype><3_letter_ccy><tenor>
e.g. plbpln1m  =  pl + b + pln + 1m   →  WIBID PLN 1M
     plopln1m  =  pl + o + pln + 1m   →  WIBOR PLN 1M
     plspln1m  =  pl + s + pln + 1m   →  POLSTR PLN 1M
     plwpln1m  =  pl + w + pln + 1m   →  WIRON PLN 1M
     huohuf1m  =  hu + o + huf + 1m   →  BUBOR HUF 1M
```

The middle subtype letter is the only structural way the symbol family can be inferred from the provider_symbol alone, and it is documented here only because Phase-3 enrichment confirmed it. Do not infer subtype meaning without enrichment evidence.

## 3. Alias policy (mirrors `data/catalog/stooq_money_market_aliases.csv`)

| alias slot | rule | example for `plopln1m` |
|---|---|---|
| `alias_1` | the verified Stooq name verbatim | `WIBOR PLN 1M` |
| `alias_2` | compact form `<CCY> <TENOR>` — only emitted when `tenor` matches `\d+[A-Z]+`; left empty for Overnight / CI / plain | `PLN 1M` |
| `alias_3` | expanded form `<Country> <FAMILY> <expanded-tenor>` — only emitted when both the currency-to-country map and the numeric tenor are present | `Polish WIBOR 1-month` |

Country derivation is restricted to the two currencies actually observed:

| currency | country adjective |
|---|---|
| `PLN` | Polish |
| `HUF` | Hungarian |

Tenor expansion:

| token | expanded |
|---|---|
| `1W` | `1-week` |
| `2W` | `2-week` |
| `1M` | `1-month` |
| `2M` | `2-month` |
| `3M` | `3-month` |
| `6M` | `6-month` |
| `9M` | `9-month` |
| `1Y` | `1-year` |
| `Overnight` | `overnight` (used by `alias_3` only when the family name is also expanded, e.g. would yield `Polish WIBID overnight` — but the current generator leaves these empty by spec) |
| `CI` | *(not expanded — meaning unverified)* |

**Per the Phase-3 brief, `CI`, `Overnight`, and plain `<FAMILY> <CCY>` rows do not receive synthetic aliases beyond `alias_1`.** Their `alias_2` and `alias_3` columns are intentionally blank. Five of the 27 rows fall in this bucket: `huohufon`, `plbplnon`, `ploplnon`, `plspln00`, `plsplnci`, `plwpln00`.

## 4. Alias ambiguity (the QA finding)

The compact form `<CCY> <TENOR>` is **not unique** when the currency carries more than one benchmark family. Across the 27 rows, three compact aliases collide:

| compact alias | distinct provider_symbols | families |
|---|---:|---|
| `PLN 1M` | 4 | WIBID, WIBOR, POLSTR, WIRON |
| `PLN 3M` | 4 | WIBID, WIBOR, POLSTR, WIRON |
| `PLN 6M` | 4 | WIBID, WIBOR, POLSTR, WIRON |

This is the same kind of ambiguity already documented for cross-class equity / crypto aliases in `STOOQ_ALIAS_RULES.md` §5. The resolver MUST treat these as `status=ambiguous` and never silently pick one (`STOOQ_RESOLVER_SPEC.md` §9).

The expanded form `alias_3` has **0 collisions** across the same 27 rows because the family name is part of the key — so `Polish WIBOR 1-month` always resolves uniquely to `plopln1m`, etc. UIs that want a "do what I mean" experience should prefer matching `alias_3` over `alias_2`.

## 5. What this enrichment did NOT resolve

- `CI` token on `plsplnci` (POLSTR PLN CI) — the Stooq page does not expand the abbreviation, and we will not guess.
- Plain `POLSTR PLN` (`plspln00`) and `WIRON PLN` (`plwpln00`) — Stooq's title contains no tenor; whether these are headline overnight rates, indexed values, or composite series is unverified.
- Adjusted / unadjusted, business-day convention, day-count convention, publication time — not surfaced on quote pages. Still tracked in `OPEN_QUESTIONS.md`.
