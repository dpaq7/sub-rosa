"""Merge per-section extractions into a single document-level field map."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable

from scrawlv2.pipeline.extract import ExtractionResult


def _emit(on_event: Callable | None, event_type: str, **payload: Any) -> None:
    if on_event is None:
        return
    try:
        on_event(event_type, **payload)
    except Exception:
        # Telemetry must never break merge.
        pass


@dataclass
class MergedDocument:
    fields: dict[str, Any]
    conflicts: list[dict]
    populated_count: int
    empty_count: int


def _is_empty(v: Any) -> bool:
    """Empty-string / None treated as 'no value on this page'."""
    if v is None:
        return True
    if isinstance(v, str) and v.strip() == "":
        return True
    return False


def merge_extraction_results(
    results: list[ExtractionResult],
    schema_fields: list[dict],
    on_event: Callable | None = None,
) -> MergedDocument:
    """Merge per-section extractions into a single {key: value} dict covering all 256 schema fields.

    First non-empty, non-null value wins (spike Day 3 rule). Multiple
    non-empty candidates for the same key are logged as a conflict.
    """
    t0 = time.time()
    merged: dict[str, Any] = {}
    # Track all non-empty candidates per key for conflict detection.
    candidates: dict[str, list[dict]] = {}

    for r in results:
        if r.parsed is None:
            continue
        for k, v in r.parsed.items():
            if _is_empty(v):
                continue
            candidates.setdefault(k, []).append({
                "value": v,
                "from_section_page": (r.section, r.page),
                "subcall": r.subcall_idx,
            })

    conflicts: list[dict] = []
    for schema_field in schema_fields:
        key = schema_field["key"]
        cands = candidates.get(key, [])
        if not cands:
            merged[key] = ""
        else:
            merged[key] = cands[0]["value"]
            distinct = {repr(c["value"]) for c in cands}
            if len(distinct) > 1:
                conflicts.append({"key": key, "candidates": cands})

    populated_count = sum(1 for k in (sf["key"] for sf in schema_fields) if not _is_empty(merged.get(k)))
    empty_count = len(schema_fields) - populated_count

    _emit(
        on_event,
        "merge_completed",
        fields_populated=populated_count,
        fields_empty=empty_count,
        conflicts_count=len(conflicts),
        duration_ms=int((time.time() - t0) * 1000),
    )

    return MergedDocument(
        fields=merged,
        conflicts=conflicts,
        populated_count=populated_count,
        empty_count=empty_count,
    )
