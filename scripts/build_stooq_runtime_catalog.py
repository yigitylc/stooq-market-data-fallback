"""Build the lightweight runtime catalog for the reusable Stooq package.

This script is part of the Stooq market-data fallback / symbol resolver
toolchain. It produces a small, deterministic catalog file consumed by Python
or Streamlit projects that use Stooq as a fallback data provider behind
yfinance. It is not specific to any dashboard.

Inputs:
  - data/catalog/stooq_symbol_master.csv
  - data/catalog/stooq_metadata_enriched_sample.csv
  - data/catalog/stooq_money_market_aliases.csv

Writes:
  - exports/stooq_market_data_fallback_bundle/data/catalog/stooq_runtime_catalog.csv
  - src/stooq_market_data_fallback/data/stooq_runtime_catalog.csv

The exports path is generated and ignored. The src path is committed package
metadata, so downstream imports work without raw Stooq archives.
"""
from __future__ import annotations

import csv
from pathlib import Path

MASTER = Path("data/catalog/stooq_symbol_master.csv")
ENRICHED = Path("data/catalog/stooq_metadata_enriched_sample.csv")
MM_ALIASES = Path("data/catalog/stooq_money_market_aliases.csv")
EXPORT_OUT = Path(
    "exports/stooq_market_data_fallback_bundle/data/catalog/stooq_runtime_catalog.csv"
)
PACKAGE_OUT = Path("src/stooq_market_data_fallback/data/stooq_runtime_catalog.csv")
OUTPUTS = [EXPORT_OUT, PACKAGE_OUT]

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


def build_runtime_rows() -> tuple[list[dict[str, str]], int]:
    enriched_names = load_enriched_names(ENRICHED)
    mm_aliases = load_money_market_aliases(MM_ALIASES)
    rows: list[dict[str, str]] = []
    dropped = 0

    with MASTER.open("r", encoding="utf-8", newline="") as fin:
        for row in csv.DictReader(fin):
            if row["asset_class"] in DROP_CLASSES:
                dropped += 1
                continue
            rows.append(project_row(row, enriched_names, mm_aliases))

    return rows, dropped


def write_runtime_catalog(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fout:
        writer = csv.DictWriter(fout, fieldnames=RUNTIME_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    rows, dropped = build_runtime_rows()
    for out_path in OUTPUTS:
        write_runtime_catalog(out_path, rows)

    print(f"kept rows:   {len(rows)}")
    print(f"dropped rows: {dropped} (asset_class in {sorted(DROP_CLASSES)})")
    for out_path in OUTPUTS:
        print(f"output:      {out_path} ({out_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
