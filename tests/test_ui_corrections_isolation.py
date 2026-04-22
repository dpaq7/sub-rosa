"""PHI-safety rail for the Phase 3 review UI.

Property under test: when the client edits a field in the review page, the
edit MUST stay in `session_state["field_corrections"]` and MUST NOT mutate
`session_state["merged"]` or `session_state["anonymized"]`. Both of those
latter dicts are what flows into Phase 4 exports; they must contain only
pipeline-produced (already anonymized) values.

The test bypasses Streamlit's runtime -- the UI's correction logic is
factored into `scrawlv2.ui.review.apply_correction`, a pure function that
takes a MutableMapping in place of `st.session_state`. If future refactors
route corrections through the merged/anonymized dicts directly, these
assertions fail.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from scrawlv2.ui.review import apply_correction, apply_flag


@dataclass
class _FakeMerged:
    """Lightweight stand-in for MergedDocument."""

    fields: dict[str, Any] = field(default_factory=dict)


@dataclass
class _FakeAnon:
    """Lightweight stand-in for AnonymizationResult."""

    fields: dict[str, str] = field(default_factory=dict)


@pytest.fixture
def session_state_with_results() -> dict[str, Any]:
    """Build a session-state dict shaped like Streamlit's after a successful run."""
    merged = _FakeMerged(fields={
        "claimant_name": "<PERSON>",
        "claimant_ssn": "<US_SSN>",
        "primary_dx_text": "chronic lower back pain",
    })
    anon = _FakeAnon(fields={
        "claimant_name": "<PERSON>",
        "claimant_ssn": "<US_SSN>",
        "primary_dx_text": "chronic lower back pain",
    })
    return {
        "merged": merged,
        "anonymized": anon,
        "field_corrections": {},
        "field_flags": {},
    }


def test_correction_does_not_leak_into_merged(session_state_with_results):
    """PHI-restoring edit to a field must not mutate merged.fields."""
    ss = session_state_with_results
    # Client types in a raw name (PHI). This is feedback signal, not product.
    apply_correction("claimant_name", "Eleanor Vance", ss)

    assert ss["field_corrections"]["claimant_name"] == "Eleanor Vance"
    # CRITICAL: the anonymized/merged dicts remain untouched.
    assert ss["merged"].fields["claimant_name"] == "<PERSON>"
    assert ss["anonymized"].fields["claimant_name"] == "<PERSON>"


def test_correction_does_not_leak_into_anonymized(session_state_with_results):
    ss = session_state_with_results
    apply_correction("claimant_ssn", "123-45-6789", ss)

    assert ss["field_corrections"]["claimant_ssn"] == "123-45-6789"
    assert ss["anonymized"].fields["claimant_ssn"] == "<US_SSN>"
    assert ss["merged"].fields["claimant_ssn"] == "<US_SSN>"


def test_multiple_corrections_accumulate_in_corrections_dict(session_state_with_results):
    ss = session_state_with_results
    apply_correction("claimant_name", "Eleanor Vance", ss)
    apply_correction("primary_dx_text", "chronic lumbar back pain, worsening", ss)

    assert set(ss["field_corrections"]) == {"claimant_name", "primary_dx_text"}
    # Export-bound dicts still untouched.
    assert ss["merged"].fields["primary_dx_text"] == "chronic lower back pain"
    assert ss["anonymized"].fields["primary_dx_text"] == "chronic lower back pain"


def test_flag_does_not_leak_into_export_dicts(session_state_with_results):
    ss = session_state_with_results
    apply_flag("claimant_name", "flagged", "Wrong value", ss)

    assert ss["field_flags"]["claimant_name"] == {
        "action": "flagged",
        "category": "Wrong value",
    }
    # Flags never touch merged / anonymized.
    assert ss["merged"].fields["claimant_name"] == "<PERSON>"
    assert ss["anonymized"].fields["claimant_name"] == "<PERSON>"


def test_unflag_removes_entry(session_state_with_results):
    ss = session_state_with_results
    apply_flag("claimant_name", "flagged", "Wrong value", ss)
    apply_flag("claimant_name", "unflagged", None, ss)

    assert "claimant_name" not in ss["field_flags"]
    # Export-bound dicts still untouched.
    assert ss["anonymized"].fields["claimant_name"] == "<PERSON>"


def test_correction_autoinitializes_dict_when_absent():
    """Test fixture may not pre-seed `field_corrections`; apply_correction creates it."""
    ss: dict[str, Any] = {
        "merged": _FakeMerged(fields={"claimant_name": "<PERSON>"}),
        "anonymized": _FakeAnon(fields={"claimant_name": "<PERSON>"}),
    }
    apply_correction("claimant_name", "Some Name", ss)
    assert ss["field_corrections"] == {"claimant_name": "Some Name"}
    # Invariant still holds.
    assert ss["merged"].fields["claimant_name"] == "<PERSON>"
    assert ss["anonymized"].fields["claimant_name"] == "<PERSON>"
