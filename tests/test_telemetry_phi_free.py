"""Adversarial PHI-safety rail for the telemetry export pipeline.

Two complementary tests:
  A) Negative -- a well-behaved pipeline emitted only safe payloads; the
     export must contain zero PHI hits. Baseline guarantee.
  B) Adversarial -- a CARELESS pipeline emitted PHI-laden payloads
     (e.g. raw SSN as an event field). The export must STILL contain zero
     PHI hits, because `evaluation_json_from_state` filters defensively.

These tests survive unchanged into Phase 4. They are the single most
important invariant in the build: if future changes weaken the filter,
the tests fail loudly.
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


# PHI patterns.  Any hit in the serialized export is a failure.
PHI_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("SSN", re.compile(r"\b\d{3}-?\d{2}-?\d{4}\b")),
    ("PHONE", re.compile(r"\b\d{3}[-.\s]\d{3}[-.\s]\d{4}\b")),
    ("EMAIL", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
]

# Literal name / identifier tokens to search for.
PHI_LITERALS: list[str] = [
    "Alan Bessick",
    "Margaret Holloway",
    "Eleanor Vance",
    "Evance",
    "Bessick",
    "evance",
    "bessick",
]


def assert_no_phi(serialized: str) -> None:
    for label, pat in PHI_PATTERNS:
        m = pat.search(serialized)
        assert m is None, f"PHI pattern {label} leaked: {m.group(0)!r}"
    for lit in PHI_LITERALS:
        assert lit not in serialized, f"PHI literal leaked: {lit!r}"


# ---------------------------------------------------------------------------
# Test A -- negative (pipeline is well-behaved, only safe payloads emitted).
# ---------------------------------------------------------------------------
def test_A_negative_no_phi_in_safe_events():
    acc = EventAccumulator()
    acc.emit("ingest_started", page_count=12)
    acc.emit("ingest_completed", page_count=12, duration_ms=1234)
    acc.emit(
        "section_extract_started",
        section="1",
        page=1,
        subcall=0,
        prompt_version="v1",
    )
    acc.emit(
        "section_extract_completed",
        section="1",
        page=1,
        subcall=0,
        duration_ms=5678,
    )
    acc.emit(
        "merge_completed",
        fields_populated=63,
        fields_empty=193,
        conflicts_count=0,
    )
    acc.emit(
        "anonymize_completed",
        duration_ms=800,
        fields_with_detections=12,
        fields_passed_through=0,
    )

    run_metadata = {
        "doc_hash": "abcdef123456",  # hex-only string -> safe (SAFE_KEY_LIKE)
        "duration_ms": 12345,
        "model_name": "olmocr_v1",
    }
    feedback_state = {"field_keys": ["claimant_ssn", "claimant_name"]}

    out = evaluation_json_from_state(run_metadata, acc, feedback_state)
    serialized = json.dumps(out)

    assert_no_phi(serialized)
    # Basic shape assertions.
    assert out["_schema_version"] == "scrawlv2_evaluation.v1"
    assert out["pipeline"]["event_count"] == 6
    # All 6 events survived the filter.
    assert out["pipeline"]["events_dropped"] == 0


# ---------------------------------------------------------------------------
# Test B -- adversarial (pipeline carelessly stuffed PHI into payloads).
# The filter must still produce a PHI-free export.
# ---------------------------------------------------------------------------
def test_B_adversarial_phi_laden_payloads_get_scrubbed():
    acc = EventAccumulator()

    # Offender #1: raw SSN stored in a numeric-looking field.
    acc.emit("careless_event_1", ssn="900-42-8106", claimant="Eleanor Vance")

    # Offender #2: email and phone in telemetry payload.
    acc.emit(
        "careless_event_2",
        email="evance@example.com",
        phone="555-0182",
        note="Patient Alan Bessick presented with...",
    )

    # Offender #3: PHI nested in a list of values.
    acc.emit(
        "careless_event_3",
        flagged_values=["900428106", "Margaret Holloway", "555.555.1234"],
    )

    # Offender #4: PHI nested inside a sub-dict.
    acc.emit(
        "careless_event_4",
        details={
            "patient_name": "Alan Bessick",
            "ssn": "900-42-8106",
            "valid_count": 5,  # safely numeric -- should survive as 5
        },
    )

    # Offender #5: an unsafe event type name (should be dropped whole).
    acc.emit("Patient: Alan Bessick event", page=1)

    run_metadata = {
        "doc_hash": "abcdef123456",
        "careless_owner": "Alan Bessick",   # unsafe string value
        "careless_email": "evance@example.com",
    }
    feedback_state = {
        "field_keys": ["claimant_ssn"],
        "notes": "User thinks SSN 900-42-8106 looks wrong",  # unsafe
    }

    out = evaluation_json_from_state(run_metadata, acc, feedback_state)
    serialized = json.dumps(out)

    # The critical invariant.
    assert_no_phi(serialized)

    # One event had an unsafe event type and must have been dropped.
    assert out["pipeline"]["events_dropped"] >= 1

    # And the scrubber inserted REDACTED markers where PHI strings had been.
    assert REDACTED in serialized

    # Safe numeric nested value should have survived.
    # (Find the details dict for careless_event_4.)
    e4 = [
        e for e in out["pipeline"]["events"]
        if e["event_type"] == "careless_event_4"
    ]
    assert len(e4) == 1
    assert e4[0]["payload"]["details"]["valid_count"] == 5


# ---------------------------------------------------------------------------
# Defense-in-depth: a "torture" payload of pure PHI still yields a
# PHI-free serialization.
# ---------------------------------------------------------------------------
def test_C_torture_phi_corpus():
    acc = EventAccumulator()
    # Deliberately shove a mess of PHI into one payload.
    acc.emit(
        "bad_event",
        ssn1="123-45-6789",
        ssn2="123456789",
        phone1="(555) 123-4567",
        phone2="555.123.4567",
        phone3="555 123 4567",
        email="john.doe@example.com",
        name_a="Alan Bessick",
        name_b="Margaret Holloway",
        name_c="Eleanor Vance",
    )
    out = evaluation_json_from_state({}, acc, {})
    serialized = json.dumps(out)
    assert_no_phi(serialized)
