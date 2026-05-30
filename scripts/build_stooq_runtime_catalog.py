"""Build the lightweight runtime catalog for the reusable Stooq fallback bundle.

This script is part of the Stooq market-data fallback / symbol resolver
toolchain. It produces a small, deterministic catalog file consumed by any
Python or Streamlit project that uses Stooq as a fallback data provider
behind yfinance (or as a standalone resolver). It is not specific to any
single dashboard.

Merges three inputs:
  - data/catalog/stooq_symbol_master.csv             (Phase-1 catalog, 39,070 rows)
  - data/catalog/stooq_metadata_enriched_sample.csv  (Phase-3 verified names)
  - data/catalog/stooq_money_market_aliases.csv      (Phase-3 money-market detail)

Writes:
  exports/stooq_market_data_fallback_bundle/data/catalog/stooq_runtime_catalog.csv

Transforms:
  - Drops rows whose asset_class is in DROP_CLASSES (ephemeral / contract-code
    rows that should not appear in the runtime resolver).
  - Drops scan-time columns (folder_path, source_file, frequency,
    file_extension, region) — they are not needed at runtime.
  - For any row whose provider_symbol was enriched, promotes the verified_name
    into the ``name`` column and bumps ``confidence`` to ``high``.
  - For money_market rows, replaces alias_1/2/3 with the structured aliases
    from stooq_money_market_aliases.csv (which already encode BUBOR/WIBOR/etc.
    family, currency, and tenor).
"""
from __future__ import annotations

import csv
from pathlib import Path

MASTER = Path("data/catalog/stooq_symbol_master.csv")
ENRICHED = Path("data/catalog/stooq_metadata_enriched_sample.csv")
MM_ALIASES = Path("data/catalog/stooq_money_market_aliases.csv")
OUT = Path(
    "exports/stooq_market_data_fallback_bundle/data/catalog/stooq_runtime_catalog.csv"
)

DROP_CLASSES = {"cbbc", "derivative_warrant", "option", "future"}

RUNTIME_FIELDS = [
    "provider",
    "provider_symbol",
    "display_symbol",
    "name",
    "asset_class",
    "subclass",
    "country",
    "exchange",
    "alias_1",
    "alias_2",
    "alias_3",
    "confidence",
    "notes",
]


def load_enriched_names(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    with path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["verification_status"] == "verified" and row["verified_name"]:
                out[row["provider_symbol"]] = row["verified_name"]
    return out


def load_money_market_aliases(path: Path) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    with path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            out[row["provider_symbol"]] = row
    return out


def project_row(
    master_row: dict[str, str],
    enriched_names: dict[str, str],
    mm_aliases: dict[str, dict[str, str]],
) -> dict[str, str]:
    ps = master_row["provider_symbol"]
    out_row = {k: master_row.get(k, "") for k in RUNTIME_FIELDS}

    if ps in enriched_names and not out_row["name"]:
        out_row["name"] = enriched_names[ps]

    if ps in mm_aliases:
        mm_row = mm_aliases[ps]
        out_row["name"] = mm_row["verified_name"] or out_row["name"]
        out_row["alias_1"] = mm_row["alias_1"] or out_row["alias_1"]
        out_row["alias_2"] = mm_row["alias_2"]
        out_row["alias_3"] = mm_row["alias_3"]
        out_row["confidence"] = mm_row["confidence_after_enrichment"]
    elif ps in enriched_names:
        out_row["confidence"] = "high"

    return out_row


def main() -> None:
    enriched_names = load_enriched_names(ENRICHED)
    mm_aliases = load_money_market_aliases(MM_ALIASES)

    kept = 0
    dropped = 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with MASTER.open("r", encoding="utf-8", newline="") as fin, OUT.open(
        "w", encoding="utf-8", newline=""
    ) as fout:
        reader = csv.DictReader(fin)
        writer = csv.DictWriter(fout, fieldnames=RUNTIME_FIELDS)
        writer.writeheader()
        for row in reader:
            if row["asset_class"] in DROP_CLASSES:
                dropped += 1
                continue
            writer.writerow(project_row(row, enriched_names, mm_aliases))
            kept += 1

    size = OUT.stat().st_size
    print(f"kept rows:   {kept}")
    print(f"dropped rows: {dropped} (asset_class in {sorted(DROP_CLASSES)})")
    print(f"output:      {OUT} ({size:,} bytes)")


if __name__ == "__main__":
    main()
