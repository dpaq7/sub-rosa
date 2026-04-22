"""Per-section olmOCR-2 orchestration over a rendered PDF.

Responsibilities:
  - Build a (section, page) -> [field keys] routing table from the schema.
  - Apply PAGE_SPLITS overrides for physically heterogeneous single-page layouts.
  - For each call: narrow-schema construction, prompt assembly, inference,
    JSON parse + light validation, and optional telemetry event emission.
"""
from __future__ import annotations

import json
import tempfile
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from scrawlv2.vlm import olmocr2

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schema" / "ssa_3368_bk.json"
PROMPTS_DIR = SCHEMA_PATH.parent / "section_prompts"
PROMPT_VERSION = "v1"


# -- Intra-section page splits -------------------------------------------------
#
# Default routing: one call per (section, page) covering all that section's
# fields on that page. Override only when a single page has physically
# heterogeneous layout zones within one section (Day 4 / Demo 2 addendum).
PAGE_SPLITS: dict[tuple[str, int], list[list[str]]] = {
    ("6", 8): [
        # Sub-call 1 -- time-breakdown grid (6 fields)
        [
            "work_standing_walking_time",
            "work_sitting_time",
            "work_stooping_time",
            "work_kneeling_time",
            "work_crouching_time",
            "work_crawling_time",
        ],
        # Sub-call 2 -- physical-capacity narratives (2 fields)
        [
            "work_lifting_description",
            "work_exposure_description",
        ],
    ],
}


@dataclass
class ExtractionResult:
    section: str
    page: int
    subcall_idx: int
    requested_keys: list[str]
    raw_output: str
    parsed: dict[str, Any] | None
    validation_errors: list[str] = field(default_factory=list)
    duration_ms: int = 0


# -- Schema loading ------------------------------------------------------------
def _load_schema() -> list[dict]:
    return json.loads(SCHEMA_PATH.read_text())["fields"]


def _build_routing(fields: list[dict]) -> dict[tuple[str, int], list[str]]:
    routing: dict[tuple[str, int], list[str]] = defaultdict(list)
    for f in fields:
        routing[(f["section"], f["page"])].append(f["key"])
    return dict(routing)


def _field_type_map(fields: list[dict]) -> dict[str, str]:
    return {f["key"]: f["type"] for f in fields}


SCHEMA_FIELDS = _load_schema()
ROUTING = _build_routing(SCHEMA_FIELDS)
FIELD_TYPES = _field_type_map(SCHEMA_FIELDS)


# -- Prompt assembly -----------------------------------------------------------
def _narrow_schema(keys: list[str]) -> dict[str, str]:
    """Target-object shape the prompt embeds (Day 4 Track B lesson)."""
    return {k: "" for k in keys}


def _load_prompt_template(section: str) -> str:
    path = PROMPTS_DIR / f"section_{section}.prompt.v1.txt"
    return path.read_text()


def _build_prompt(section: str, keys: list[str]) -> str:
    template = _load_prompt_template(section)
    target_obj = _narrow_schema(keys)
    return template.replace("__SCHEMA__", json.dumps(target_obj, indent=2))


# -- Validation ----------------------------------------------------------------
def _strip_fences(raw: str) -> str:
    s = raw.strip()
    if s.startswith("```json"):
        s = s[len("```json"):]
    elif s.startswith("```"):
        s = s[len("```"):]
    if s.endswith("```"):
        s = s[: -len("```")]
    return s.strip()


def _unwrap_envelope(parsed: Any) -> Any:
    """Day 2 lesson: unwrap a schema-envelope response to its inner fields dict."""
    if not isinstance(parsed, dict):
        return parsed
    # Case 1: {"fields": {...}} sole key
    if set(parsed.keys()) == {"fields"} and isinstance(parsed["fields"], dict):
        return parsed["fields"]
    # Case 2: {form_id, schema_version, form_version_observed, fields: {...}}
    envelope_keys = {"form_id", "schema_version", "form_version_observed", "fields"}
    if parsed.keys() <= envelope_keys and isinstance(parsed.get("fields"), dict):
        return parsed["fields"]
    return parsed


# -- bool coercion (Phase 2) ---------------------------------------------------
# Exact mapping per Phase 2 spec. None preserves "no judgment provided".
_BOOL_TRUE = {"true", "yes", "y", "x", "checked", "\u2713"}
_BOOL_FALSE = {"false", "no", "n", "", "unchecked"}


def _coerce_bool(raw: Any) -> bool | None:
    """Return True/False, or None when the variant is unknown."""
    if isinstance(raw, bool):
        return raw
    if raw is None:
        return None
    s = str(raw).strip().lower()
    if s in _BOOL_TRUE:
        return True
    if s in _BOOL_FALSE:
        return False
    return None


def _validate(parsed: Any, requested_keys: list[str]) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    if not isinstance(parsed, dict):
        errors.append("invalid_json")
        return None, errors

    parsed = _unwrap_envelope(parsed)
    if not isinstance(parsed, dict):
        errors.append("invalid_json")
        return None, errors

    requested = set(requested_keys)
    cleaned: dict[str, Any] = {}
    for k, v in parsed.items():
        if k not in requested:
            errors.append(f"unknown_key:{k}")
            cleaned[k] = v  # retain; merge stage can decide
            continue
        # bool type check -- coerce strings (Phase 2 replaces previous "drop" behavior).
        if FIELD_TYPES.get(k) == "bool" and v is not None and not isinstance(v, bool):
            coerced = _coerce_bool(v)
            if coerced is None:
                errors.append(f"coerced_bool_to_none:{k}")
            cleaned[k] = coerced
            continue
        cleaned[k] = v
    return cleaned, errors


