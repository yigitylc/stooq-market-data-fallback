# Stooq Symbol Resolver — Specification

Status: Phase-2 design (2026-05-26). Docs only; no runtime code yet.

Inputs to this spec: `data/catalog/stooq_symbol_master.csv` (39,070 rows), `docs/STOOQ_SYMBOL_TAXONOMY.md`, `docs/SAMPLE_FILE_INSPECTION.md`, `docs/OPEN_QUESTIONS.md`.

## 1. Scope

A **deterministic** function that maps a user-typed symbol query (e.g. `AAPL`, `EUR/USD`, `^DJI`) to **at most one** Stooq `provider_symbol` (e.g. `aapl.us`, `eurusd`, `^dji`), or to a ranked candidate list when the query is ambiguous, or to a clean "no match" when nothing fits.

The resolver is **the only path** through which user input is allowed to influence which Stooq URL gets hit. No code outside the resolver may infer a Stooq symbol from a query.

## 2. Non-goals

- **No LLM at runtime.** The resolver is a pure function over the catalog plus normalization rules. (Reaffirms `CLAUDE.md` guardrail.)
- **No fetching.** This spec covers query → provider_symbol resolution only. Fetch/cache/standardize are downstream concerns.
- **No dashboard code.** UI flow is described in §15 for the Streamlit team to implement later.
- **No edits to the catalog file** at resolve time. The catalog is built offline by `scripts/build_symbol_catalog.py`.

## 3. Inputs and outputs

### Input

```python
ResolveQuery(
    raw: str,                             # the user input, e.g. "EUR/USD"
    expected_asset_class: str | None,     # optional caller hint, e.g. "fx", "equity"
    allow_low_confidence: bool = False,   # gate for bond/money_market/macro/etc.
)
```

### Output

```python
ResolveResult(
    status: "match" | "ambiguous" | "no_match" | "blocked_low_confidence",
    candidates: list[ResolveCandidate],   # 0 when no_match; 1 when match; >1 when ambiguous
    match_kind: "exact_provider" | "exact_alias" | "normalized" | "suggested" | None,
    warnings: list[str],                  # surfaceable strings for the UI (never errors)
)

ResolveCandidate(
    provider_symbol: str,   # the only string a fetcher is ever allowed to use
    display_symbol: str,
    asset_class: str,
    subclass: str,
    confidence: "high" | "medium" | "low",
    notes: str,
    matched_via: str,       # which alias slot or normalization triggered the hit
)
```

## 4. Provider_symbol vs alias — the most important rule in this spec

| concept | column(s) | uniqueness | purpose | safe to fetch with? |
|---|---|---|---|---|
| `provider_symbol` | `provider_symbol` | unique across the catalog (verified: 0 case-insensitive duplicates over 39,070 rows) | the literal token Stooq expects in `https://stooq.com/q/d/l/?s=<provider_symbol>&i=d` | **YES — and the only safe choice** |
| alias | `display_symbol`, `alias_1`, `alias_2`, `alias_3` | **not unique** — 62 collisions verified across the full catalog (`ADA`→{`ada.us`, `ada.v`}, `DAX`→{`^dax`, `dax.us`}, `LINK`→{`link.us`, `link.v`}, …) | matching user input, autocomplete | **NO** |

Implications:

- A fetcher signature must be `fetch(provider_symbol: str) -> bars`. There is no `fetch(query)` API surface.
- A resolver that returns multiple candidates may never silently pick one — picking would be hiding an aliasing collision.
- Aliases may be extended (new normalization rules, more synonyms) without breaking fetchers, because aliases never reach the fetch layer.

## 5. Resolution pipeline

Five ordered stages. Each stage may emit one of: a single match, multiple candidates (→ stop, return ambiguous), or "miss" (→ try the next stage). The first stage that returns a non-empty result decides the outcome.

```
raw query
  │
  ▼
[L0] case-fold + strip whitespace + collapse runs of separators (full rules in STOOQ_ALIAS_RULES.md §2)
  │
  ▼
[L1] exact match against provider_symbol  ───────► single match → return (match_kind=exact_provider)
  │ miss
  ▼
[L2] exact match against any alias slot ─────────► one or many → return (match_kind=exact_alias)
  │ miss
  ▼
[L3] normalized-retry: apply per-class rewrite rules ► one or many → return (match_kind=normalized)
  │ miss
  ▼
[L4] candidate suggestion: starts-with / contains over alias index
        — emit at most N=10 suggestions; never auto-fetch ───────► return (status=no_match, match_kind=suggested, warnings=["did you mean: …"])
  │ no suggestions
  ▼
status=no_match, candidates=[]
```

