"""PHI-safety + shape tests for the real Phase 4 evaluation JSON generator.

The Phase 2 shell-level adversarial tests live in
`tests/test_telemetry_phi_free.py` and still pass on the real generator
(shell-shape back-compat is preserved). These tests additionally verify:

  - `_summary` template matches the exact byte-for-byte f-string spec.
  - `field_actions` correctly reflects corrections + flags.
  - `field_actions_summary.by_category` counts correctly.
  - `section_anonymization` maps UI labels to JSON keys.
  - PHI stuffed into event payloads does not escape anywhere in the
    serialized output.
"""
from __future__ import annotations

import json
import re

import pytest

from scrawlv2.telemetry.events import EventAccumulator
from scrawlv2.telemetry.export_json import (
    REDACTED,
    evaluation_json_from_state,
)


# Shared PHI detectors.
PHI_PATTERNS = [
    re.compile(r"\b\d{3}-?\d{2}-?\d{4}\b"),                       # SSN
    re.compile(r"\b\d{3}[-.\s]\d{3}[-.\s]\d{4}\b"),               # phone
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
]
PHI_LITERALS = ["Alan Bessick", "Eleanor Vance", "Margaret Holloway"]


def assert_no_phi(s: str) -> None:
    for pat in PHI_PATTERNS:
        m = pat.search(s)
        assert m is None, f"PHI leak: {m.group(0)!r}"
    for lit in PHI_LITERALS:
        assert lit not in s, f"PHI literal leak: {lit!r}"


# Small schema used across tests.
SCHEMA = [
    {"key": "claimant_name", "section": "1", "page": 3},
    {"key": "claimant_ssn", "section": "1", "page": 3},
    {"key": "condition_1", "section": "3", "page": 5},
    {"key": "work_stopped_date", "section": "4", "page": 6},
    {"key": "med_1_name", "section": "7", "page": 9},
]


def _build_acc_basic() -> EventAccumulator:
    acc = EventAccumulator()
    acc.emit("ingest_started", longest_side_px=1280)
    acc.emit("ingest_completed", page_count=14, duration_ms=1234)
    acc.emit(
        "section_extract_completed",
        section="1",
        page=3,
        subcall=0,
        duration_ms=3000,
        validation_error_count=0,
    )
    acc.emit(
        "section_extract_completed",
        section="3",
        page=5,
        subcall=0,
        duration_ms=2500,
        validation_error_count=1,
    )
    acc.emit("extract_stage_completed", duration_ms=9000, result_count=2)
    acc.emit(
        "merge_completed",
        fields_populated=63,
        fields_empty=193,
        conflicts_count=0,
        duration_ms=10,
    )
    acc.emit(
        "anonymize_completed",
        duration_ms=800,
        per_entity_counts={"PERSON": 5, "US_SSN": 2},
        fields_with_detections=7,
        fields_passed_through=0,
    )
    acc.emit("anonymize_cleanup_fired", field_key="claimant_zip", content_hint="zip", digits_redacted_count=5)
    acc.emit("anonymize_cleanup_fired", field_key="claimant_phone_primary", content_hint="phone", digits_redacted_count=10)
    return acc


def test_summary_template_exact():
    acc = _build_acc_basic()
    feedback = {
        "field_corrections": {"claimant_name": "Jane Doe", "med_1_name": "Aspirin"},
        "field_flags": {
            "claimant_ssn": {"action": "flagged", "category": "Wrong value"},
        },
        "section_anonymization": {1: "correct", 3: "hid too much"},
        "overall_rating": "usable with edits",
        "comment": "Form was hard to read in spots.",
        "schema_fields": SCHEMA,
    }
    run_metadata = {
        "run_id": "abcdef123456",
        "doc_hash": "abcdef123456",
        "duration_seconds": 42,
        "pipeline_version": "v1",
        "model_name": "olmocr_v1",
        "schema_version": "v1",
        "prompt_versions": {"section_1": "v1"},
    }
    out = evaluation_json_from_state(run_metadata, acc, feedback)
    # 63 populated, 2 corrections, 1 flag, 2 section judgments
    expected = (
        "SSA-3368-BK extraction. 63 of 256 fields populated, "
        "2 corrections, 1 flags, 2 section anonymization judgments. "
        "Overall rating: usable with edits. Comment attached."
    )
    assert out["_summary"] == expected


def test_summary_template_no_comment_no_rating():
    acc = _build_acc_basic()
    feedback = {
        "field_corrections": {},
        "field_flags": {},
        "section_anonymization": {},
        "overall_rating": None,
        "comment": "",
        "schema_fields": SCHEMA,
    }
    out = evaluation_json_from_state({}, acc, feedback)
    expected = (
        "SSA-3368-BK extraction. 63 of 256 fields populated, "
        "0 corrections, 0 flags, 0 section anonymization judgments. "
        "Overall rating: not provided. No comment."
    )
    assert out["_summary"] == expected


def test_summary_whitespace_only_comment_treated_as_no_comment():
    acc = _build_acc_basic()
    feedback = {
        "field_corrections": {},
        "field_flags": {},
        "section_anonymization": {},
        "overall_rating": "excellent",
        "comment": "   \n\t  ",
    }
    out = evaluation_json_from_state({}, acc, feedback)
    assert out["_summary"].endswith("No comment.")


