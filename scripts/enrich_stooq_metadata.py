"""Stooq quote-page enrichment.

Fetches https://stooq.com/q/?s=<provider_symbol> for a stratified sample of
catalog rows, extracts a human-readable name from the page <title> (with
<h1>/<h2> fallback), and writes one CSV row per probed symbol with an
explicit verification status. Never invents a name: if the page does not
yield a parseable, non-trivial name, the row is recorded as
``not_found`` / ``parse_failed`` / ``http_error`` and ``verified_name``
stays empty.

CLI sub-modes:

* ``--probe <symbol>``: fetch a single symbol live (no cache), print the
  parsed result, save the raw HTML to ``data/interim/stooq_html/``.
* ``--dry-run --sample-out PATH``: build the stratified sample list and
  write it to disk, without any network call. Use this to review what is
  about to be scraped.
* ``--sample-list PATH --out PATH``: the main run. Reads the symbol list,
  fetches each with polite sleep+jitter, writes the enrichment CSV.

Network policy:

* sequential GETs only, sleep + jitter between requests
* hard request cap via ``--max-requests`` (default 200)
* identifies as ``stooq-symbol-lab/0.1`` with a contact email
* respects robots.txt (probes ``can_fetch`` against the configured UA)
* responses cached on disk under ``data/interim/stooq_html/`` (gitignored)
"""

from __future__ import annotations

import argparse
import csv
import datetime as _dt
import hashlib
import html as _html
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from urllib import robotparser

USER_AGENT = "stooq-symbol-lab/0.1 (research; contact: yigityalcn@hotmail.com)"
QUOTE_URL_TEMPLATE = "https://stooq.com/q/?s={symbol}"
ROBOTS_URL = "https://stooq.com/robots.txt"
DEFAULT_TIMEOUT = 15.0
CACHE_DIR = Path("data/interim/stooq_html")

STATUS_VERIFIED = "verified"
STATUS_NOT_FOUND = "not_found"
STATUS_PARSE_FAILED = "parse_failed"
STATUS_HTTP_ERROR = "http_error"

OUTPUT_FIELDS = [
    "provider_symbol",
    "original_asset_class",
    "original_confidence",
    "source_url",
    "fetched_at",
    "stooq_quote_title",
    "verified_name",
    "market_category",
    "verification_status",
    "confidence_after_enrichment",
    "notes",
]

PRIORITY_CLASSES = ("macro", "bond", "money_market", "stooq_stock_index", "index", "future")

# Markers that indicate Stooq served a "no data" / "not found" page rather
# than a real quote page. Polish + English variants observed on stooq.com.
NOT_FOUND_MARKERS = (
    "no data",
    "brak danych",
    "nie znaleziono",
    "page not found",
)


def build_url(provider_symbol: str) -> str:
    return QUOTE_URL_TEMPLATE.format(symbol=urllib.parse.quote(provider_symbol, safe=""))


def cache_path(provider_symbol: str) -> Path:
    digest = hashlib.sha1(provider_symbol.encode("utf-8")).hexdigest()[:16]
    safe_tail = re.sub(r"[^A-Za-z0-9._-]", "_", provider_symbol)
    return CACHE_DIR / f"{digest}_{safe_tail}.html"


def utc_now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def check_robots(target_url: str = None) -> tuple[bool, str]:
    """Returns (allowed, message). Conservative: any robots.txt parse error
    is treated as 'not allowed' until investigated."""
    target_url = target_url or build_url("vi.f")
    rp = robotparser.RobotFileParser()
    rp.set_url(ROBOTS_URL)
    try:
        rp.read()
    except Exception as exc:  # noqa: BLE001
        return False, f"robots.txt fetch failed: {type(exc).__name__}: {exc}"
    try:
        # robotparser matches the agent string against User-agent lines in
        # the file; pass the short product name only.
        allowed = rp.can_fetch("stooq-symbol-lab", target_url)
    except Exception as exc:  # noqa: BLE001
        return False, f"robots.txt parse failed: {type(exc).__name__}: {exc}"
    return allowed, ("robots.txt allows the path" if allowed else "robots.txt disallows the path")