Notes:

- **L1 is exact and case-insensitive only.** This is the single place where the resolver may bypass alias collisions cleanly: a literal `aapl.us` always wins over any `AAPL` lookup.
- **L2 looks at the four alias slots** (`display_symbol`, `alias_1`, `alias_2`, `alias_3`) lowercased. The lookup table is built once when the catalog loads and is keyed on the lowercased alias string.
- **L3 is the dot↔hyphen retry for US share classes**, the `/`-stripping retry for FX, the `=X`-stripping retry for Yahoo-style FX, the `-USD`-stripping retry for crypto, and the `^`-prefix toggle for indices. Full table in `STOOQ_ALIAS_RULES.md` §3.
- **L4 is suggestions only.** It must never auto-resolve. Its purpose is the "did you mean…" UX, nothing more.

## 6. Input normalization rules

See `STOOQ_ALIAS_RULES.md` for the exhaustive table. The short version:

- Lowercase the entire query.
- Strip leading/trailing whitespace.
- Collapse internal whitespace to nothing for FX and crypto (`EUR USD` → `eurusd`); preserve it for nothing else (no other class uses spaces in queries).
- Preserve the literal `^` prefix for indices (do NOT strip it at L1/L2; L3 has the explicit toggle).
- Preserve case-insensitive equality of `.` and `-` only when L3 retries are reached — never at L1/L2.

## 7. Match priorities

The pipeline IS the priority. To re-state explicitly:

1. **Exact provider match beats everything.** Even a single keystroke difference between query and provider_symbol matters: `aapl.us` is a match; `aapl-us` is not (it goes to L2 and then L3).
2. **Alias exact match beats alias-normalized match.** This protects users who type the exact display form (`EUR/USD`) from being misrouted by an aggressive normalization rule.
3. **Single alias match beats multi-alias collision.** When L2 returns >1 candidate, the resolver returns `status=ambiguous`. It is never permitted to apply a tiebreaker (asset_class preference, confidence rank, …) silently.

## 8. Fuzzy-match policy

**No runtime fuzzy matching beyond the explicit L3 normalization rules.** Specifically:

- No edit-distance / Levenshtein scoring.
- No "guess the closest ticker" heuristics.
- No substring auto-resolution.
- L4 suggestions ARE allowed (starts-with and contains) but **only** as UX hints; they never become a resolved match without user confirmation.

Reason: the catalog already contains 62 alias collisions where two distinct provider_symbols share a short alias. Any fuzzy logic on top of that would produce silent mis-routes.

## 9. Ambiguity handling

When L1 misses and L2 (or L3) returns more than one distinct `provider_symbol`:

- Return `status=ambiguous` with the full candidate list, **ranked** by:
  1. `expected_asset_class` match (if the caller passed one),
  2. `confidence` descending (`high` → `medium` → `low`),
  3. `provider_symbol` ascending (stable tie-breaker only — never a "best guess").
- **Never auto-fetch.** The UI must present the list to the user.
- Surface a `warnings` entry naming the colliding alias and the candidates, e.g. `"'ADA' resolves to multiple Stooq symbols: ada.v (crypto), ada.us (equity) — please pick one."`

## 10. Asset-class filtering

- The caller MAY pass `expected_asset_class` to bias ranking (§9) but the resolver must never *exclude* a candidate based on a hint — the user might be wrong about the hint, and silent exclusion looks identical to "no match".
- If the caller passes `expected_asset_class` AND only one of the L2 candidates matches it, the resolver downgrades the result to `status=match` and lists the un-matching candidates in `warnings` for transparency.

## 11. Confidence and the UI

The catalog's `confidence` column is the only authoritative source. Mapping to UI behavior:

| confidence | meaning | auto-fetch allowed? | UI cue |
|---|---|---|---|
| `high` | manually verified or anchored to a reliable external source | yes | no warning |
| `medium` | inferred from folder + suffix pattern that's been audited at scan time (equity, etf, fx, crypto, index) | yes | small "inferred" tooltip is enough |
| `low` | obscure class where no human-readable description has been verified (bond, money_market, macro, stooq_stock_index, cbbc, derivative_warrant, option, future, reit, depository_receipt) | **no — gated by `allow_low_confidence=True` in `ResolveQuery`** | banner: "This symbol is low-confidence. Verify the description before relying on it." |

