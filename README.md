# Stooq Market Data Fallback

Reusable Stooq fallback and symbol resolver scaffold for Python and Streamlit dashboards.

The intended runtime contract is simple: yfinance remains the primary market-data provider, and Stooq is used as a fallback for daily OHLCV data and symbol resolution when yfinance fails, rate-limits, returns empty data, or has mapping issues.

## What This Repo Contains

This repository builds and documents deterministic Stooq catalog and alias infrastructure:

- catalog generation scripts for Stooq folder and symbol metadata
- resolver documentation for mapping user-facing symbols to Stooq provider symbols
- tests for catalog and metadata enrichment rules
- sample catalog outputs under `data/catalog/`
- a generated runtime bundle under `exports/`

`exports/` is generated output and is intentionally ignored by Git. Regenerate it locally with:

```powershell
python scripts/build_stooq_runtime_catalog.py
```

## Runtime Provider Flow

```text
user symbol
-> normalize
-> resolve catalog/aliases
-> try yfinance
-> fallback to Stooq
-> standardize OHLCV
-> cache
-> downstream model
```

## Runtime Usage

Install the package with pandas support:

```powershell
pip install stooq-market-data-fallback
```

Install optional yfinance primary-provider support:

```powershell
pip install "stooq-market-data-fallback[yfinance]"
```

Use the public API:

```python
from stooq_market_data_fallback import get_price_history

history = get_price_history("NVDA", start="2024-01-01")

print(history.provider)
print(history.provider_symbol)
print(history.price_basis)
print(history.data.tail())
```

The return value is a `PriceHistory` dataclass, not just a raw DataFrame. It preserves `provider`, `provider_symbol`, `input_symbol`, `price_basis`, `interval`, and `attempted_providers` so downstream dashboards can explain which provider was used.

U.S. equities and ETFs are the first practical target. Europe, Hong Kong, Japan, FX, and JPY support depends on what exists in the Stooq catalog and should be validated symbol by symbol. See `docs/RUNTIME_USAGE.md`.

## Data Layout

Place downloaded or extracted Stooq research archives under:

```text
data/raw/stooq/
```

Recommended layout:

```text
data/raw/stooq/
|-- d_world_txt/
|   `-- data/daily/world/...
|-- d_us_txt/
|   `-- data/daily/us/...
`-- d_macro_txt/
    `-- data/daily/macro/...
```

Do not commit raw Stooq archives, extracted raw data, cached HTML, generated manifests, or full historical OHLCV data. `data/raw/`, `data/interim/`, and `exports/` are ignored except for placeholder README files.

## Catalog Build

From the project root:

```powershell
python scripts/scan_stooq_tree.py --raw-root data/raw/stooq --out data/interim/stooq_manifest.csv --sample-rows 3
python scripts/build_symbol_catalog.py --manifest data/interim/stooq_manifest.csv --out data/catalog/stooq_symbol_master_sample.csv --sample-size 300
python scripts/build_stooq_runtime_catalog.py
```

## Guardrail

Do not use an LLM to guess symbols at runtime. Use deterministic catalog and alias rules for production symbol resolution.