def fetch_html(url: str, timeout: float = DEFAULT_TIMEOUT) -> tuple[str | None, int, str]:
    """Returns (html_text_or_None, http_status_or_0, error_message)."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.5"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            charset = resp.headers.get_content_charset() or "iso-8859-2"
            try:
                return raw.decode(charset, errors="replace"), resp.status, ""
            except LookupError:
                return raw.decode("utf-8", errors="replace"), resp.status, f"unknown charset {charset!r}"
    except urllib.error.HTTPError as e:
        return None, e.code, f"HTTPError {e.code}: {e.reason}"
    except urllib.error.URLError as e:
        return None, 0, f"URLError: {e.reason!r}"
    except Exception as e:  # noqa: BLE001
        return None, 0, f"{type(e).__name__}: {e}"


_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_H1_RE = re.compile(r"<h1[^>]*>(.*?)</h1>", re.IGNORECASE | re.DOTALL)
_H2_RE = re.compile(r"<h2[^>]*>(.*?)</h2>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _clean(s: str) -> str:
    return _WS_RE.sub(" ", _html.unescape(_TAG_RE.sub(" ", s))).strip()


# Title formats observed on live Stooq quote pages:
#   Primary  : "<TICKER> (<change>) - <NAME [- MARKET ...]> - Stooq"
#              e.g. "VI.F (-3.75%) - S&P 500 VIX - CBOE - Stooq"
#   Fallback : "Stooq - <NAME> (<TICKER>)"  (older / alternate layouts)
# Both split on " - " into segments; trailing "Stooq" and a leading
# segment that is just the ticker (with optional parenthetical) are
# treated as scaffold and dropped. Whatever remains, joined by " - ",
# is the verified name — preserving internal hyphens like
# "S&P 500 VIX - CBOE".

_TICKER_HEAD_RE = re.compile(r"^([^\s(]+)\s*(\([^)]*\))?\s*$")


def _name_from_title(title: str, ps_low: str) -> str:
    if not title:
        return ""
    segs = [s.strip() for s in title.split(" - ")]
    # Drop "Stooq" scaffolding from either end.
    while segs and segs[-1].lower() == "stooq":
        segs.pop()
    while segs and segs[0].lower() == "stooq":
        segs.pop(0)
    # Drop a leading segment that's just the ticker (optionally with a
    # parenthetical like a price change, e.g. "VI.F (-3.75%)").
    if segs:
        m_head = _TICKER_HEAD_RE.match(segs[0])
        if m_head and m_head.group(1).lower() == ps_low:
            segs.pop(0)
    candidate = " - ".join(s for s in segs if s).strip()
    # Strip a trailing "(<TICKER>)" suffix used by the older title layout.
    suffix_pattern = re.compile(
        r"\s*\(\s*" + re.escape(ps_low) + r"\s*\)\s*$",
        re.IGNORECASE,
    )
    candidate = suffix_pattern.sub("", candidate).strip()
    if candidate and candidate.lower() not in ("stooq", ps_low):
        return candidate
    return ""


def parse_quote_page(html_text: str, provider_symbol: str) -> dict:
    """Pure parser. No network. Returns a dict with keys
    stooq_quote_title, verified_name, market_category,
    verification_status, notes."""
    out: dict[str, str] = {
        "stooq_quote_title": "",
        "verified_name": "",
        "market_category": "",
        "verification_status": STATUS_PARSE_FAILED,
        "notes": "",
    }
    if not html_text:
        out["notes"] = "empty html"
        return out

    text_low = html_text.lower()

    m = _TITLE_RE.search(html_text)
    if m:
        out["stooq_quote_title"] = _clean(m.group(1))

    if any(marker in text_low for marker in NOT_FOUND_MARKERS):
        # Page indicates no data; do not attempt to invent a name.
        out["verification_status"] = STATUS_NOT_FOUND
        out["notes"] = "page indicates no data"
        return out

    name = ""
    title = out["stooq_quote_title"]
    ps_low = provider_symbol.lower()
    if title:
        name = _name_from_title(title, ps_low)

    if not name:
        for regex in (_H1_RE, _H2_RE):
            m2 = regex.search(html_text)
            if m2:
                txt = _clean(m2.group(1))
                if txt and txt.lower() not in ("stooq", provider_symbol.lower()):
                    name = txt
                    break

    if name:
        out["verified_name"] = name
        out["verification_status"] = STATUS_VERIFIED
    else:
        out["notes"] = "no parseable name in title/h1/h2"

    return out


def load_html_cached(provider_symbol: str, *, refresh: bool, timeout: float) -> tuple[str | None, dict]:
    """Returns (html, meta) where meta has status_code, fetched_at, error, from_cache."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cp = cache_path(provider_symbol)
    if cp.exists() and not refresh:
        return cp.read_text(encoding="utf-8", errors="replace"), {
            "status_code": 200,
            "fetched_at": _dt.datetime.fromtimestamp(cp.stat().st_mtime, _dt.timezone.utc)
                .strftime("%Y-%m-%dT%H:%M:%SZ"),
            "error": "",
            "from_cache": True,
        }
    url = build_url(provider_symbol)
    html_text, status, err = fetch_html(url, timeout=timeout)
    meta = {
        "status_code": status,
        "fetched_at": utc_now_iso(),
        "error": err,
        "from_cache": False,
    }
    if html_text is not None:
        cp.write_text(html_text, encoding="utf-8")
    return html_text, meta


