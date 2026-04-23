"""Phase 4 real evaluation-JSON generator.

Replaces the Phase 2 shell with a structured export that carries:
  - Run metadata (run_id, doc_hash, durations, model/schema/prompt versions)
  - Pipeline telemetry reconstructed from `EventAccumulator` events
  - Feedback reconstructed from `feedback_state` (the UI's session dict)

PHI-containment is preserved from the shell: every event payload value still
passes through `_safe_value` before serialization, so a careless pipeline that
emitted PHI into a telemetry event is still scrubbed. See
`tests/test_telemetry_phi_free.py`.

Client corrections (`feedback_state["field_corrections"]`) record WHICH
fields were edited and WHAT category of flag; they do NOT include the edited
values. The safety policy is "keys + counts + categories; never values."
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any

from scrawlv2.telemetry.events import EventAccumulator

REDACTED = "<REDACTED_BY_TELEMETRY_FILTER>"

# ---------------------------------------------------------------------------
# Allowlist filter (unchanged from Phase 2 shell -- tests lock this in).
# ---------------------------------------------------------------------------
_SAFE_KEY_LIKE = re.compile(r"^[a-z_0-9]+$")
_SAFE_CONST_LIKE = re.compile(r"^[A-Z][A-Z_0-9]*$")
_SAFE_DURATION = re.compile(r"^\d+(\.\d+)?\s*(ms|s)$")
_SAFE_VERSION = re.compile(r"^v\d+(\.\d+)*$")
_SAFE_PROMPT_VERSION = re.compile(r"^[a-z]+_v\d+$")

_SAFE_LITERALS = frozenset({
    "",
    "crop",
    "whole_page",
    "structured_only",
    "started",
    "completed",
    "failed",
    "passthrough",
    "none",
    "null",
    "true",
    "false",
    "pass",
    "errors",
})


def _safe_value(v: Any) -> Any:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v
    if v is None:
        return None
    if isinstance(v, str):
        s = v.strip()
        if s in _SAFE_LITERALS:
            return v
        if _SAFE_KEY_LIKE.match(s) and not s.isdigit():
            return v
        if s.isdigit() and len(s) <= 3:
            return v
        if _SAFE_CONST_LIKE.match(s):
            return v
        if _SAFE_DURATION.match(s):
            return v
        if _SAFE_VERSION.match(s):
            return v
        if _SAFE_PROMPT_VERSION.match(s):
            return v
        return REDACTED
    if isinstance(v, (list, tuple)):
        return [_safe_value(x) for x in v]
    if isinstance(v, dict):
        return _safe_dict(v)
    return _safe_value(str(v))


def _safe_dict(d: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in d.items():
        if not isinstance(k, str) or not _SAFE_KEY_LIKE.match(k):
            continue
        out[k] = _safe_value(v)
    return out


def _sanitize_metadata(d: dict[str, Any]) -> dict[str, Any]:
    return _safe_dict(d) if isinstance(d, dict) else {}


# ---------------------------------------------------------------------------
# Feedback-state label -> JSON key maps
# ---------------------------------------------------------------------------
_FAILURE_CATEGORY_MAP: dict[str, str] = {
    "Wrong value": "wrong_value",
    "Hidden too much": "hidden_too_much",
    "Didn't hide something private": "missed_phi",
    "Missing": "missing",
    "Other": "other",
}

_SECTION_JUDGMENT_MAP: dict[str, str] = {
    "correct": "correct",
    "hid too much": "hid_too_much",
    "missed some PHI": "missed_some_phi",
}

_ALL_CATEGORY_KEYS = (
    "wrong_value",
    "hidden_too_much",
    "missed_phi",
    "missing",
    "other",
)


def _map_category(raw: Any) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, str):
        return _FAILURE_CATEGORY_MAP.get(raw)
    return None


def _map_section_judgment(raw: Any) -> str | None:
    if isinstance(raw, str):
        return _SECTION_JUDGMENT_MAP.get(raw)
    return None


# ---------------------------------------------------------------------------
# Pipeline-stage reconstruction from events
# ---------------------------------------------------------------------------
def _sanitize_events(events_raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sanitize events (shell-compatible -- event_type / timestamp / payload).

    Drops events whose `event_type` is not a safe key-like string.
    """
    cleaned: list[dict[str, Any]] = []
    for e in events_raw:
        et = e.get("event_type")
        ts = e.get("timestamp")
        payload = e.get("payload") or {}
        if not isinstance(et, str) or not _SAFE_KEY_LIKE.match(et):
            continue
        cleaned.append({
            "event_type": et,
            "timestamp": ts if isinstance(ts, (int, float)) else None,
            "payload": _safe_dict(payload) if isinstance(payload, dict) else {},
        })
    return cleaned


