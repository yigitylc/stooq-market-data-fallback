from __future__ import annotations

import argparse
import csv
import io
import os
import zipfile
from pathlib import Path, PurePosixPath
from typing import Iterator


TEXT_SUFFIXES = {".txt", ".csv", ".b", ".m", ".v", ".us", ""}

# Deflate has no random-access tail seek. For zip members above this size we
# skip last_date rather than fully decompress a large OHLCV file just to read
# the final row. Keeps the scan honest to the "do not read full files" rule.
ZIP_LASTDATE_MAX_BYTES = 2 * 1024 * 1024


def infer_frequency(parts: tuple[str, ...]) -> str:
    lowered = [p.lower() for p in parts]
    for key in ("daily", "hourly", "5 min", "5min", "5_min"):
        if key in lowered:
            return key.replace("_", " ")
    return "unknown"


def infer_region(parts: tuple[str, ...]) -> str:
    lowered = [p.lower() for p in parts]
    for key in ("us", "world", "macro", "uk", "jp", "hk", "pl", "hu"):
        if key in lowered:
            return key
    return "unknown"


def infer_asset_class(parts: tuple[str, ...]) -> str:
    text = "/".join(p.lower() for p in parts)
    # US, HK and JP listing tokens for equities/ETFs.
    if any(t in text for t in ("nasdaq stocks", "nyse stocks", "nysemkt stocks",
                                "hkex stocks", "tse stocks")):
        return "equity"
    if any(t in text for t in ("nasdaq etfs", "nyse etfs", "nysemkt etfs",
                                "hkex etfs", "tse etfs")):
        return "etf"
    if "hkex reits" in text:
        return "reit"
    if "hkex drs" in text:
        return "depository_receipt"
    if "hkex cbbcs" in text:
        return "cbbc"
    if "hkex dws" in text:
        return "derivative_warrant"
    if "tse options" in text:
        return "option"
    if "tse futures" in text:
        return "future"
    if "cryptocurrencies" in text:
        return "crypto"
    if "currencies" in text:
        return "fx"
    if "money market" in text:
        return "money_market"
    if "bonds" in text:
        return "bond"
    if "stooq stocks indices" in text:
        return "stooq_stock_index"
    if "indices" in text:
        return "index"
    if "macro" in text:
        return "macro"
    return "unknown"


def safe_read_lines_from_path(path: Path, max_lines: int) -> list[str]:
    lines: list[str] = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for _ in range(max_lines):
                line = handle.readline()
                if not line:
                    break
                lines.append(line.rstrip("\n\r"))
    except Exception as exc:  # noqa: BLE001 - scanner should continue
        lines.append(f"<READ_ERROR: {type(exc).__name__}: {exc}>")
    return lines


def _date_from_row(row: str) -> str:
    # Stooq CSV schema: <TICKER>,<PER>,<DATE>,<TIME>,<OPEN>,<HIGH>,<LOW>,<CLOSE>,<VOL>,<OPENINT>
    # DATE is the third column (index 2), formatted YYYYMMDD.
    parts = row.split(",")
    return parts[2] if len(parts) > 2 else ""


def find_first_last_date_from_path(path: Path) -> tuple[str, str]:
    first_date = ""
    last_date = ""
    try:
        with path.open("rb") as handle:
            handle.readline()  # header
            second = handle.readline().decode("utf-8", errors="replace").strip()
            first_date = _date_from_row(second)

            try:
                handle.seek(0, os.SEEK_END)
                pos = handle.tell()
                buffer = bytearray()
                while pos > 0 and len(buffer) < 4096:
                    pos -= 1
                    handle.seek(pos)
                    char = handle.read(1)
                    if char == b"\n" and buffer:
                        break
                    buffer.extend(char)
                last = bytes(reversed(buffer)).decode("utf-8", errors="replace").strip()
                last_date = _date_from_row(last)
            except OSError:
                last_date = ""
    except Exception:
        return "", ""
    return first_date, last_date


def read_zip_member_metadata(
    zf: zipfile.ZipFile, info: zipfile.ZipInfo, sample_rows: int
) -> tuple[list[str], str, str]:
    """Single streaming pass over one zip member.

    Returns (sample_lines, first_date, last_date). last_date is left empty
    when info.file_size > ZIP_LASTDATE_MAX_BYTES — deflate has no tail-seek,
    so we refuse to fully decompress large files just for one row.
    """
    sample: list[str] = []
    first_date = ""
    last_data_line = ""
    collect_last = info.file_size <= ZIP_LASTDATE_MAX_BYTES
    needed_for_sample = max(sample_rows + 1, 1)

    try:
        with zf.open(info, "r") as raw:
            wrapper = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="")
            for idx, line in enumerate(wrapper):
                stripped = line.rstrip("\r\n")
                if idx < needed_for_sample:
                    sample.append(stripped)
                if idx == 1:
                    first_date = _date_from_row(stripped)
                if collect_last and stripped.strip():
                    last_data_line = stripped
                if not collect_last and idx + 1 >= needed_for_sample:
                    break
    except Exception as exc:  # noqa: BLE001 - scanner should continue
        if not sample:
            sample.append(f"<READ_ERROR: {type(exc).__name__}: {exc}>")
        return sample, first_date, ""

    last_date = _date_from_row(last_data_line) if collect_last else ""
    return sample, first_date, last_date