def enrich_one(row: dict, *, refresh: bool, timeout: float) -> dict:
    ps = row["provider_symbol"]
    html_text, meta = load_html_cached(ps, refresh=refresh, timeout=timeout)
    base = {
        "provider_symbol": ps,
        "original_asset_class": row.get("asset_class", ""),
        "original_confidence": row.get("confidence", ""),
        "source_url": build_url(ps),
        "fetched_at": meta["fetched_at"],
        "stooq_quote_title": "",
        "verified_name": "",
        "market_category": "",
        "verification_status": "",
        "confidence_after_enrichment": row.get("confidence", ""),
        "notes": "",
    }
    # Private bookkeeping fields (NOT in OUTPUT_FIELDS, so not written to CSV).
    base["_from_cache"] = meta["from_cache"]
    base["_status_code"] = meta["status_code"]
    if html_text is None:
        base["verification_status"] = STATUS_HTTP_ERROR
        base["notes"] = meta["error"] or f"HTTP {meta['status_code']}"
        return base
    parsed = parse_quote_page(html_text, ps)
    base.update({
        "stooq_quote_title": parsed["stooq_quote_title"],
        "verified_name": parsed["verified_name"],
        "market_category": parsed["market_category"],
        "verification_status": parsed["verification_status"],
        "notes": parsed["notes"],
    })
    if parsed["verification_status"] == STATUS_VERIFIED:
        base["confidence_after_enrichment"] = "high"
    return base


def stratified_sample(rows: list[dict], classes: list[str], per_class: int, include: list[str]) -> list[dict]:
    by_class: dict[str, list[dict]] = {c: [] for c in classes}
    for r in rows:
        cls = r.get("asset_class", "")
        if cls in by_class:
            by_class[cls].append(r)
    catalog_index = {r["provider_symbol"]: r for r in rows}
    selected: list[dict] = []
    seen: set[str] = set()
    # 1. Forced includes first. A symbol that is not in the catalog enters
    # the sample as a synthetic row — Stooq may still host it (e.g. vi.f).
    for sym in include:
        if sym in seen:
            continue
        if sym in catalog_index:
            selected.append(catalog_index[sym])
        else:
            selected.append({"provider_symbol": sym, "asset_class": "", "confidence": ""})
        seen.add(sym)
    # 2. Per-class stratification, deterministic (alphabetical).
    for cls in classes:
        bucket = sorted(by_class[cls], key=lambda r: r["provider_symbol"])
        added = 0
        for r in bucket:
            if added >= per_class:
                break
            if r["provider_symbol"] in seen:
                continue
            selected.append(r)
            seen.add(r["provider_symbol"])
            added += 1
    return selected


