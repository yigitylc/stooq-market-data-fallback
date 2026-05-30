from __future__ import annotations

import re

from ..types import CatalogEntry, ResolveCandidate, ResolveResult
from .catalog import RuntimeCatalog, load_runtime_catalog

CONFIDENCE_RANK = {"high": 3, "medium": 2, "low": 1}


def normalize_query(raw: str) -> str:
    return re.sub(r"\s+", "", raw.strip().lower())


def _candidate(entry: CatalogEntry, matched_via: str) -> ResolveCandidate:
    return ResolveCandidate(
        provider_symbol=entry.provider_symbol,
        display_symbol=entry.display_symbol,
        name=entry.name,
        asset_class=entry.asset_class,
        subclass=entry.subclass,
        country=entry.country,
        exchange=entry.exchange,
        confidence=entry.confidence,
        notes=entry.notes,
        matched_via=matched_via,
    )


def _dedupe_matches(
    matches: list[tuple[CatalogEntry, str]],
) -> list[tuple[CatalogEntry, str]]:
    out: list[tuple[CatalogEntry, str]] = []
    seen: set[str] = set()
    for entry, matched_via in matches:
        if entry.provider_symbol in seen:
            continue
        seen.add(entry.provider_symbol)
        out.append((entry, matched_via))
    return out


def _rank_candidates(
    candidates: list[ResolveCandidate],
    expected_asset_class: str | None,
) -> tuple[ResolveCandidate, ...]:
    expected = (expected_asset_class or "").lower()
    return tuple(
        sorted(
            candidates,
            key=lambda c: (
                c.asset_class.lower() != expected if expected else False,
                -CONFIDENCE_RANK.get(c.confidence, 0),
                c.provider_symbol,
            ),
        )
    )


def _result_from_matches(
    matches: list[tuple[CatalogEntry, str]],
    *,
    match_kind: str,
    expected_asset_class: str | None,
    allow_low_confidence: bool,
    source_token: str,
) -> ResolveResult:
    unique = _dedupe_matches(matches)
    candidates = [
        _candidate(entry, matched_via)
        for entry, matched_via in unique
    ]
    ranked = _rank_candidates(candidates, expected_asset_class)

    if not ranked:
        return ResolveResult(status="no_match")

    if len(ranked) == 1:
        only = ranked[0]
        if only.confidence == "low" and not allow_low_confidence:
            return ResolveResult(
                status="blocked_low_confidence",
                candidates=ranked,
                match_kind=match_kind,  # type: ignore[arg-type]
                warnings=(
                    f"'{source_token}' resolved to low-confidence symbol "
                    f"{only.provider_symbol}; verify before using it.",
                ),
            )
        return ResolveResult(
            status="match",
            candidates=ranked,
            match_kind=match_kind,  # type: ignore[arg-type]
        )

    expected = (expected_asset_class or "").lower()
    if expected:
        expected_matches = [c for c in ranked if c.asset_class.lower() == expected]
        if len(expected_matches) == 1:
            chosen = expected_matches[0]
            warnings = (
                f"'{source_token}' also matched "
                + ", ".join(
                    f"{c.provider_symbol} ({c.asset_class})"
                    for c in ranked
                    if c.provider_symbol != chosen.provider_symbol
                )
                + ".",
            )
            return ResolveResult(
                status="match",
                candidates=(chosen,),
                match_kind=match_kind,  # type: ignore[arg-type]
                warnings=warnings,
            )

    return ResolveResult(
        status="ambiguous",
        candidates=ranked,
        match_kind=match_kind,  # type: ignore[arg-type]
        warnings=(
            f"'{source_token}' resolves to multiple Stooq symbols: "
            + ", ".join(f"{c.provider_symbol} ({c.asset_class})" for c in ranked)
            + ".",
        ),
    )


def _retry_tokens(query: str) -> tuple[str, ...]:
    tokens: list[str] = []
    if "." in query:
        tokens.append(query.replace(".", "-"))
    if "/" in query:
        tokens.append(query.replace("/", ""))
    if query.endswith("=x"):
        tokens.append(query[:-2])
    if query.endswith("-usd"):
        base = query[:-4]
        if base.isalpha() and 2 <= len(base) <= 5:
            tokens.append(base)
    if query.startswith("^"):
        tokens.append(query[1:])
    elif query.isalpha() and len(query) <= 5:
        tokens.append("^" + query)

    out: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        if token != query and token not in seen:
            out.append(token)
            seen.add(token)
    return tuple(out)


def resolve_symbol(
    raw: str,
    *,
    expected_asset_class: str | None = None,
    allow_low_confidence: bool = False,
    catalog: RuntimeCatalog | None = None,
) -> ResolveResult:
    runtime_catalog = catalog or load_runtime_catalog()
    query = normalize_query(raw)
    if not query:
        return ResolveResult(
            status="no_match",
            warnings=("Empty symbol query.",),
        )

    provider_match = runtime_catalog.exact_provider(query)
    if provider_match is not None:
        return _result_from_matches(
            [(provider_match, "provider_symbol")],
            match_kind="exact_provider",
            expected_asset_class=expected_asset_class,
            allow_low_confidence=allow_low_confidence,
            source_token=raw,
        )

    alias_matches = runtime_catalog.alias_matches(query)
    if alias_matches:
        return _result_from_matches(
            alias_matches,
            match_kind="exact_alias",
            expected_asset_class=expected_asset_class,
            allow_low_confidence=allow_low_confidence,
            source_token=raw,
        )

    for token in _retry_tokens(query):
        retry_matches = runtime_catalog.alias_matches(token)
        if retry_matches:
            return _result_from_matches(
                retry_matches,
                match_kind="normalized",
                expected_asset_class=expected_asset_class,
                allow_low_confidence=allow_low_confidence,
                source_token=raw,
            )

    suggestions = runtime_catalog.suggestions(query)
    if suggestions:
        candidates = tuple(_candidate(entry, "suggested") for entry in suggestions)
        return ResolveResult(
            status="no_match",
            candidates=candidates,
            match_kind="suggested",
            warnings=(
                f"No deterministic Stooq match for '{raw}'. "
                f"Candidate suggestions are not fetched automatically.",
            ),
        )

    return ResolveResult(
        status="no_match",
        warnings=(f"No Stooq symbol matched '{raw}'.",),
    )
