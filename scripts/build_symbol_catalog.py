from __future__ import annotations

import argparse
import csv
from pathlib import Path


FIELDNAMES = [
    "provider",
    "provider_symbol",
    "display_symbol",
    "name",
    "asset_class",
    "subclass",
    "country",
    "exchange",
    "region",
    "folder_path",
    "frequency",
    "file_extension",
    "source_file",
    "alias_1",
    "alias_2",
    "alias_3",
    "confidence",
    "notes",
]


def display_symbol(provider_symbol: str, asset_class: str) -> str:
    sym = provider_symbol
    if asset_class in {"equity", "etf"} and sym.lower().endswith(".us"):
        return sym[:-3].upper().replace(".", "-")
    if asset_class == "crypto" and sym.lower().endswith(".v"):
        return sym[:-2].upper()
    if asset_class == "fx" and len(sym) == 6:
        return f"{sym[:3].upper()}/{sym[3:].upper()}"
    return sym.upper()


def infer_subclass(folder_path: str, asset_class: str) -> str:
    f = folder_path.lower()
    if asset_class in {"equity", "etf"}:
        if "nasdaq" in f:
            return "nasdaq"
        if "nyse mkt" in f or "nysemkt" in f:
            return "nyse_mkt"
        if "nyse" in f:
            return "nyse"
    if asset_class == "fx":
        if "major" in f:
            return "major"
        if "other" in f:
            return "other"
    return ""


def infer_country(folder_path: str, provider_symbol: str, asset_class: str) -> str:
    f = folder_path.lower()
    if "/us/" in f or f.endswith("/us") or asset_class in {"equity", "etf"} and provider_symbol.lower().endswith(".us"):
        return "US"
    if "/world/" in f:
        return "global"
    return ""


def infer_exchange(folder_path: str, asset_class: str) -> str:
    f = folder_path.lower()
    if asset_class in {"equity", "etf"}:
        if "nasdaq" in f:
            return "NASDAQ"
        if "nyse mkt" in f or "nysemkt" in f:
            return "NYSE MKT"
        if "nyse" in f:
            return "NYSE"
    return ""


def aliases(provider_symbol: str, asset_class: str) -> tuple[str, str, str]:
    disp = display_symbol(provider_symbol, asset_class)
    if asset_class in {"equity", "etf"}:
        return disp, provider_symbol.lower(), provider_symbol.lower().replace(".", "-")
    if asset_class == "crypto":
        return disp, f"{disp}-USD", provider_symbol.lower()
    if asset_class == "fx" and "/" in disp:
        compact = disp.replace("/", "")
        return disp, compact, f"{compact}=X"
    if asset_class == "index":
        return disp, disp.replace("^", ""), provider_symbol.lower()
    return disp, provider_symbol.lower(), ""


def confidence(asset_class: str) -> str:
    if asset_class in {"equity", "etf", "fx", "crypto", "index"}:
        return "medium"
    if asset_class in {
        "bond", "money_market", "macro", "stooq_stock_index",
        "reit", "depository_receipt", "cbbc", "derivative_warrant",
        "option", "future",
    }:
        return "low"
    return "low"


def notes_for(asset_class: str) -> str:
    if asset_class in {"bond", "money_market", "macro"}:
        return "Symbol exists in Stooq tree; human-readable description requires metadata verification."
    if asset_class in {"cbbc", "derivative_warrant"}:
        return "HKEX structured product (CBBC / DW); short-lived contract, not a primary listing."
    if asset_class in {"option", "future"}:
        return "TSE derivative contract; mapping to a single user-facing symbol is not guaranteed."
    if asset_class in {"reit", "depository_receipt"}:
        return "HKEX REIT / DR; trades like equity but classified separately for catalog clarity."
    return ""


def build_catalog(manifest_path: Path, out_path: Path, sample_size: int | None) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with manifest_path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    if sample_size and sample_size > 0:
        # Representative sampling: keep order but cap per asset class.
        by_class: dict[str, list[dict[str, str]]] = {}
        for row in rows:
            by_class.setdefault(row.get("inferred_asset_class", "unknown"), []).append(row)
        selected: list[dict[str, str]] = []
        classes = sorted(by_class)
        per_class = max(sample_size // max(len(classes), 1), 1)
        for cls in classes:
            selected.extend(by_class[cls][:per_class])
        rows = selected[:sample_size]

    with out_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()

        for row in rows:
            provider_symbol = row["provider_symbol"]
            asset_class = row.get("inferred_asset_class", "unknown")
            folder_path = row.get("folder_path", "")
            alias_1, alias_2, alias_3 = aliases(provider_symbol, asset_class)

            writer.writerow(
                {
                    "provider": "stooq",
                    "provider_symbol": provider_symbol,
                    "display_symbol": display_symbol(provider_symbol, asset_class),
                    "name": "",
                    "asset_class": asset_class,
                    "subclass": infer_subclass(folder_path, asset_class),
                    "country": infer_country(folder_path, provider_symbol, asset_class),
                    "exchange": infer_exchange(folder_path, asset_class),
                    "region": row.get("inferred_region", ""),
                    "folder_path": folder_path,
                    "frequency": row.get("inferred_frequency", ""),
                    "file_extension": row.get("file_suffix", ""),
                    "source_file": row.get("relative_path", ""),
                    "alias_1": alias_1,
                    "alias_2": alias_2,
                    "alias_3": alias_3,
                    "confidence": confidence(asset_class),
                    "notes": notes_for(asset_class),
                }
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a draft Stooq symbol catalog from a scan manifest.")
    parser.add_argument("--manifest", default="data/interim/stooq_manifest.csv")
    parser.add_argument("--out", default="data/catalog/stooq_symbol_master_sample.csv")
    parser.add_argument("--sample-size", type=int, default=300, help="0 means full catalog.")
    args = parser.parse_args()

    sample_size = None if args.sample_size == 0 else args.sample_size
    build_catalog(Path(args.manifest), Path(args.out), sample_size)
    print(f"Wrote catalog to {args.out}")


if __name__ == "__main__":
    main()