def write_sample_list(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        f.write("# Stooq enrichment sample — provider_symbol per line\n")
        f.write(f"# generated_at: {utc_now_iso()}\n")
        f.write(f"# row_count: {len(rows)}\n")
        for r in rows:
            f.write(f"{r['provider_symbol']}\t{r.get('asset_class', '')}\n")


def read_sample_list(path: Path, catalog_by_ps: dict[str, dict]) -> list[dict]:
    out: list[dict] = []
    synthetic: list[str] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            ps = s.split("\t", 1)[0].strip()
            if not ps:
                continue
            row = catalog_by_ps.get(ps)
            if row is None:
                row = {"provider_symbol": ps, "asset_class": "", "confidence": ""}
                synthetic.append(ps)
            out.append(row)
    if synthetic:
        print(
            f"note: {len(synthetic)} symbols in sample list are not in the catalog "
            f"and will be probed as synthetic rows (e.g. {synthetic[:3]})",
            file=sys.stderr,
        )
    return out


def load_catalog(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_enrichment_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in OUTPUT_FIELDS})


def cmd_probe(args: argparse.Namespace) -> int:
    allowed, msg = check_robots(target_url=build_url(args.probe))
    print(f"[robots.txt] {msg}")
    if not allowed:
        print("[robots.txt] aborting probe — robots.txt does not allow this path.", file=sys.stderr)
        return 2
    catalog = load_catalog(Path(args.catalog))
    catalog_by_ps = {r["provider_symbol"]: r for r in catalog}
    row = catalog_by_ps.get(args.probe)
    if row is None:
        row = {"provider_symbol": args.probe, "asset_class": "", "confidence": ""}
        print(f"[probe] {args.probe!r} is NOT in the catalog; probing anyway.")
    print(f"[probe] fetching {build_url(args.probe)} (refresh=True)")
    result = enrich_one(row, refresh=True, timeout=args.timeout)
    cp = cache_path(args.probe)
    print(f"[probe] cached HTML: {cp}")
    print("[probe] parsed result:")
    for k in OUTPUT_FIELDS:
        print(f"  {k}: {result.get(k, '')!r}")
    return 0 if result.get("verification_status") == STATUS_VERIFIED else 1


