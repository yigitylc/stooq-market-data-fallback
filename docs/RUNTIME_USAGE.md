# Runtime Usage

This package provides a reusable market-data fallback layer for Python and Streamlit dashboards.

The default provider flow is:

```text
local cache -> yfinance primary -> Stooq fallback -> graceful error
```

## Install

Base install:

```powershell
pip install stooq-market-data-fallback
```

Optional yfinance primary provider:

```powershell
pip install "stooq-market-data-fallback[yfinance]"
```

If yfinance is not installed, the package records a graceful unavailable attempt and can still fall back to Stooq when `fallback=True`.

## Python API

```python
from stooq_market_data_fallback import get_price_history

history = get_price_history(
    "NVDA",
    start="2024-01-01",
    interval="1d",
    preferred_provider="yfinance",
    fallback=True,
)

print(history.provider)          # "yfinance" or "stooq"
print(history.provider_symbol)   # e.g. "NVDA" or "nvda.us"
print(history.price_basis)       # explicit close semantics
print(history.data.head())       # pandas DataFrame: open, high, low, close, volume
```

`get_price_history` returns a `PriceHistory` dataclass with:

- `data`: standardized daily OHLCV DataFrame
- `provider`: provider that produced the result
- `provider_symbol`: provider-native symbol used for fetch
- `input_symbol`: original user symbol
- `price_basis`: one of `yfinance_adjusted_close`, `yfinance_close`, or `stooq_close`
- `interval`: requested interval
- `attempted_providers`: structured diagnostics for cache/provider attempts

## Price Basis

Stooq close is not silently treated as yfinance adjusted close. Downstream models should inspect `price_basis` before comparing or merging series.

Expected values:

- `yfinance_adjusted_close`
- `yfinance_close`
- `stooq_close`

## Stooq Scope

Stooq fallback is daily OHLCV-oriented only. It should not be used as a replacement for yfinance adjusted close, dividends, splits, options, fundamentals, intraday data, or metadata.

U.S. equities and ETFs are the first practical target because the catalog contains clear mappings such as `NVDA -> nvda.us`, `AAPL -> aapl.us`, `SPY -> spy.us`, and `QQQ -> qqq.us`.

Europe, Hong Kong, Japan, FX, and JPY support depends on catalog presence and per-symbol validation. Do not claim universal coverage. Use the runtime validation script before relying on a new market or symbol family.

## Resolution Validation CLI

Resolver-only validation, with no live network:

```powershell
python scripts/validate_runtime_resolution.py NVDA AAPL SPY QQQ USDJPY 2800.hk 1305.jp
```

Machine-readable output:

```powershell
python scripts/validate_runtime_resolution.py NVDA AAPL --json
```

Optional live Stooq daily CSV availability check:

```powershell
python scripts/validate_runtime_resolution.py NVDA AAPL --fetch-stooq
```

The capability report includes:

- input symbol
- resolution status
- Stooq provider symbol
- asset class
- country
- exchange
- confidence
- candidate count
- Stooq fetch availability when requested
- whether the result is daily OHLCV only

## Error Handling

The resolver never guesses. If a symbol cannot be resolved deterministically, the public API raises a structured `MarketDataError` subtype with attempted providers and candidates where available.

If multiple Stooq matches exist, the API exposes match candidates instead of silently selecting one. A dashboard should show those candidates to the user.