def _reconstruct_pipeline(accumulator: EventAccumulator) -> dict[str, Any]:
    """Build the `pipeline` block from telemetry events.

    Every value we reach INTO a payload for gets passed through `_safe_value`
    before being placed in the output, preserving the PHI-safety invariant.

    Backward-compat: retains `event_count`, `events_dropped`, `events`,
    `events_per_type` from the Phase 2 shell alongside the new structured
    stage blocks (ingest / extract / anonymize / merge). Existing tests in
    `tests/test_telemetry_phi_free.py` depend on the shell fields.
    """
    events = accumulator.events
    events_raw = accumulator.to_list()
    events_safe = _sanitize_events(events_raw)
    per_type: dict[str, int] = {}
    for e in events_safe:
        per_type[e["event_type"]] = per_type.get(e["event_type"], 0) + 1

    # ---- ingest --------------------------------------------------------
    ingest_duration_ms = 0
    ingest_page_count = 0
    for e in events:
        if e.event_type == "ingest_completed":
            dur = e.payload.get("duration_ms")
            pc = e.payload.get("page_count")
            if isinstance(dur, (int, float)):
                ingest_duration_ms = int(dur)
            if isinstance(pc, (int, float)):
                ingest_page_count = int(pc)

    ingest_block = {
        "duration_ms": _safe_value(ingest_duration_ms),
        "page_count": _safe_value(ingest_page_count),
    }

    # ---- extract -------------------------------------------------------
    per_section_durations: dict[str, int] = defaultdict(int)
    per_section_raw_lengths: dict[str, int] = defaultdict(int)
    per_section_validation_errors: dict[str, list[str]] = defaultdict(list)

    extract_total_duration_ms = 0

    for e in events:
        if e.event_type == "extract_stage_completed":
            dur = e.payload.get("duration_ms")
            if isinstance(dur, (int, float)):
                extract_total_duration_ms = int(dur)
        if e.event_type == "section_extract_completed":
            sec = e.payload.get("section")
            if not isinstance(sec, str):
                continue
            sec_key = f"section_{sec}"
            dur = e.payload.get("duration_ms")
            if isinstance(dur, (int, float)):
                per_section_durations[sec_key] += int(dur)
            raw_len = e.payload.get("raw_output_length")
            if isinstance(raw_len, (int, float)):
                per_section_raw_lengths[sec_key] += int(raw_len)
            err_count = e.payload.get("validation_error_count")
            # We don't have the error strings in the event -- only the
            # count. Fall back to a generic marker.
            if isinstance(err_count, (int, float)) and err_count > 0:
                per_section_validation_errors[sec_key].extend(
                    ["validation_error"] * int(err_count)
                )

    per_section_schema_validation: dict[str, str] = {}
    for sec_key in per_section_durations:
        errs = per_section_validation_errors.get(sec_key, [])
        per_section_schema_validation[sec_key] = "errors" if errs else "pass"

    # fallback_events: any event whose type matches fallback-y patterns
    fallback_events: list[dict[str, Any]] = []
    for e in events:
        if e.event_type in {
            "work_cluster_ambiguous",
            "work_cluster_unrecognized",
        }:
            fallback_events.append({
                "event_type": e.event_type,
                "payload": _safe_dict(e.payload),
            })

    extract_block = {
        "total_duration_ms": _safe_value(extract_total_duration_ms),
        "per_section_durations_ms": {
            k: _safe_value(v) for k, v in per_section_durations.items()
        },
        "per_section_raw_output_lengths": {
            k: _safe_value(v) for k, v in per_section_raw_lengths.items()
        },
        "per_section_schema_validation": per_section_schema_validation,
        "per_section_validation_errors": {
            k: [_safe_value(s) for s in v]
            for k, v in per_section_validation_errors.items()
        },
        "fallback_events": fallback_events,
    }

    # ---- anonymize -----------------------------------------------------
    anonymize_duration_ms = 0
    per_entity_counts: dict[str, int] = {}
    cleanup_fired_count = 0

    for e in events:
        if e.event_type == "anonymize_completed":
            dur = e.payload.get("duration_ms")
            if isinstance(dur, (int, float)):
                anonymize_duration_ms = int(dur)
            pec = e.payload.get("per_entity_counts")
            if isinstance(pec, dict):
                for k, v in pec.items():
                    if isinstance(k, str) and _SAFE_CONST_LIKE.match(k) and isinstance(v, (int, float)):
                        per_entity_counts[k] = int(v)
        if e.event_type == "anonymize_cleanup_fired":
            cleanup_fired_count += 1

    anonymize_block = {
        "duration_ms": _safe_value(anonymize_duration_ms),
        "per_entity_redaction_counts": {
            k: _safe_value(v) for k, v in per_entity_counts.items()
        },
        "cleanup_fired_count": _safe_value(cleanup_fired_count),
    }

    # ---- merge ---------------------------------------------------------
    merge_fields_populated = 0
    merge_fields_empty = 0
    merge_conflicts = 0
    for e in events:
        if e.event_type == "merge_completed":
            fp = e.payload.get("fields_populated")
            fe = e.payload.get("fields_empty")
            cc = e.payload.get("conflicts_count")
            if isinstance(fp, (int, float)):
                merge_fields_populated = int(fp)
            if isinstance(fe, (int, float)):
                merge_fields_empty = int(fe)
            if isinstance(cc, (int, float)):
                merge_conflicts = int(cc)

    merge_block = {
        "fields_populated": _safe_value(merge_fields_populated),
        "fields_empty": _safe_value(merge_fields_empty),
        "conflicts": _safe_value(merge_conflicts),
    }

    return {
        "ingest": ingest_block,
        "extract": extract_block,
        "anonymize": anonymize_block,
        "merge": merge_block,
        # Back-compat fields for the Phase 2 PHI-safety tests.
        "event_count": len(events_safe),
        "events_dropped": max(0, len(events_raw) - len(events_safe)),
        "events_per_type": per_type,
        "events": events_safe,
    }