def cmd_dry_run(args: argparse.Namespace) -> int:
    classes = [c.strip() for c in args.classes.split(",") if c.strip()]
    include = [s.strip() for s in (args.include or "").split(",") if s.strip()]
    catalog = load_catalog(Path(args.catalog))
    selected = stratified_sample(catalog, classes, args.per_class, include)
    out_path = Path(args.sample_out)
    write_sample_list(selected, out_path)
    by_class: dict[str, int] = {}
    for r in selected:
        by_class[r.get("asset_class", "")] = by_class.get(r.get("asset_class", ""), 0) + 1
    print(f"[dry-run] wrote {len(selected)} symbols to {out_path}")
    print(f"[dry-run] per-class breakdown: {sorted(by_class.items())}")
    if include:
        in_sample = [s for s in include if any(r["provider_symbol"] == s for r in selected)]
        print(f"[dry-run] forced includes confirmed in sample: {in_sample}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    allowed, msg = check_robots()
    print(f"[robots.txt] {msg}")
    if not allowed:
        print("[robots.txt] aborting run.", file=sys.stderr)
        return 2
    catalog = load_catalog(Path(args.catalog))
    catalog_by_ps = {r["provider_symbol"]: r for r in catalog}
    sample_rows = read_sample_list(Path(args.sample_list), catalog_by_ps)
    if not sample_rows:
        print("[run] sample list is empty; nothing to do.", file=sys.stderr)
        return 2
    if len(sample_rows) > args.max_requests:
        print(f"[run] sample size {len(sample_rows)} exceeds --max-requests {args.max_requests}; aborting.", file=sys.stderr)
        return 2
    results: list[dict] = []
    t_start = time.monotonic()
    consecutive_http_errors = 0
    error_cap = args.error_cap
    aborted_early = False
    result_was_cache_hit = False
    for i, r in enumerate(sample_rows, start=1):
        # Only sleep before a request that will actually hit the host.
        if i > 1 and not result_was_cache_hit:
            delay = max(0.0, args.sleep + random.uniform(-args.jitter, args.jitter))
            time.sleep(delay)
        print(f"[run] {i:>3}/{len(sample_rows)} {r['provider_symbol']}", flush=True)
        result = enrich_one(r, refresh=args.refresh, timeout=args.timeout)
        result_was_cache_hit = bool(result.get("_from_cache"))
        results.append(result)
        if result["verification_status"] == STATUS_HTTP_ERROR:
            consecutive_http_errors += 1
            if consecutive_http_errors >= error_cap:
                print(
                    f"[run] {consecutive_http_errors} consecutive HTTP errors — aborting early at row {i}/{len(sample_rows)}.",
                    file=sys.stderr,
                )
                aborted_early = True
                break
        else:
            consecutive_http_errors = 0
    write_enrichment_csv(results, Path(args.out))
    dt = time.monotonic() - t_start
    by_status: dict[str, int] = {}
    for r in results:
        by_status[r["verification_status"]] = by_status.get(r["verification_status"], 0) + 1
    cache_hits = sum(1 for r in results if r.get("_from_cache"))
    network_fetches = len(results) - cache_hits
    print(f"[run] wrote {len(results)} rows to {args.out} in {dt:.1f} s")
    print(f"[run] network: {network_fetches} fetches, cache: {cache_hits} hits")
    print(f"[run] status breakdown: {sorted(by_status.items())}")
    if aborted_early:
        print(f"[run] WARN: aborted early after {error_cap} consecutive HTTP errors.", file=sys.stderr)
        return 3
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Enrich Stooq catalog rows with quote-page names.")
    parser.add_argument("--catalog", default="data/catalog/stooq_symbol_master.csv")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    sub_mode = parser.add_mutually_exclusive_group(required=True)
    sub_mode.add_argument("--probe", metavar="SYMBOL", help="Smoke-test: fetch one symbol live, print parsed result, exit.")
    sub_mode.add_argument("--dry-run", action="store_true", help="Build the sample list without fetching anything.")
    sub_mode.add_argument("--sample-list", metavar="PATH", help="Path to a sample list file (one symbol per line). Triggers the real run.")
    parser.add_argument("--classes", default=",".join(PRIORITY_CLASSES), help="Comma-separated asset classes for --dry-run.")
    parser.add_argument("--per-class", type=int, default=30, help="Sample cap per class for --dry-run.")
    parser.add_argument("--include", default="", help="Comma-separated provider_symbols to force-include (e.g. vi.f).")
    parser.add_argument("--sample-out", default="data/interim/enrichment_sample_symbols.txt", help="Where --dry-run writes the sample list.")
    parser.add_argument("--out", default="data/catalog/stooq_metadata_enriched_sample.csv", help="Where the real run writes results.")
    parser.add_argument("--sleep", type=float, default=1.5, help="Base sleep seconds between requests.")
    parser.add_argument("--jitter", type=float, default=0.3, help="Uniform ± jitter on the sleep.")
    parser.add_argument("--max-requests", type=int, default=200, help="Hard cap on requests for the real run.")
    parser.add_argument("--refresh", action="store_true", help="Ignore cache; re-fetch all URLs.")
    parser.add_argument("--error-cap", type=int, default=5, help="Abort after this many consecutive HTTP errors.")
    args = parser.parse_args(argv)

    if args.probe is not None:
        return cmd_probe(args)
    if args.dry_run:
        return cmd_dry_run(args)
    if args.sample_list:
        return cmd_run(args)
    parser.error("no mode selected")
    return 2


if __name__ == "__main__":
    sys.exit(main())