def iter_filesystem_records(raw_root: Path, sample_rows: int) -> Iterator[dict]:
    for path in sorted(raw_root.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() == ".zip":
            continue  # zips are handled by iter_zip_records
        rel_str = str(path.relative_to(raw_root)).replace("\\", "/")
        first_date, last_date = find_first_last_date_from_path(path)
        sample = safe_read_lines_from_path(path, max(sample_rows + 1, 1))
        yield {
            "relative_path": rel_str,
            "file_size_bytes": path.stat().st_size,
            "sample_lines": sample,
            "first_date": first_date,
            "last_date": last_date,
        }


def iter_zip_records(
    raw_root: Path, sample_rows: int, only_archive: str | None = None
) -> Iterator[dict]:
    zips = sorted(raw_root.glob("*.zip"))
    if only_archive:
        zips = [p for p in zips if p.name == only_archive]
    for zip_path in zips:
        archive_stem = zip_path.stem
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                for info in sorted(zf.infolist(), key=lambda i: i.filename):
                    if info.is_dir() or info.file_size == 0:
                        continue
                    inner = info.filename.replace("\\", "/")
                    sample, first_date, last_date = read_zip_member_metadata(zf, info, sample_rows)
                    yield {
                        "relative_path": f"{archive_stem}/{inner}",
                        "file_size_bytes": info.file_size,
                        "sample_lines": sample,
                        "first_date": first_date,
                        "last_date": last_date,
                    }
        except zipfile.BadZipFile:
            continue


def iter_records(
    raw_root: Path, sample_rows: int, only_archive: str | None = None
) -> Iterator[dict]:
    if only_archive is None:
        yield from iter_filesystem_records(raw_root, sample_rows)
    yield from iter_zip_records(raw_root, sample_rows, only_archive=only_archive)


def scan(
    raw_root: Path,
    out_path: Path,
    sample_rows: int,
    only_archive: str | None = None,
) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "relative_path",
        "folder_path",
        "filename",
        "provider_symbol",
        "file_suffix",
        "file_size_bytes",
        "inferred_frequency",
        "inferred_region",
        "inferred_asset_class",
        "first_date",
        "last_date",
        "sample_lines",
    ]

    row_count = 0
    with out_path.open("w", newline="", encoding="utf-8") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()

        for record in iter_records(raw_root, sample_rows, only_archive=only_archive):
            rel = PurePosixPath(record["relative_path"])
            parts = tuple(rel.parts)
            folder = str(rel.parent)
            filename = rel.name
            provider_symbol = filename[:-4] if filename.lower().endswith(".txt") else filename
            file_suffix = "".join(rel.suffixes)

            writer.writerow(
                {
                    "relative_path": record["relative_path"],
                    "folder_path": folder,
                    "filename": filename,
                    "provider_symbol": provider_symbol,
                    "file_suffix": file_suffix,
                    "file_size_bytes": record["file_size_bytes"],
                    "inferred_frequency": infer_frequency(parts),
                    "inferred_region": infer_region(parts),
                    "inferred_asset_class": infer_asset_class(parts),
                    "first_date": record["first_date"],
                    "last_date": record["last_date"],
                    "sample_lines": " || ".join(record["sample_lines"]),
                }
            )
            row_count += 1

    return row_count


def main() -> None:
    parser = argparse.ArgumentParser(description="Scan a local Stooq historical data tree into a manifest.")
    parser.add_argument("--raw-root", default="data/raw/stooq", help="Root folder containing Stooq archives or extracted folders.")
    parser.add_argument("--out", default="data/interim/stooq_manifest.csv", help="Output manifest CSV path.")
    parser.add_argument("--sample-rows", type=int, default=3, help="Number of representative data rows to sample per file.")
    parser.add_argument(
        "--only-archive",
        default=None,
        help="Limit scanning to a single zip filename (e.g. d_macro_txt.zip) — for smoke testing.",
    )
    args = parser.parse_args()

    raw_root = Path(args.raw_root)
    if not raw_root.exists():
        raise SystemExit(f"Raw root does not exist: {raw_root}. Put Stooq data under data/raw/stooq first.")

    row_count = scan(
        raw_root=raw_root,
        out_path=Path(args.out),
        sample_rows=args.sample_rows,
        only_archive=args.only_archive,
    )
    print(f"Wrote {row_count} rows to {args.out}")


if __name__ == "__main__":
    main()