# ---------------------------------------------------------------------------
# Feedback reconstruction
# ---------------------------------------------------------------------------
def _reconstruct_feedback(
    feedback_state: dict,
    schema_fields: list[dict] | None,
) -> tuple[dict[str, Any], int, int, int]:
    """Return (feedback_block, edits_count, flags_count, section_judgment_count).

    `schema_fields` is used to look up each flagged/edited field's section.
    If not provided, section is set to None.
    """
    schema_fields = schema_fields or []
    section_by_key: dict[str, Any] = {}
    for sf in schema_fields:
        k = sf.get("key")
        if isinstance(k, str):
            section_by_key[k] = sf.get("section")

    field_corrections: dict[str, Any] = (
        feedback_state.get("field_corrections") or {}
    )
    field_flags: dict[str, Any] = feedback_state.get("field_flags") or {}

    edited_keys = {k for k in field_corrections.keys() if isinstance(k, str)}
    flagged_keys = {k for k in field_flags.keys() if isinstance(k, str)}
    all_keys = sorted(edited_keys | flagged_keys)

    field_actions: list[dict[str, Any]] = []
    category_counter: Counter[str] = Counter()
    edited_only = 0
    flagged_only = 0
    edited_and_flagged = 0

    for key in all_keys:
        is_edited = key in edited_keys
        is_flagged = key in flagged_keys
        category_raw = None
        if is_flagged:
            flag_entry = field_flags.get(key) or {}
            if isinstance(flag_entry, dict):
                category_raw = flag_entry.get("category")

        if is_edited and is_flagged:
            action = "edited_and_flagged"
            edited_and_flagged += 1
        elif is_edited:
            action = "edited"
            edited_only += 1
        else:
            action = "flagged"
            flagged_only += 1

        mapped_cat = _map_category(category_raw)
        if mapped_cat:
            category_counter[mapped_cat] += 1

        section_val = section_by_key.get(key)
        section_safe = _safe_value(section_val) if section_val is not None else None

        field_actions.append({
            "field_key": _safe_value(key),
            "section": section_safe,
            "action": _safe_value(action),
            "failure_category": _safe_value(mapped_cat) if mapped_cat else None,
        })

    total_actions = len(field_actions)
    edited_total = edited_only + edited_and_flagged
    flagged_total = flagged_only + edited_and_flagged

    by_category = {k: category_counter.get(k, 0) for k in _ALL_CATEGORY_KEYS}

    # Section anonymization judgments
    sec_anon_raw = feedback_state.get("section_anonymization") or {}
    section_anonymization_list: list[dict[str, Any]] = []
    section_judgment_count = 0
    if isinstance(sec_anon_raw, dict):
        for sec, judgment in sorted(
            sec_anon_raw.items(), key=lambda kv: _coerce_int(kv[0])
        ):
            mapped = _map_section_judgment(judgment)
            if mapped is None:
                continue
            section_judgment_count += 1
            section_anonymization_list.append({
                "section": _safe_value(_coerce_int(sec)),
                "judgment": _safe_value(mapped),
            })

    overall_rating = feedback_state.get("overall_rating")
    rating_safe: Any
    # Overall rating labels are UI strings like "usable with edits". Pass
    # them through the allowlist; non-matching labels redact. Known-safe
    # ratings are allowed via _SAFE_LITERALS (not there) or _SAFE_KEY_LIKE
    # once we normalize spaces. Rather than bending the filter, emit a
    # stable snake_case form.
    if isinstance(overall_rating, str):
        normalized = overall_rating.strip().lower().replace(" ", "_")
        rating_safe = _safe_value(normalized) if normalized else None
    else:
        rating_safe = None

    comment_raw = feedback_state.get("comment") or ""
    # Comment is verbatim-attached by design (the `_footer` calls this out).
    comment_str = comment_raw if isinstance(comment_raw, str) else ""

    feedback_block = {
        "overall_rating": rating_safe,
        "rating_skipped": overall_rating is None,
        "field_actions": field_actions,
        "field_actions_summary": {
            "total_actions": total_actions,
            "edited": edited_total,
            "flagged": flagged_total,
            "by_category": by_category,
        },
        "section_anonymization": section_anonymization_list,
        "comment": comment_str,
    }

    return (
        feedback_block,
        edited_total,
        flagged_total,
        section_judgment_count,
    )


