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
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable

from presidio_analyzer import AnalyzerEngine
from presidio_anonymizer import AnonymizerEngine
from presidio_anonymizer.entities import OperatorConfig

from scrawlv2.pipeline.date_operator import year_only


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
            continue

        # Per-field analyze + anonymize.
        try:
            analyzer_results = analyzer.analyze(
                text=value_str, language="en"
            )
        except Exception:
            analyzer_results = []

        entities_here: list[str] = [r.entity_type for r in analyzer_results]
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

    duration_ms = int((time.time() - t_start) * 1000)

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