## 12. Low-confidence classes

The catalog flags these classes as `confidence=low` by default:

`bond`, `money_market`, `macro`, `stooq_stock_index`, `cbbc`, `derivative_warrant`, `option`, `future`, `reit`, `depository_receipt`.

Resolver behavior for them:

- The catalog already strips any human-readable `name` for these rows (verified: 0 invented `name`s in the QA pass).
- If the resolver hits a low-confidence row AND `allow_low_confidence=False`, return `status=blocked_low_confidence` with the candidate in `candidates` and a `warnings` entry explaining why it was blocked.
- The CBBC and derivative_warrant rows are **ephemeral** — they describe short-lived HKEX structured products that mature and disappear. The resolver should never memoize them across catalog rebuilds; the answer must come from the current catalog file each time. (See `OPEN_QUESTIONS.md`.)

## 13. Why aliases must never be used for fetching

Three reasons, in order of severity:

1. **They collide.** 62 collisions verified across the live catalog (`ADA`, `DAX`, `LINK`, `NEO`, `CAKE`, …). Using an alias as a URL token would silently fetch the wrong instrument.
2. **They are derived.** `display_symbol` and the `alias_*` columns are computed from `provider_symbol` and `asset_class` by `build_symbol_catalog.py:aliases`. Any future rule change there would break fetchers that assumed the old derivation.
3. **Stooq's URL contract is `provider_symbol` only.** The official query is `https://stooq.com/q/d/l/?s=<provider_symbol>&i=d`. No alias form is documented to work — even when it happens to resolve, that's an undocumented coincidence.

A correct fetcher signature looks like:

```python
def fetch_stooq_daily(provider_symbol: str) -> pd.DataFrame: ...
```

Not:

```python
def fetch_stooq_daily(query: str) -> pd.DataFrame: ...  # DO NOT
```

## 14. Unsupported-symbol behavior

When the pipeline ends at "no match":

- `status=no_match`, `candidates=[]`, `match_kind=None` (or `suggested` if L4 had hits).
- `warnings` may contain a single short, user-readable line: e.g. `"No Stooq symbol matched 'ZZZZ'. Try a ticker like 'AAPL', 'EUR/USD', or '^DJI'."`
- The dashboard must NOT fall back to "type it into the Stooq URL and hope." Show the warning.

## 15. Proposed Streamlit UI flow

```
┌─ user enters query in the symbol box ─┐
│                                       │
│       e.g. "EUR/USD" or "ADA"         │
└──────────────┬────────────────────────┘
               │
               ▼
        resolver.resolve(query)
               │
       ┌───────┼───────────────────────────────────────────┐
       │       │                                           │
   match (1)   ambiguous (>1)                          no_match
       │       │                                           │
       │       ▼                                           │
       │   show candidate selector                  show "not found"
       │   (provider_symbol, display, class,        + L4 suggestions
       │    confidence, "use this" buttons)           if any
       │                                                   │
       ▼                                                   ▼
  confidence == "low"?                              user retypes
       │
       ├── yes ─► show warning banner ─► user clicks "continue anyway" ──┐
       │                                                                  │
       └── no  ───────────────────────────────────────────────────────────┤
                                                                          ▼
                                                              fetch_stooq_daily(
                                                                provider_symbol
                                                              )
                                                              → cache → compute
                                                              → render
```

Rules for the UI layer:

1. **Single high/medium match** → run the downstream pipeline automatically.
2. **Single low-confidence match** → show the confidence banner; require a click to proceed (`allow_low_confidence=True` for the next call).
3. **Ambiguous** → show the ranked candidate list; never preselect a "best" one silently.
4. **No match** → show the warning + suggestions; never proceed.
5. The fetch URL must be built from `candidate.provider_symbol` exactly as stored. Do not lowercase, rewrite, or strip anything — the catalog already normalized it at build time.

## 16. Open items

Tracked in `docs/OPEN_QUESTIONS.md`. Items most relevant to the resolver:

- HKEX CBBC/DW ephemeral-mapping policy (catalog rebuild cadence vs UI cache TTL).
- `^_xxx` Stooq stock-index meaning — until verified, treat as `low`.
- Region inference treats `macro/us` as `region=us`; the resolver UI filtering should rely on `asset_class`, not `region`, for class-based gating.
- Macro series code lookup table — until built, macro rows have no human-readable name and the UI must show only the provider_symbol.
