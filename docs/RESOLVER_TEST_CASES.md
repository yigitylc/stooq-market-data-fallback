# Stooq Resolver — Test Cases

Status: Phase-2 design (2026-05-26). Docs only.

Conformance suite for any implementation of `STOOQ_RESOLVER_SPEC.md`. Each row is the expected `ResolveResult` for a given `ResolveQuery(raw=...)`, given the current `data/catalog/stooq_symbol_master.csv` (39,070 rows). Re-run after any catalog rebuild.

Conventions in the tables:

- `status` is one of `match` / `ambiguous` / `no_match` / `blocked_low_confidence`.
- `provider_symbol(s)` lists every candidate's `provider_symbol`; for `match` there's exactly one.
- `match_kind` reflects which pipeline stage produced the result (`exact_provider`, `exact_alias`, `normalized`, `suggested`, or `—`).
- `note` is the test rationale, not part of the API output.

## A. User-requested anchors

These cover every input the user named in the brief.

| # | raw input | normalized (L0) | status | match_kind | provider_symbol(s) | note |
|---|---|---|---|---|---|---|
| A1 | `QQQ` | `qqq` | match | exact_alias | `qqq.us` | alias_1=`QQQ` |
| A2 | `SPY` | `spy` | match | exact_alias | `spy.us` | alias_1=`SPY` |
| A3 | `AAPL` | `aapl` | match | exact_alias | `aapl.us` | alias_1=`AAPL` |
| A4 | `BRK-B` | `brk-b` | match | exact_alias | `brk-b.us` | alias_3=`brk-b-us`? No — `brk-b` hits via the lowercased `BRK-B` display |
| A5 | `brk.b` | `brk.b` | match | **normalized** (rule 3a, `.`→`-`) | `brk-b.us` | proves the dot→hyphen retry; the literal `brk.b` does **not** appear anywhere in the alias index |
| A6 | `EUR/USD` | `eur/usd` | match | exact_alias | `eurusd` | alias_1=`EUR/USD` |
| A7 | `EURUSD=X` | `eurusd=x` | match | exact_alias | `eurusd` | alias_3=`EURUSD=X` |
| A8 | `ADA` | `ada` | match | exact_alias | `ada.v` | alias_1=`ADA`; `ada.us` does not exist in the catalog so there's no collision **for this query** |
| A9 | `ADA-USD` | `ada-usd` | match | exact_alias | `ada.v` | alias_2=`ADA-USD` |
| A10 | `^DJI` | `^dji` | match | exact_alias | `^dji` | display_symbol=`^DJI` (also = provider_symbol, but L1 wins anyway) |
| A11 | `DJI` | `dji` | match | exact_alias | `^dji` | alias_2=`DJI` |
| A12 | `SPX` | `spx` | match | exact_alias | `^spx` | alias_2=`SPX` |
| A13 | `ZZZZ` (unknown) | `zzzz` | no_match | suggested or `—` | `[]` | clean message; L4 may emit `did you mean: zazzt.us, zzz.us, …` |
| A14 | (ambiguous, e.g. `LINK`) | `link` | ambiguous | exact_alias | `link.us`, `link.v` | both rows hold `LINK` as alias_1; resolver returns the ranked list, never auto-picks |

## B. Other behaviors worth pinning down

