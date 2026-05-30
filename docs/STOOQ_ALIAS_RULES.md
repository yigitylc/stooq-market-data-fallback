# Stooq Alias Rules

Status: Phase-2 design (2026-05-26). Docs only.

Companion to `STOOQ_RESOLVER_SPEC.md`. This file specifies the **string-level rules** the resolver applies to a raw user query before/while looking it up in the catalog, and the rules the catalog builder uses to generate `display_symbol`/`alias_1`/`alias_2`/`alias_3` per row.

## 1. Goal

Make a small, fixed, auditable set of rewrites that:

- expand the set of inputs a user can type successfully (e.g. `EURUSD=X`, `BRK.B`, `ADA-USD`, `DJI`), and
- keep `provider_symbol` as the only fetch-bound identifier — aliases never reach the fetcher.

Constraint: every rule must be **invertible at the row level**, i.e. it must produce a canonical alias the catalog can pre-compute and the resolver can pre-index. No runtime fuzzy edits.

## 2. Query-level normalization (applied to every input at L0 / L1)

| step | rule | example |
|---|---|---|
| trim | strip ASCII whitespace from start and end | `"  AAPL "` → `"AAPL"` |
| lowercase | case-fold the entire string | `"AAPL"` → `"aapl"` |
| internal-space collapse (FX / crypto only) | remove ASCII spaces inside the token | `"eur usd"` → `"eurusd"` |
| preserve `^` | leading `^` is data, never punctuation | `"^DJI"` → `"^dji"` |
| preserve `.` and `-` | do NOT swap at L0 — that swap is L3 | `"brk-b.us"` stays `"brk-b.us"` |

That normalized form is what L1 (provider_symbol lookup) and L2 (alias lookup) compare against.

## 3. L3 retry rules (applied only after L1 + L2 miss)

Each row below is one rewrite attempted in order. Each yields a candidate token; the candidate is checked against the alias index. The first rule that produces at least one alias hit wins.

| # | when query looks like | rewrite | yields | example |
|---|---|---|---|---|
| 3a | contains `.` and ends in a US listing or none of the suffixes | `s/./-/g` | hyphenated form | `brk.b` → `brk-b` (then alias-lookup finds `brk-b.us`) |
| 3b | contains `/` | `s/\///g` | compact form | `eur/usd` → `eurusd` |
| 3c | ends with `=x` | strip suffix | base form | `eurusd=x` → `eurusd` |
| 3d | ends with `-usd` (case-folded) AND base looks like a 3-letter crypto ticker | strip suffix | base form | `ada-usd` → `ada` (then alias-lookup finds `ada.v`) |
| 3e | starts with `^` | strip prefix and retry | bare mnemonic | `^dji` → `dji` (alias_2 already covers this, but the retry helps if the alias index was rebuilt with stricter rules) |
| 3f | does NOT start with `^` and length ≤ 4 and only letters | prepend `^` and retry | index form | `dji` → `^dji` |
| 3g | (none of the above) | give up | — | — |

Rules 3a–3f are independent: each one is tried fresh against the original L0 normalized form, not chained. The resolver does NOT compose rewrites.

## 4. Per-class alias generation (catalog build time)

These are the rules `scripts/build_symbol_catalog.py:aliases` already applies. Listed here so resolver and catalog stay in sync.

| asset_class | display_symbol | alias_1 | alias_2 | alias_3 |
|---|---|---|---|---|
| `equity`, `etf` (`*.us`) | `TICKER` (strip `.us`, uppercase, dot→hyphen) | display | `<ticker>.us` (lowercase) | `<ticker>-us` (dot→hyphen, lowercase) |
| `crypto` (`*.v`) | `TICKER` (strip `.v`, uppercase) | display | `TICKER-USD` | `<ticker>.v` (lowercase) |
| `fx` (6-char) | `BASE/QUOTE` (uppercase, slashed) | display | `BASEQUOTE` (compact) | `BASEQUOTE=X` (Yahoo-style) |
| `index` (`^xxx`) | `^MNEMONIC` (uppercase) | display | `MNEMONIC` (no `^`) | `^mnemonic` (lowercase) |
| every other class | provider_symbol uppercase | display | `<provider_symbol>` lowercase | empty |

Notes:

- HK and JP equities (`*.hk`, `*.jp`) currently fall through to the "every other class" rule because `display_symbol` only special-cases `.us`. That's intentional for now — there's no commonly-typed display form for `0700.hk` other than the provider_symbol itself.
- The dot→hyphen rewrite in equity `display_symbol` is what produces `BRK-B` from `brk-b.us` (which already has a hyphen). It does NOT introduce a `brk.b` form; that's handled at query time by rule 3a.

## 5. The 62-collision reality

A full pass over `data/catalog/stooq_symbol_master.csv` found **62 cases** where a single lowercased alias maps to more than one `provider_symbol`. Two recurring patterns:

| pattern | example aliases | meaning |
|---|---|---|
| US equity vs Stooq crypto (`.us` vs `.v`) | `ada`, `atom`, `link`, `neo`, `qtum`, `dash`, `flux`, `cake`, `hive`, … | A US-listed ticker shares its name with a coin. |
| Stooq index vs US equity (`^xxx` vs `xxx.us`) | `dax`, `cac`, `ibex`, `sti`, `shc`, `cry` | A short index mnemonic also exists as a Nasdaq/NYSE ticker. |

These are real Stooq data realities, not classifier bugs. The resolver handles them by returning `status=ambiguous` with the full candidate list (`STOOQ_RESOLVER_SPEC.md` §9), never by silently picking one.

## 6. Adding new aliases later

If a future need arises to recognize a new user-input form (e.g. someone wants `DAX30` → `^dax`):

1. Decide whether the new form goes into the catalog (alias slot) or into L3 (resolver rule).
2. Prefer L3 if the rewrite is **regular and class-scoped** — e.g. "strip trailing digits from index queries." Resolver-only rules cost nothing at catalog-build time.
3. Use a catalog alias slot if the rewrite is **per-symbol idiosyncratic** — e.g. `S&P500` → `^spx`. Bespoke aliases survive class re-classifications.
4. Re-run the collision audit after any addition: every new alias must be tested for collision with the existing 39,070 rows before being shipped.

```powershell
# Collision audit one-liner — re-run after editing the aliases function:
python -c "import csv,collections; rows=list(csv.DictReader(open('data/catalog/stooq_symbol_master.csv',encoding='utf-8'))); a=collections.defaultdict(set);
[a[(r[k] or '').strip().lower()].add(r['provider_symbol']) for r in rows for k in ('display_symbol','alias_1','alias_2','alias_3') if r[k].strip()];
print(sum(1 for v in a.values() if len(v)>1), 'collisions')"
```

## 7. What NOT to do

- Do NOT add an alias of the form `<bare_ticker>` for HK/JP rows. HK ticker `0700.hk` aliasing to `0700` would collide with thousands of other numeric tickers and with future indices.
- Do NOT add hyphen-form aliases for FX. `EUR-USD` is not a Stooq convention and would silently match crypto-style suffix rules.
- Do NOT pre-compute Levenshtein neighbors as aliases. The L4 "did you mean" path is the right place for fuzzy suggestions; aliases must remain exact.
- Do NOT use `display_symbol` as a fetch key. It collides 52 times in the current catalog.