def _parse_and_validate(raw: str, requested_keys: list[str]) -> tuple[dict[str, Any] | None, list[str]]:
    try:
        parsed = json.loads(_strip_fences(raw))
    except Exception:
        return None, ["invalid_json"]
    return _validate(parsed, requested_keys)


# -- One inference call --------------------------------------------------------
def _emit(on_event: Callable | None, event_type: str, **payload: Any) -> None:
    if on_event is not None:
        try:
            on_event(event_type, **payload)
        except Exception:
            # telemetry must never break extraction
            pass


def _run_one_call(
    section: str,
    page: int,
    subcall_idx: int,
    keys: list[str],
    image: Image.Image,
    tmp_dir: Path,
    on_event: Callable | None,
    debug_raw_dir: Path | None = None,
) -> ExtractionResult:
    _emit(
        on_event,
        "section_extract_started",
        section=section,
        page=page,
        subcall=subcall_idx,
        prompt_version=PROMPT_VERSION,
    )

    prompt = _build_prompt(section, keys)

    # mlx-vlm requires a file path on disk.
    img_path = tmp_dir / f"page-{page:02d}-s{section}-sc{subcall_idx}.png"
    image.save(img_path)

    t0 = time.time()
    try:
        raw = olmocr2.generate(img_path, prompt)
    except Exception as e:
        duration_ms = int((time.time() - t0) * 1000)
        _emit(
            on_event,
            "section_extract_failed",
            section=section,
            page=page,
            subcall=subcall_idx,
            error=type(e).__name__,
        )
        return ExtractionResult(
            section=section,
            page=page,
            subcall_idx=subcall_idx,
            requested_keys=keys,
            raw_output="",
            parsed=None,
            validation_errors=[f"inference_error:{type(e).__name__}"],
            duration_ms=duration_ms,
        )

    duration_ms = int((time.time() - t0) * 1000)

    # Debug instrumentation: dump raw model output BEFORE any unwrap/validation.
    if debug_raw_dir is not None:
        try:
            debug_raw_dir.mkdir(parents=True, exist_ok=True)
            dump_path = debug_raw_dir / f"section_{section}_page_{page}_subcall_{subcall_idx}.txt"
            dump_path.write_text(raw)
        except Exception:
            # Never let debug I/O break extraction.
            pass

    parsed, errors = _parse_and_validate(raw, keys)

    _emit(
        on_event,
        "section_extract_completed",
        section=section,
        page=page,
        subcall=subcall_idx,
        duration_ms=duration_ms,
        validation_error_count=len(errors),
    )

    return ExtractionResult(
        section=section,
        page=page,
        subcall_idx=subcall_idx,
        requested_keys=keys,
        raw_output=raw,
        parsed=parsed,
        validation_errors=errors,
        duration_ms=duration_ms,
    )


# -- Main entry point ----------------------------------------------------------
def extract_document(
    pdf_path: Path,
    pages: list[Image.Image],
    on_event: Callable | None = None,
    debug_raw_dir: Path | None = None,
) -> list[ExtractionResult]:
    """Run per-section extraction across all pages of a PDF.

    For each (section, page) in the schema's routing table:
      - If PAGE_SPLITS has an entry: one call per field-subset.
      - Otherwise: one call covering all fields for that (section, page).

    `pages` must be 0-indexed in document order; schema's `page` is 1-indexed.
    """
    results: list[ExtractionResult] = []

    t_stage = time.time()
    _emit(
        on_event,
        "extract_stage_started",
        section_count=len({s for s, _ in ROUTING.keys()}),
        routing_entries=len(ROUTING),
    )

    with tempfile.TemporaryDirectory(prefix="scrawlv2-extract-") as td:
        tmp_dir = Path(td)
        # Deterministic order: by section (numeric), then page.
        ordered = sorted(ROUTING.keys(), key=lambda x: (int(x[0]), x[1]))
        for section, page in ordered:
            # 1-indexed schema page -> 0-indexed images list
            if page - 1 >= len(pages):
                # Page missing from PDF; emit a synthetic failure per subcall.
                subsets = PAGE_SPLITS.get((section, page)) or [ROUTING[(section, page)]]
                for i, keys in enumerate(subsets):
                    results.append(ExtractionResult(
                        section=section,
                        page=page,
                        subcall_idx=i,
                        requested_keys=keys,
                        raw_output="",
                        parsed=None,
                        validation_errors=["page_missing"],
                        duration_ms=0,
                    ))
                continue

            image = pages[page - 1]
            subsets = PAGE_SPLITS.get((section, page)) or [ROUTING[(section, page)]]
            for i, keys in enumerate(subsets):
                results.append(_run_one_call(
                    section=section,
                    page=page,
                    subcall_idx=i,
                    keys=keys,
                    image=image,
                    tmp_dir=tmp_dir,
                    on_event=on_event,
                    debug_raw_dir=debug_raw_dir,
                ))

    _emit(
        on_event,
        "extract_stage_completed",
        duration_ms=int((time.time() - t_stage) * 1000),
        result_count=len(results),
    )
    return results
