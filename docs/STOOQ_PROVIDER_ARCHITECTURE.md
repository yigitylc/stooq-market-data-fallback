# Stooq Provider Architecture for MA Distance Lab

Status: draft scaffold.

## Objective

Design a deterministic Stooq provider and symbol resolver that can later plug into `ma_distance_lab_streamlit_ready`.

## Target runtime flow

```text
User query
↓
normalize query
↓
resolve against catalog and aliases
↓
if exactly one high-confidence match:
    fetch provider symbol from Stooq
else:
    show match picker / clean error
↓
standardize OHLCV schema
↓
cache result
↓
dashboard computes features
```

## Provider order proposal

For Streamlit Cloud:

```text
stooq,yahoo
```

For local development:

```text
yahoo,stooq
```

With environment override:

```text
MARKET_DATA_PROVIDER_ORDER=stooq,yahoo
```

## Key design constraints

- Never rely on live LLM guessing at runtime.
- Use deterministic catalog/resolver.
- Keep Yahoo/yfinance optional on Streamlit Cloud.
- Stooq dynamic CSV fetch should be per-symbol, not bulk archive loading.
- Bulk archives are only for research/catalog generation.

## Integration modules later

Suggested future dashboard modules:

```text
src/ma_distance_lab/providers/stooq.py
src/ma_distance_lab/providers/yahoo.py
src/ma_distance_lab/symbols/catalog.py
src/ma_distance_lab/symbols/resolver.py
```
