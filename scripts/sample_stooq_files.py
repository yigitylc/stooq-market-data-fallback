from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a representative Stooq file inspection report from manifest samples.")
    parser.add_argument("--manifest", default="data/interim/stooq_manifest.csv")
    parser.add_argument("--out", default="docs/SAMPLE_FILE_INSPECTION.md")
    parser.add_argument("--per-class", type=int, default=5)
    args = parser.parse_args()

    manifest_path = Path(args.manifest)
    if not manifest_path.exists():
        raise SystemExit(f"Manifest not found: {manifest_path}")

    with manifest_path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    by_class: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        by_class[row.get("inferred_asset_class", "unknown")].append(row)

    lines = ["# Sample Stooq File Inspection", ""]
    for asset_class in sorted(by_class):
        lines.append(f"## {asset_class}")
        lines.append("")
        for row in by_class[asset_class][: args.per_class]:
            lines.append(f"### `{row['provider_symbol']}`")
            lines.append("")
            lines.append(f"- Path: `{row['relative_path']}`")
            lines.append(f"- Folder: `{row['folder_path']}`")
            lines.append(f"- Size bytes: `{row['file_size_bytes']}`")
            lines.append(f"- First date: `{row.get('first_date', '')}`")
            lines.append(f"- Last date: `{row.get('last_date', '')}`")
            lines.append("- Sample lines:")
            sample = row.get("sample_lines", "")
            if sample:
                for item in sample.split(" || "):
                    lines.append(f"  - `{item}`")
            lines.append("")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote sample inspection report to {out}")


if __name__ == "__main__":
    main()
