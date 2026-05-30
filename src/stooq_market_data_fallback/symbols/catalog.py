from __future__ import annotations

import csv
from functools import lru_cache
from importlib import resources
from importlib.resources.abc import Traversable
from pathlib import Path

from ..types import CatalogEntry

BANNED_RUNTIME_ASSET_CLASSES = {"cbbc", "derivative_warrant", "option", "future"}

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


class RuntimeCatalog:
    def __init__(self, entries: list[CatalogEntry]) -> None:
        self.entries = tuple(entries)
        self.by_provider_symbol = {
            entry.provider_symbol.lower(): entry for entry in self.entries
        }
        self.alias_index: dict[str, list[tuple[CatalogEntry, str]]] = {}
        for entry in self.entries:
            for field_name, alias in entry.aliases():
                key = alias.strip().lower()
                if not key:
                    continue
                self.alias_index.setdefault(key, []).append((entry, field_name))

    def exact_provider(self, query: str) -> CatalogEntry | None:
        return self.by_provider_symbol.get(query.lower())

    def alias_matches(self, query: str) -> list[tuple[CatalogEntry, str]]:
        return list(self.alias_index.get(query.lower(), ()))

    def suggestions(self, query: str, limit: int = 10) -> tuple[CatalogEntry, ...]:
        q = query.lower()
        if not q:
            return ()
        out: list[CatalogEntry] = []
        seen: set[str] = set()
        for entry in self.entries:
            aliases = [entry.display_symbol, entry.alias_1, entry.alias_2, entry.alias_3]
            if any(alias.lower().startswith(q) for alias in aliases if alias):
                if entry.provider_symbol not in seen:
                    out.append(entry)
                    seen.add(entry.provider_symbol)
            if len(out) >= limit:
                break
        if out:
            return tuple(out)
        for entry in self.entries:
            aliases = [entry.display_symbol, entry.alias_1, entry.alias_2, entry.alias_3]
            if any(q in alias.lower() for alias in aliases if alias):
                if entry.provider_symbol not in seen:
                    out.append(entry)
                    seen.add(entry.provider_symbol)
            if len(out) >= limit:
                break
        return tuple(out)


CatalogPath = str | Path | Traversable


def packaged_catalog_path() -> Traversable:
    return resources.files("stooq_market_data_fallback").joinpath(
        "data", "stooq_runtime_catalog.csv"
    )


def _row_to_entry(row: dict[str, str]) -> CatalogEntry:
    return CatalogEntry(**{field: row.get(field, "") for field in RUNTIME_FIELDS})


def read_runtime_catalog(path: CatalogPath) -> RuntimeCatalog:
    catalog_path = Path(path) if isinstance(path, str) else path
    with catalog_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != RUNTIME_FIELDS:
            raise ValueError(
                f"Runtime catalog must have {len(RUNTIME_FIELDS)} expected columns"
            )
        entries: list[CatalogEntry] = []
        for row in reader:
            if row["asset_class"] in BANNED_RUNTIME_ASSET_CLASSES:
                continue
            if not row["provider_symbol"].strip() or not row["display_symbol"].strip():
                continue
            entries.append(_row_to_entry(row))
    return RuntimeCatalog(entries)


@lru_cache(maxsize=1)
def _load_packaged_catalog() -> RuntimeCatalog:
    return read_runtime_catalog(packaged_catalog_path())


def load_runtime_catalog(path: CatalogPath | None = None) -> RuntimeCatalog:
    if path is None:
        return _load_packaged_catalog()
    return read_runtime_catalog(Path(path))
