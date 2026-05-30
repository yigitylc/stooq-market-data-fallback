from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from stooq_market_data_fallback.providers.stooq_provider import StooqProvider  # noqa: E402
from stooq_market_data_fallback.symbols.resolver import resolve_symbol  # noqa: E402

DEFAULT_SYMBOLS = [
    "NVDA",
    "AAPL",
    "SPY",
    "QQQ",
    "EWJ",
    "FXI",
    "USDJPY",
    "EUR/JPY",
    "2800.hk",
    "1305.jp",
    "^DAX",
]


def report_symbol(symbol: str, *, fetch_stooq: bool) -> dict[str, object]:
    resolved = resolve_symbol(symbol)
    candidate = resolved.candidates[0] if resolved.candidates else None
    row: dict[str, object] = {
        "input_symbol": symbol,
        "resolve_status": resolved.status,
        "provider_symbol": candidate.provider_symbol if candidate else "",
        "asset_class": candidate.asset_class if candidate else "",
        "country": candidate.country if candidate else "",
        "exchange": candidate.exchange if candidate else "",
        "confidence": candidate.confidence if candidate else "",
        "candidates_count": len(resolved.candidates),
        "stooq_fetch_available": None,
        "daily_ohlcv_only": True if candidate else None,
        "notes": "; ".join(resolved.warnings),
    }

    if fetch_stooq and resolved.status == "match" and candidate:
        provider = StooqProvider()
        try:
            provider.fetch(candidate.provider_symbol, interval="1d")
            row["stooq_fetch_available"] = True
        except Exception as exc:  # pragma: no cover - live network path
            row["stooq_fetch_available"] = False
            row["notes"] = (str(row["notes"]) + "; " if row["notes"] else "") + str(exc)

    return row


def print_table(rows: list[dict[str, object]]) -> None:
    fields = [
        "input_symbol",
        "resolve_status",
        "provider_symbol",
        "asset_class",
        "country",
        "exchange",
        "confidence",
        "candidates_count",
        "stooq_fetch_available",
        "daily_ohlcv_only",
    ]
    print("\t".join(fields))
    for row in rows:
        print("\t".join("" if row[field] is None else str(row[field]) for field in fields))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate runtime Stooq resolver readiness for symbols."
    )
    parser.add_argument("symbols", nargs="*", default=DEFAULT_SYMBOLS)
    parser.add_argument(
        "--fetch-stooq",
        action="store_true",
        help="Optionally make live Stooq daily CSV requests.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args()

    rows = [report_symbol(symbol, fetch_stooq=args.fetch_stooq) for symbol in args.symbols]
    if args.json:
        print(json.dumps(rows, indent=2, sort_keys=True))
    else:
        print_table(rows)


if __name__ == "__main__":
    main()