def test_field_actions_reconstruction():
    acc = _build_acc_basic()
    feedback = {
        "field_corrections": {
            "claimant_name": "Jane Doe",
            "med_1_name": "Aspirin",
        },
        "field_flags": {
            "claimant_name": {"action": "flagged", "category": "Wrong value"},
            "claimant_ssn": {"action": "flagged", "category": "Hidden too much"},
            "condition_1": {"action": "flagged", "category": None},
        },
        "section_anonymization": {},
        "overall_rating": None,
        "comment": "",
        "schema_fields": SCHEMA,
    }
    out = evaluation_json_from_state({}, acc, feedback)

    actions = out["feedback"]["field_actions"]
    keyed = {a["field_key"]: a for a in actions}

    # claimant_name: both edited & flagged
    assert keyed["claimant_name"]["action"] == "edited_and_flagged"
    assert keyed["claimant_name"]["failure_category"] == "wrong_value"
    assert keyed["claimant_name"]["section"] == "1"

    # claimant_ssn: flagged-only
    assert keyed["claimant_ssn"]["action"] == "flagged"
    assert keyed["claimant_ssn"]["failure_category"] == "hidden_too_much"

    # med_1_name: edited-only, no category
    assert keyed["med_1_name"]["action"] == "edited"
    assert keyed["med_1_name"]["failure_category"] is None

    # condition_1: flagged with no category -> category None in output
    assert keyed["condition_1"]["action"] == "flagged"
    assert keyed["condition_1"]["failure_category"] is None

    summary = out["feedback"]["field_actions_summary"]
    assert summary["total_actions"] == 4
    # Edited = claimant_name + med_1_name = 2
    assert summary["edited"] == 2
    # Flagged = claimant_name + claimant_ssn + condition_1 = 3
    assert summary["flagged"] == 3
    assert summary["by_category"]["wrong_value"] == 1
    assert summary["by_category"]["hidden_too_much"] == 1
    assert summary["by_category"]["missed_phi"] == 0
    assert summary["by_category"]["missing"] == 0
    assert summary["by_category"]["other"] == 0


def test_section_anonymization_mapping():
    acc = _build_acc_basic()
    feedback = {
        "field_corrections": {},
        "field_flags": {},
        "section_anonymization": {
            1: "correct",
            3: "hid too much",
            7: "missed some PHI",
        },
        "overall_rating": None,
        "comment": "",
        "schema_fields": SCHEMA,
    }
    out = evaluation_json_from_state({}, acc, feedback)
    sa = out["feedback"]["section_anonymization"]
    as_map = {entry["section"]: entry["judgment"] for entry in sa}
    assert as_map == {1: "correct", 3: "hid_too_much", 7: "missed_some_phi"}


def test_pipeline_reconstruction_shape():
    acc = _build_acc_basic()
    out = evaluation_json_from_state({}, acc, {})
    pipe = out["pipeline"]
    assert pipe["ingest"]["page_count"] == 14
    assert pipe["ingest"]["duration_ms"] == 1234
    assert pipe["merge"]["fields_populated"] == 63
    assert pipe["merge"]["fields_empty"] == 193
    assert pipe["anonymize"]["duration_ms"] == 800
    assert pipe["anonymize"]["per_entity_redaction_counts"]["PERSON"] == 5
    assert pipe["anonymize"]["cleanup_fired_count"] == 2
    assert pipe["extract"]["total_duration_ms"] == 9000
    assert pipe["extract"]["per_section_durations_ms"]["section_1"] == 3000
    assert pipe["extract"]["per_section_durations_ms"]["section_3"] == 2500
    assert pipe["extract"]["per_section_schema_validation"]["section_1"] == "pass"
    assert pipe["extract"]["per_section_schema_validation"]["section_3"] == "errors"


def test_footer_present():
    out = evaluation_json_from_state({}, EventAccumulator(), {})
    assert "no PHI" in out["_footer"]


def test_adversarial_phi_in_event_payloads_scrubbed():
    acc = EventAccumulator()
    acc.emit("ingest_completed", page_count=1, duration_ms=10)
    acc.emit(
        "section_extract_completed",
        section="1",
        page=3,
        subcall=0,
        duration_ms=100,
        careless_name="Alan Bessick",     # PHI stuffed in
        careless_ssn="900-42-8106",
        validation_error_count=0,
    )
    acc.emit(
        "anonymize_completed",
        duration_ms=100,
        per_entity_counts={"PERSON": 1},
        careless_email="evance@example.com",   # PHI stuffed in
    )
    feedback = {
        "field_corrections": {},
        "field_flags": {},
        "section_anonymization": {},
        "overall_rating": None,
        "comment": "",
        "schema_fields": SCHEMA,
    }
    out = evaluation_json_from_state({}, acc, feedback)
    serialized = json.dumps(out)
    assert_no_phi(serialized)


def test_comment_verbatim_in_output():
    """Comment is explicitly verbatim-attached by design (spec)."""
    acc = EventAccumulator()
    feedback = {
        "field_corrections": {},
        "field_flags": {},
        "section_anonymization": {},
        "overall_rating": None,
        "comment": "Form was blurry in section 3. Suggest higher DPI.",
        "schema_fields": SCHEMA,
    }
    out = evaluation_json_from_state({}, acc, feedback)
    assert out["feedback"]["comment"] == (
        "Form was blurry in section 3. Suggest higher DPI."
    )


def test_rating_normalization_in_feedback_block():
    acc = EventAccumulator()
    feedback = {
        "field_corrections": {},
        "field_flags": {},
        "section_anonymization": {},
        "overall_rating": "usable with edits",
        "comment": "",
        "schema_fields": SCHEMA,
    }
    out = evaluation_json_from_state({}, acc, feedback)
    # Inside feedback block -- normalized to snake_case so it passes allowlist.
    assert out["feedback"]["overall_rating"] == "usable_with_edits"
    assert out["feedback"]["rating_skipped"] is False


def test_rating_none_marks_skipped():
    acc = EventAccumulator()
    out = evaluation_json_from_state({}, acc, {"overall_rating": None})
    assert out["feedback"]["rating_skipped"] is True
    assert out["feedback"]["overall_rating"] is None