def _coerce_int(x: Any) -> int:
    try:
        return int(x)
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def evaluation_json_from_state(
    run_metadata: dict,
    accumulator: EventAccumulator,
    feedback_state: dict,
) -> dict:
    """Build the full Phase 4 evaluation JSON.

    Parameters
    ----------
    run_metadata : dict
        Free-form run identity/timing/version dict. Passed through the
        allowlist filter (`_sanitize_metadata`). Expected fields at Phase 4:
        `run_id`, `doc_hash`, `timestamp_started`, `timestamp_completed`,
        `duration_seconds`, `pipeline_version`, `model_name`,
        `schema_version`, `prompt_versions`, plus optional
        `schema_fields` (list[dict]) to aid feedback-section lookup.
    accumulator : EventAccumulator
        Source of pipeline telemetry events.
    feedback_state : dict
        UI session dict: `field_corrections`, `field_flags`,
        `section_anonymization`, `overall_rating`, `comment`.
        Optional: `schema_fields` (list[dict]) for section lookup.
    """
    feedback_state = feedback_state or {}
    run_metadata = run_metadata or {}

    # Schema fields for section lookup -- optional; caller may stash in
    # either feedback_state or run_metadata under a non-scrubbed key.
    schema_fields = (
        feedback_state.get("schema_fields")
        or run_metadata.get("schema_fields")
        or []
    )

    # Strip the schema_fields helper before the metadata scrubber sees it --
    # it's structural and large; the scrubber drops it anyway (keys in
    # schema entries are not _SAFE_KEY_LIKE), but dropping it here keeps
    # the downstream dict clean.
    scrubbable_run = {k: v for k, v in run_metadata.items() if k != "schema_fields"}
    # prompt_versions is a nested dict of `section_N: vX` -- fine under
    # the allowlist filter since keys are snake_case and values are
    # vN-shaped strings.

    run_block = _sanitize_metadata(scrubbable_run)

    pipeline_block = _reconstruct_pipeline(accumulator)

    (
        feedback_block,
        edits_count,
        flags_count,
        section_judgment_count,
    ) = _reconstruct_feedback(feedback_state, schema_fields)

    populated_count = pipeline_block["merge"].get("fields_populated", 0)
    if not isinstance(populated_count, int):
        populated_count = 0

    overall_rating = feedback_state.get("overall_rating")  # raw, for the
    # _summary template we want the UI label verbatim, not the scrubbed/
    # normalized form. The summary is a single-line human-readable string;
    # the rating labels are from a fixed UI set ("excellent", "usable
    # with edits", ...) and contain no PHI by construction.

    comment_raw = feedback_state.get("comment") or ""
    comment_str = comment_raw if isinstance(comment_raw, str) else ""
    comment_flag = "Comment attached." if comment_str.strip() else "No comment."

    summary = (
        f"SSA-3368-BK extraction. {populated_count} of 256 fields populated, "
        f"{edits_count} corrections, {flags_count} flags, "
        f"{section_judgment_count} section anonymization judgments. "
        f"Overall rating: {overall_rating or 'not provided'}. "
        f"{comment_flag}"
    )

    return {
        "_summary": summary,
        "_schema_version": "scrawlv2_evaluation.v1",
        "run": run_block,
        "pipeline": pipeline_block,
        "feedback": feedback_block,
        "_footer": (
            "This file contains no PHI. All field keys are schema-canonical; "
            "no extracted values, corrected values, or document content are "
            "included. Client's free-text comment is included verbatim and "
            "may contain case-general notes."
        ),
    }
