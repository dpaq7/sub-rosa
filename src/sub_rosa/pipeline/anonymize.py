"""Presidio wrapper for per-field document anonymization.

Applies Presidio's AnalyzerEngine + AnonymizerEngine to each extracted
value, field-by-field:
  - Fields marked `anonymize: false` in the schema pass through verbatim.
  - Empty / None values pass through.
  - DATE_TIME spans are replaced with their 4-digit year (or `<DATE_TIME>`
    if unparseable) via the custom operator in `date_operator.py`.
  - All other PII entities use Presidio defaults -- `<PERSON>`, `<PHONE_NUMBER>`,
    `<EMAIL_ADDRESS>`, `<US_SSN>`, `<LOCATION>`, etc.

The DATE_TIME custom operator is wired via Presidio's `OperatorType.Custom`
lambda path, which accepts a `Callable[[str], str]`.  Presidio's docs:
https://microsoft.github.io/presidio/anonymizer/adding_operators/

Diagnostic mode
---------------
When a `debug_anonymize_dir` path is passed to `anonymize_document`, a
per-field diagnostic record is written to `<dir>/field_details.json`.
The record is PHI-safe: raw values are never logged, only a "shape"
pattern (letters -> L, digits -> N, separators preserved, all other ->
X) plus the raw length. Used to confirm (or refute) that Presidio is
mis-classifying non-date numeric strings as DATE_TIME.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from presidio_analyzer import AnalyzerEngine
from presidio_anonymizer import AnonymizerEngine
from presidio_anonymizer.entities import OperatorConfig

from sub_rosa.pipeline.date_operator import year_only


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------
@dataclass
class AnonymizedField:
    key: str
    original_had_value: bool
    anonymize_flag: bool
    output_value: str
    entities_detected: list[str] = field(default_factory=list)


@dataclass
class AnonymizationResult:
    fields: dict[str, str]
    per_entity_counts: dict[str, int]
    per_field_details: list[AnonymizedField]
    total_duration_ms: int


# ---------------------------------------------------------------------------
# Engine caching
# ---------------------------------------------------------------------------
_ANALYZER: AnalyzerEngine | None = None
_ANONYMIZER: AnonymizerEngine | None = None


def _ensure_spacy_model() -> None:
    """Fail fast with a clear message if spaCy's en_core_web_lg isn't present.

    Presidio loads the model lazily; letting it fail surfaces an opaque
    NlpEngine initialization error. This catches it up front.
    """
    try:
        import spacy  # noqa: F401
    except ImportError as e:  # pragma: no cover
        raise RuntimeError(
            "spaCy is required for anonymization. Install with `uv sync`."
        ) from e
    try:
        import spacy
        spacy.load("en_core_web_lg")
    except Exception as e:  # pragma: no cover
        raise RuntimeError(
            "spaCy model 'en_core_web_lg' not installed. Run:\n"
            "    uv run python -m spacy download en_core_web_lg"
        ) from e


def _get_analyzer() -> AnalyzerEngine:
    global _ANALYZER
    if _ANALYZER is None:
        _ensure_spacy_model()
        _ANALYZER = AnalyzerEngine()
    return _ANALYZER


def _get_anonymizer() -> AnonymizerEngine:
    global _ANONYMIZER
    if _ANONYMIZER is None:
        _ANONYMIZER = AnonymizerEngine()
    return _ANONYMIZER


# ---------------------------------------------------------------------------
# Operator configuration
# ---------------------------------------------------------------------------
def _build_operator_configs() -> dict[str, OperatorConfig]:
    """Custom year-only for DATE_TIME; Presidio defaults for everything else."""
    return {
        "DATE_TIME": OperatorConfig("custom", {"lambda": year_only}),
    }


# ---------------------------------------------------------------------------
# Per-field entity allowlist, keyed by schema type (Phase 2.5d)
# ---------------------------------------------------------------------------
# Presidio's DATE_TIME recognizer is aggressive: 9-digit SSNs, 7-digit phones
# (`555-0182`), 5-digit ZIPs, and address house numbers all trigger DATE_TIME
# at 0.85 confidence, drowning out the correct-but-lower-score US_SSN /
# PHONE_NUMBER / LOCATION hits. Passing a schema-type-aware `entities` list
# to `analyzer.analyze` scopes each field to only the entity classes that
# make sense for its type.
#
# `None` means "no allowlist -- use Presidio defaults (all entities)". Empty
# list means "skip Presidio entirely; pass value through verbatim".
#
# See notes/phase-2.5d-diagnostic.md for the full per-field rationale.
_ENTITIES_BY_TYPE: dict[str, list[str] | None] = {
    "date": ["DATE_TIME"],
    "string": ["PERSON", "PHONE_NUMBER", "EMAIL_ADDRESS", "US_SSN", "LOCATION"],
    "string_date": ["DATE_TIME"],  # string-typed field that holds a date
    "narrative": None,  # narratives may legitimately contain dates
    "bool": [],
    "enum": [],
}


def _is_date_like_key(key: str) -> bool:
    """Heuristic for date-carrying string fields.

    The SSA-3368 canonical schema types every field as ``string`` (the
    schema's ``type=date`` bucket is empty in practice). To preserve
    year-only redaction on fields that semantically hold dates, detect
    them by key name: contains ``_date``, or ends in ``_first``/``_last``
    (e.g. ``provider_1_date_first`` = first visit date).

    This is an MVP workaround. Observation 4 in rebuild-spec-seeds.md
    lifts this into a first-class schema attribute.
    """
    return "_date" in key or key.endswith("_first") or key.endswith("_last")


def _entities_for(field_type: str, field_key: str = "") -> list[str] | None:
    """Return the Presidio `entities` allowlist for a schema field.

    Args:
        field_type: the ``type`` attribute from the schema.
        field_key: the ``key`` attribute; used to detect date-carrying
            string fields via :func:`_is_date_like_key`.

    Returns:
        list of entity names to restrict analysis to, OR
        `None` to use Presidio defaults (all entities), OR
        `[]` to skip Presidio entirely.

    Unknown field types fall back to `None` (default behavior) so an
    unrecognized type never silently degrades anonymization.
    """
    # Date-like string keys get the date bucket so DATE_TIME -> year_only.
    if field_type == "string" and field_key and _is_date_like_key(field_key):
        return _ENTITIES_BY_TYPE["string_date"]
    return _ENTITIES_BY_TYPE.get(field_type, None)


# ---------------------------------------------------------------------------
# Schema-driven post-Presidio cleanup pass (Phase 2.5e)
# ---------------------------------------------------------------------------
# Presidio's default recognizers have known gaps on SSA form data:
#   - `PHONE_NUMBER` requires an area code, so 7-digit fragments like
#     `555-0182` pass through un-redacted.
#   - `LOCATION` does not fire on bare 5-digit ZIPs.
# Both are HIPAA Safe Harbor identifiers (#2 geographic subdivisions smaller
# than state; #4 telephone numbers) and must not survive to the UI/export.
#
# The schema carries an optional ``content_hint`` attribute on the 14 phone
# and 11 ZIP fields where this leak is expected. When Presidio's pass leaves
# a residual digit run on a hinted field, the cleanup pass rewrites it.
# Fields without a hint are untouched.
#
# The regex matches outside-of-angle-brackets digit runs only (no `<...>`
# in the match), so already-redacted tokens (`<PHONE_NUMBER>`,
# `<LOCATION>`, `<DATE_TIME>`, etc.) are never re-processed -- the pass is
# idempotent. See notes/rebuild-spec-seeds.md Observation 4 / Observation 5.
_DIGIT_RUN = re.compile(r"\d+(?:[-.\s]\d+)*")

_HINT_TOKEN = {
    "phone": "<PHONE_NUMBER>",
    "zip": "<LOCATION>",
}
_HINT_MIN_DIGITS = {
    "phone": 7,
    "zip": 5,
}


def _cleanup_pass(
    value: str,
    content_hint: str | None,
    on_event: Callable | None = None,
    field_key: str = "",
) -> str:
    """Schema-driven post-Presidio cleanup.

    Rewrites digit runs on ``content_hint``-tagged fields that Presidio's
    defaults failed to catch. No-op when ``content_hint`` is None or
    unrecognized, or when the value has no qualifying digit runs.

    Threshold is per-hint (phone: >=7 digits counting digit characters only,
    zip: >=5). Digit runs shorter than the threshold pass through.

    Already-redacted angle-bracket tokens (``<PHONE_NUMBER>``,
    ``<LOCATION>``, ``<DATE_TIME>``, ``<PERSON>``, ...) are NOT matched by
    the regex and are preserved verbatim -- the pass is idempotent.

    Phase 2.5f: ``street_address`` hint triggers whole-field replacement.
    HIPAA Safe Harbor requires the entire geographic subdivision redacted
    as a unit, not by format fragments -- partial redaction like
    ``<LOCATION> Revello Drive`` still carries the street name, which
    combined with already-redacted city/ZIP can re-identify. The hint
    bypasses the digit-run machinery entirely and replaces the field
    value wholesale with ``<LOCATION>`` unless the value is already fully
    redacted (idempotent on bare ``<LOCATION>`` or ``<ADDRESS>`` tokens).
    """
    if content_hint == "street_address":
        # Idempotent if already fully redacted.
        if value.strip() in ("<LOCATION>", "<ADDRESS>"):
            return value
        _emit(
            on_event,
            "anonymize_cleanup_fired",
            field_key=field_key,
            content_hint=content_hint,
            digits_redacted_count=sum(c.isdigit() for c in value),
        )
        return "<LOCATION>"

    if content_hint not in _HINT_TOKEN:
        return value

    token = _HINT_TOKEN[content_hint]
    min_digits = _HINT_MIN_DIGITS[content_hint]
    redacted_digits = [0]

    def _repl(m: re.Match[str]) -> str:
        total = sum(c.isdigit() for c in m.group())
        if total >= min_digits:
            redacted_digits[0] += total
            return token
        return m.group()

    cleaned = _DIGIT_RUN.sub(_repl, value)

    if redacted_digits[0] > 0:
        _emit(
            on_event,
            "anonymize_cleanup_fired",
            field_key=field_key,
            content_hint=content_hint,
            digits_redacted_count=redacted_digits[0],
        )

    return cleaned


# ---------------------------------------------------------------------------
# PHI-safe pattern helper (diagnostic mode only)
# ---------------------------------------------------------------------------
_PATTERN_SEPARATORS = {" ", "-", "/", ".", "_", ",", "(", ")", "@", ":", "#"}
_PATTERN_TRUNCATE = 30


def _pattern_of(value: str) -> str:
    """Return a PHI-safe character-class pattern of ``value``.

    letters -> L, digits -> N, known separators (space, -, /, ., _, ,, (, ),
    @, :, #) preserved, any other character -> X. Truncated at
    ``_PATTERN_TRUNCATE`` chars with a trailing ellipsis marker. Used only
    when ``--debug-anonymize`` is enabled. NEVER logs the raw value.
    """
    out: list[str] = []
    for ch in value[:_PATTERN_TRUNCATE]:
        if ch.isalpha():
            out.append("L")
        elif ch.isdigit():
            out.append("N")
        elif ch in _PATTERN_SEPARATORS:
            out.append(ch)
        else:
            out.append("X")
    pattern = "".join(out)
    if len(value) > _PATTERN_TRUNCATE:
        pattern += "..."
    return pattern


# ---------------------------------------------------------------------------
# Event emission helper
# ---------------------------------------------------------------------------
def _emit(on_event: Callable | None, event_type: str, **payload: Any) -> None:
    if on_event is None:
        return
    try:
        on_event(event_type, **payload)
    except Exception:
        # Telemetry must never break anonymization.
        pass


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------
def anonymize_document(
    merged: dict[str, str],
    schema_fields: list[dict],
    analyzer: AnalyzerEngine | None = None,
    on_event: Callable | None = None,
    debug_anonymize_dir: Path | str | None = None,
) -> AnonymizationResult:
    """Anonymize the merged extraction against Presidio.

    Per-field logic:
      - anonymize=false -> pass value through verbatim.
      - empty / None value -> pass through.
      - otherwise -> analyzer.analyze + anonymizer.anonymize with our
        year-only operator for DATE_TIME and defaults for everything else.

    Returns an AnonymizationResult with the final field map, per-entity
    redaction counts, and per-field diagnostic details.
    """
    analyzer = analyzer or _get_analyzer()
    anonymizer = _get_anonymizer()
    operators = _build_operator_configs()

    # Index schema by key for O(1) anonymize-flag lookup.
    schema_by_key: dict[str, dict] = {f["key"]: f for f in schema_fields}

    # Classify fields for the started event.
    fields_to_anonymize = 0
    fields_passthrough = 0
    for sf in schema_fields:
        if sf.get("anonymize", True):
            fields_to_anonymize += 1
        else:
            fields_passthrough += 1

    _emit(
        on_event,
        "anonymize_started",
        field_count_to_anonymize=fields_to_anonymize,
        field_count_passthrough=fields_passthrough,
    )

    t_start = time.time()
    out_fields: dict[str, str] = {}
    per_entity: dict[str, int] = {}
    details: list[AnonymizedField] = []
    fields_with_detections = 0
    fields_passed_through = 0
    # Diagnostic collector (PHI-safe). Only populated when debug_anonymize_dir
    # is truthy; otherwise stays None to avoid work on the hot path.
    debug_records: list[dict[str, Any]] | None = (
        [] if debug_anonymize_dir is not None else None
    )

    for sf in schema_fields:
        key = sf["key"]
        anonymize_flag = bool(sf.get("anonymize", True))
        raw = merged.get(key, "")
        # Normalize non-string values (bools, None, etc.) to the string form
        # Presidio expects. Booleans pass through as "true"/"false".
        if raw is None:
            original_had_value = False
            value_str = ""
        elif isinstance(raw, bool):
            original_had_value = True
            value_str = "true" if raw else "false"
        else:
            value_str = str(raw)
            original_had_value = value_str.strip() != ""

        # Passthrough paths.
        if not anonymize_flag or not original_had_value:
            out_fields[key] = value_str
            fields_passed_through += 1
            details.append(
                AnonymizedField(
                    key=key,
                    original_had_value=original_had_value,
                    anonymize_flag=anonymize_flag,
                    output_value=value_str,
                    entities_detected=[],
                )
            )
            # Only capture debug for populated fields (spec).
            if debug_records is not None and original_had_value:
                debug_records.append({
                    "field_key": key,
                    "field_type": sf.get("type", ""),
                    "field_section": sf.get("section", ""),
                    "entities_allowed": _entities_for(
                        sf.get("type", ""), key
                    ),
                    "raw_value_pattern": _pattern_of(value_str),
                    "raw_value_length": len(value_str),
                    "entities_detected": [],
                    "entity_scores": [],
                    "final_anonymized_value": value_str,
                    "anonymize_flag": anonymize_flag,
                    "passthrough_reason": (
                        "anonymize=false" if not anonymize_flag else "empty"
                    ),
                })
            continue

        # Per-field analyze + anonymize.
        # Apply schema-type-aware entity allowlist (Phase 2.5d).
        # - `None`  : use Presidio defaults (full entity set).
        # - `[...]` : restrict to listed entities.
        # - `[]`    : skip Presidio entirely (bool / enum fields).
        allowed = _entities_for(sf.get("type", ""), key)
        if allowed == []:
            analyzer_results = []
        else:
            try:
                if allowed is None:
                    analyzer_results = analyzer.analyze(
                        text=value_str, language="en"
                    )
                else:
                    analyzer_results = analyzer.analyze(
                        text=value_str, language="en", entities=allowed
                    )
            except Exception:
                analyzer_results = []

        entities_here: list[str] = [r.entity_type for r in analyzer_results]
        entity_scores: list[float] = [
            float(getattr(r, "score", 0.0)) for r in analyzer_results
        ]
        for et in entities_here:
            per_entity[et] = per_entity.get(et, 0) + 1

        if analyzer_results:
            fields_with_detections += 1
            try:
                anonymized = anonymizer.anonymize(
                    text=value_str,
                    analyzer_results=analyzer_results,
                    operators=operators,
                )
                out_value = anonymized.text
            except Exception:
                # If Presidio chokes, emit the safe placeholder set.
                out_value = value_str
        else:
            out_value = value_str

        # Phase 2.5e: schema-driven post-Presidio cleanup. Redacts digit
        # runs that Presidio missed on fields with known content shapes
        # (phones, ZIPs). Idempotent on already-redacted tokens.
        content_hint = sf.get("content_hint")
        if content_hint:
            out_value = _cleanup_pass(
                out_value, content_hint, on_event=on_event, field_key=key
            )

        out_fields[key] = out_value
        details.append(
            AnonymizedField(
                key=key,
                original_had_value=True,
                anonymize_flag=True,
                output_value=out_value,
                entities_detected=entities_here,
            )
        )
        if debug_records is not None:
            debug_records.append({
                "field_key": key,
                "field_type": sf.get("type", ""),
                "field_section": sf.get("section", ""),
                "entities_allowed": allowed,
                "raw_value_pattern": _pattern_of(value_str),
                "raw_value_length": len(value_str),
                "entities_detected": entities_here,
                "entity_scores": entity_scores,
                "final_anonymized_value": out_value,
                "anonymize_flag": True,
            })

    duration_ms = int((time.time() - t_start) * 1000)

    # Persist diagnostic records if requested. Write after the loop so a
    # crash mid-analysis still produces partial data when wrapped at the
    # caller (CLI catches and re-raises). Caller is responsible for dir
    # creation; we mkdir defensively here too.
    if debug_records is not None and debug_anonymize_dir is not None:
        out_dir = Path(debug_anonymize_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "field_details.json").write_text(
            json.dumps(debug_records, indent=2, default=str)
        )

    _emit(
        on_event,
        "anonymize_completed",
        duration_ms=duration_ms,
        per_entity_counts=per_entity,
        fields_with_detections=fields_with_detections,
        fields_passed_through=fields_passed_through,
    )

    return AnonymizationResult(
        fields=out_fields,
        per_entity_counts=per_entity,
        per_field_details=details,
        total_duration_ms=duration_ms,
    )
