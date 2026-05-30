# Stooq Symbol Lab

A separate research scaffold for reverse-engineering Stooq historical-data folder structure, symbol naming conventions, and a deterministic symbol catalog for later integration into `ma_distance_lab_streamlit_ready`.

## Goal

Build a clean Stooq taxonomy and catalog/spec without polluting the production Streamlit app repo.

This project is **not** the dashboard. It is a data-research workspace where Claude Code can inspect Stooq folder/file naming patterns and generate:

- `docs/STOOQ_SYMBOL_TAXONOMY.md`
- `docs/STOOQ_PROVIDER_ARCHITECTURE.md`
- `docs/OPEN_QUESTIONS.md`
- `data/catalog/stooq_symbol_master_sample.csv`
- `data/catalog/stooq_symbol_master.csv`
- scripts for scanning and catalog generation

## Where to put Stooq data

Extract your downloaded Stooq archives under:

```text
data/raw/stooq/
```

Recommended layout:

```text
data/raw/stooq/
├── d_world_txt/
│   └── data/daily/world/...
├── d_us_txt/
│   └── data/daily/us/...
└── d_macro_txt/
    └── data/daily/macro/...
```

Do **not** commit raw Stooq files to GitHub. `data/raw/` is gitignored.

## First run

From the project root:

```powershell
python scripts/scan_stooq_tree.py --raw-root data/raw/stooq --out data/interim/stooq_manifest.csv --sample-rows 3
python scripts/build_symbol_catalog.py --manifest data/interim/stooq_manifest.csv --out data/catalog/stooq_symbol_master_sample.csv --sample-size 300
```

Then ask Claude Code to review the manifest/catalog and write the taxonomy docs.

## Intended production architecture later

```text
User query: QQQ
↓
resolver maps QQQ -> qqq.us
↓
Stooq provider fetches https://stooq.com/q/d/l/?s=qqq.us&i=d
↓
cache result
↓
dashboard computes MA distance
```

## Important guardrail

Do not use an LLM to guess symbols at runtime. Use Claude to infer and document patterns now, then implement a deterministic resolver/catalog later.
