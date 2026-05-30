# Stooq Market Data Fallback Architecture

Status: draft scaffold.

## Objective

Define a reusable Stooq fallback provider and deterministic symbol resolver for Python and Streamlit dashboards.

The runtime contract is:

- yfinance is the primary provider.
- Stooq is the fallback provider for daily OHLCV and symbol resolution.
- Symbol matching is deterministic and catalog-backed.
- Provider output preserves enough metadata for downstream models to understand price basis.

## Target Runtime Flow

```text
user symbol
-> normalize query
-> resolve against catalog and aliases
-> local cache
-> yfinance primary
-> Stooq fallback
-> graceful error
-> standardize OHLCV schema
-> cache result
-> downstream model
```

## Provider Order

The default provider order is:

```text
local cache -> yfinance primary -> Stooq fallback -> graceful error
```

The local cache should be checked before external provider calls. yfinance should be tried first for live dashboard use. Stooq should be used when yfinance fails, rate-limits, returns empty data, or cannot resolve a symbol cleanly. If both providers fail, return a clean error that includes attempted symbols and providers without guessing at runtime.

## Generic Package Shape

Suggested package modules for an integrating application:

```text
src/market_data/providers/yfinance_provider.py
src/market_data/providers/stooq_provider.py
src/market_data/symbols/catalog.py
src/market_data/symbols/resolver.py
src/market_data/cache.py
```

The exact package name can vary by downstream project, but the separation should remain:

- provider clients fetch data
- resolver code maps user symbols to provider symbols
- cache code stores standardized OHLCV frames
- downstream models consume provider-neutral data

## Key Design Constraints

- Never rely on live LLM guessing at runtime.
- Use deterministic catalog and alias rules.
- Stooq dynamic CSV fetch should be per-symbol, not bulk archive loading.
- Bulk Stooq archives are only for research and catalog generation.
- Preserve attempted provider symbols for debugging failed resolutions.
- Do not silently treat Stooq close as yfinance adjusted close.

## Adjusted-Close Caveat

yfinance commonly exposes adjusted-close data, while Stooq daily CSV output provides OHLCV fields with provider-specific price semantics. A Stooq `close` value should not be silently treated as yfinance adjusted close.

Standardized output should preserve a `price_basis` field, or equivalent metadata, so downstream models know whether a series came from yfinance adjusted data, yfinance raw close, or Stooq close.