| # | raw input | reason it matters | expected status | expected provider_symbol(s) |
|---|---|---|---|---|
| B1 | `aapl.us` | exact provider_symbol must win cleanly | match (`exact_provider`) | `aapl.us` |
| B2 | `aapl-us` | hyphen form of the provider_symbol — must NOT be treated as a different row | match (`exact_alias`, alias_3) | `aapl.us` |
| B3 | `EURUSD` | compact 6-char form | match (`exact_alias`, alias_2) | `eurusd` |
| B4 | `^spx` | provider_symbol exact even when last_date is missing from the manifest | match (`exact_provider`) | `^spx` |
| B5 | leading/trailing whitespace `"  aapl  "` | normalization trim | match | `aapl.us` |
| B6 | `Aapl.US` (mixed case) | case-insensitive provider_symbol match | match (`exact_provider`) | `aapl.us` |
| B7 | empty string `""` | guard | no_match | `[]` |
| B8 | a known low-confidence symbol, e.g. `1musy.b`, with `allow_low_confidence=False` | gate must trip | blocked_low_confidence | `1musy.b` (in `candidates` for transparency) |
| B9 | same as B8 with `allow_low_confidence=True` | gate must release | match (`exact_provider`) | `1musy.b` |
| B10 | a known CBBC code (e.g. one row from `d_hk_txt/.../hkex cbbcs/`) | ephemeral-product gate | blocked_low_confidence by default | the row's provider_symbol |
| B11 | `eur/usd` plus `expected_asset_class="fx"` | hint matches sole candidate | match | `eurusd`; no warning |
| B12 | `LINK` plus `expected_asset_class="crypto"` | hint disambiguates the L2 collision | match (with `warnings` listing the un-picked `link.us`) | `link.v` |
| B13 | `LINK` plus `expected_asset_class="bond"` | hint matches NONE of the candidates | ambiguous (NOT no_match) | `link.us`, `link.v`; ranking by `confidence`, hint did not narrow |

## C. Negative tests (things that must NOT happen)

| # | scenario | required behavior |
|---|---|---|
| C1 | resolver returns multiple candidates AND the UI fetches the first one anyway | **disallowed by the spec** — the fetcher signature is `fetch(provider_symbol: str)`, the UI must surface the selector |
| C2 | resolver applies edit-distance to find `aapl` from `aaap` | **disallowed** — no fuzzy at runtime; the user must see "no match" and pick from suggestions |
| C3 | resolver lowercases the provider_symbol before returning it | **disallowed** — the catalog already stores the canonical case; passing it through unchanged is the contract |
| C4 | adding a new alias that collides with an existing provider_symbol | catch in the §6 collision-audit one-liner in `STOOQ_ALIAS_RULES.md` |
| C5 | fetcher receives an alias instead of a provider_symbol | the fetcher must reject — `fetch("AAPL")` should raise / 4xx, never silently work |

## D. How to run this suite later

When a real implementation lands (out of scope for this phase), expose a thin `resolve(raw, expected_asset_class=None, allow_low_confidence=False)` and assert the outcomes above against the live catalog. Suggested skeleton (illustrative — not committed code):

```python
# pseudocode — implement in the dashboard repo, NOT here.
CASES = [
    ("QQQ",      None,    False, "match",      "exact_alias",      ["qqq.us"]),
    ("SPY",      None,    False, "match",      "exact_alias",      ["spy.us"]),
    ("brk.b",    None,    False, "match",      "normalized",       ["brk-b.us"]),
    ("EURUSD=X", None,    False, "match",      "exact_alias",      ["eurusd"]),
    ("ADA",      None,    False, "match",      "exact_alias",      ["ada.v"]),
    ("DJI",      None,    False, "match",      "exact_alias",      ["^dji"]),
    ("LINK",     None,    False, "ambiguous",  "exact_alias",      ["link.us", "link.v"]),
    ("LINK",    "crypto", False, "match",      "exact_alias",      ["link.v"]),
    ("ZZZZ",     None,    False, "no_match",   None,               []),
    # ... (full table above)
]

for raw, expected_class, allow_low, want_status, want_kind, want_ps in CASES:
    got = resolve(raw, expected_asset_class=expected_class, allow_low_confidence=allow_low)
    assert got.status == want_status
    assert got.match_kind == want_kind
    assert [c.provider_symbol for c in got.candidates] == want_ps
```

## E. Re-running after any catalog rebuild

Since the catalog is frozen at the moment Phase-1 ran (2026-05-26), every test in §A and §B is implicitly versioned to **39,070 rows**. After a catalog rebuild:

1. Re-run the collision audit from `STOOQ_ALIAS_RULES.md` §6.
2. Re-confirm anchor presence with the §A inputs.
3. If A8 (`ADA`) ever flips from `match` to `ambiguous`, that means a new `ada.us` row appeared in the catalog — update the suite, do not paper over it.
4. If A14 (`LINK`) ever flips from `ambiguous` to `match`, that means a row disappeared — also update the suite, do not paper over it.
