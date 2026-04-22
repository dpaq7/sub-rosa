"""Tests for Phase 2.5c Section 4 work-cluster post-parse inference.

Scope: validate `_infer_work_cluster` behavior across the 5 required scenarios
enumerated in the Phase 2.5c spec. Uses an `EventAccumulator` stub to capture
telemetry events emitted by the inference function.
"""
from __future__ import annotations

from scrawlv2.pipeline.extract import (
    CLUSTER_KEYS,
    _infer_work_cluster,
)
from scrawlv2.telemetry.events import EventAccumulator


# ---------------------------------------------------------------------------
# Test 1a: single-phrase match, STOPPED family, phrase lands in
# `work_never_worked` field (cross-field stuffing from olmOCR).
# ---------------------------------------------------------------------------
def test_single_phrase_stopped_in_never_field():
    acc = EventAccumulator()
    parsed = {
        "work_never_worked": "NO, I have stopped working",
        "work_stopped_working": "",
        "work_currently_working": "",
    }
    _infer_work_cluster(parsed, on_event=acc.emit)
    assert parsed == {
        "work_never_worked": False,
        "work_stopped_working": True,
        "work_currently_working": False,
    }
    assert acc.events_of("work_cluster_ambiguous") == []
    assert acc.events_of("work_cluster_unrecognized") == []


# ---------------------------------------------------------------------------
# Test 1b: single-phrase match, CURRENTLY family, phrase lands in its
# own field.
# ---------------------------------------------------------------------------
def test_single_phrase_currently_match():
    acc = EventAccumulator()
    parsed = {
        "work_never_worked": "",
        "work_stopped_working": "",
        "work_currently_working": "YES, I am currently working",
    }
    _infer_work_cluster(parsed, on_event=acc.emit)
    assert parsed == {
        "work_never_worked": False,
        "work_stopped_working": False,
        "work_currently_working": True,
    }
    assert len(acc.events) == 0


# ---------------------------------------------------------------------------
# Test 2: two contradictory phrase matches -> ambiguous, no rewrite.
# ---------------------------------------------------------------------------
def test_two_phrase_matches_ambiguous():
    acc = EventAccumulator()
    parsed = {
        "work_never_worked": "NEVER WORKED",
        "work_stopped_working": "stopped working in 2024",
        "work_currently_working": "",
    }
    # Snapshot for unchanged assertion.
    original = dict(parsed)
    _infer_work_cluster(parsed, on_event=acc.emit)
    assert parsed == original

    ambig = acc.events_of("work_cluster_ambiguous")
    assert len(ambig) == 1
    payload = ambig[0].payload
    assert payload["matched_families"] == ["NEVER", "STOPPED"]
    assert acc.events_of("work_cluster_unrecognized") == []


# ---------------------------------------------------------------------------
# Test 3: zero phrases, all 3 fields empty/None -> no-op, no events.
# ---------------------------------------------------------------------------
def test_zero_phrases_all_empty_noop():
    acc = EventAccumulator()
    parsed = {
        "work_never_worked": None,
        "work_stopped_working": None,
        "work_currently_working": None,
    }
    _infer_work_cluster(parsed, on_event=acc.emit)
    assert parsed == {
        "work_never_worked": None,
        "work_stopped_working": None,
        "work_currently_working": None,
    }
    assert len(acc.events) == 0


# ---------------------------------------------------------------------------
# Test 4: zero phrases, one field has non-bool content (date contamination)
# -> emit `work_cluster_unrecognized` with scrubbed blob (no literal date).
# ---------------------------------------------------------------------------
def test_zero_phrases_date_contamination_unrecognized():
    acc = EventAccumulator()
    parsed = {
        "work_never_worked": None,
        "work_stopped_working": "09/22/2024",
        "work_currently_working": None,
    }
    original = dict(parsed)
    _infer_work_cluster(parsed, on_event=acc.emit)
    # Fields unchanged.
    assert parsed == original

    unrecog = acc.events_of("work_cluster_unrecognized")
    assert len(unrecog) == 1
    blob = unrecog[0].payload["blob"]
    # Date must NOT appear literally. The scrubber replaces it with <DATE>.
    assert "09/22/2024" not in blob
    assert "<DATE>" in blob
    # No digit-run of length >= 3 should survive.
    import re
    assert re.search(r"\d{3,}", blob) is None


# ---------------------------------------------------------------------------
# Test 5: standard bool variants already coerced -> inference is a no-op.
# ---------------------------------------------------------------------------
def test_already_coerced_bools_noop():
    acc = EventAccumulator()
    parsed = {
        "work_never_worked": False,
        "work_stopped_working": True,
        "work_currently_working": False,
    }
    _infer_work_cluster(parsed, on_event=acc.emit)
    assert parsed == {
        "work_never_worked": False,
        "work_stopped_working": True,
        "work_currently_working": False,
    }
    assert len(acc.events) == 0


# ---------------------------------------------------------------------------
# Sanity: CLUSTER_KEYS contract intact.
# ---------------------------------------------------------------------------
def test_cluster_keys_contract():
    assert CLUSTER_KEYS == (
        "work_never_worked",
        "work_stopped_working",
        "work_currently_working",
    )
