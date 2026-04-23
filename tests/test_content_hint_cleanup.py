"""Tests for the Phase 2.5e schema-driven post-Presidio cleanup pass.

Presidio's default recognizers leak 7-digit phones (`555-0182`) and
5-digit ZIPs (`60614`) on the allowlisted `string` type. Phase 2.5e
adds a ``content_hint`` attribute on 14 phone and 11 ZIP fields; the
cleanup pass redacts digit runs on hinted fields after Presidio.

These tests pin the semantics of the cleanup function and the schema
tagging. See notes/rebuild-spec-seeds.md Observation 4 / Observation 5.
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from sub_rosa.pipeline.anonymize import _cleanup_pass, anonymize_document


# ---------------------------------------------------------------------------
# _cleanup_pass unit tests (6 required cases)
# ---------------------------------------------------------------------------
def test_phone_7digit_raw_redacted():
    """A raw 7-digit phone on a phone-hinted field gets redacted."""
    assert _cleanup_pass("555-0182", "phone") == "<PHONE_NUMBER>"


def test_phone_10digit_presidio_already_caught_noop():
    """Already-redacted <PHONE_NUMBER> token must pass through verbatim."""
    assert _cleanup_pass("<PHONE_NUMBER>", "phone") == "<PHONE_NUMBER>"


def test_zip_5digit_raw_redacted():
    """A raw 5-digit ZIP on a zip-hinted field gets redacted."""
    assert _cleanup_pass("60614", "zip") == "<LOCATION>"


def test_zip_already_redacted_noop():
    """Already-redacted <LOCATION> token must pass through verbatim."""
    assert _cleanup_pass("<LOCATION>", "zip") == "<LOCATION>"


def test_nonhint_field_with_digits_noop():
    """No hint -> cleanup is a no-op even if digit runs exist."""
    # claimant_height_inches holds "6" without a hint; must not be redacted.
    assert _cleanup_pass("6", None) == "6"
    # Unknown hints also no-op.
    assert _cleanup_pass("6", "unknown_hint") == "6"


def test_phone_mixed_residual_digit_run_redacted():
    """Residual raw digit run is redacted; already-redacted token untouched."""
    got = _cleanup_pass("call <PHONE_NUMBER> or 555-0182", "phone")
    assert got == "call <PHONE_NUMBER> or <PHONE_NUMBER>"


# ---------------------------------------------------------------------------
# Additional threshold / idempotency checks (not in the required 6, but
# useful to pin the boundary behavior so refactors don't silently drift.)
# ---------------------------------------------------------------------------
def test_phone_short_digit_run_under_threshold_passthrough():
    """<7 digits (e.g. a dangling "012") is below threshold and passes."""
    # "012" has 3 digits; phone threshold is 7.
    assert _cleanup_pass("012", "phone") == "012"


def test_zip_short_digit_run_under_threshold_passthrough():
    """<5 digits (e.g. a 4-digit apt number) is below threshold and passes."""
    assert _cleanup_pass("1234", "zip") == "1234"


def test_cleanup_is_idempotent():
    """Running cleanup twice produces the same output as running once."""
    once = _cleanup_pass("call <PHONE_NUMBER> or 555-0182", "phone")
    twice = _cleanup_pass(once, "phone")
    assert twice == once


# ---------------------------------------------------------------------------
# Schema sanity: exactly 14 phone + 11 ZIP fields tagged
# ---------------------------------------------------------------------------
_EXPECTED_PHONE_KEYS = {
    "claimant_phone_primary",
    "claimant_phone_secondary",
    "contact_1_phone",
    "contact_2_phone",
    "training_facility_phone",
    "provider_1_phone",
    "provider_2_phone",
    "provider_3_phone",
    "provider_4_phone",
    "provider_5_phone",
    "provider_6_phone",
    "other_org_phone",
    "support_facility_phone",
    "completer_phone",
}
_EXPECTED_ZIP_KEYS = {
    "claimant_zip",
    "contact_1_zip",
    "contact_2_zip",
    "training_zip",
    "provider_1_zip",
    "provider_2_zip",
    "provider_3_zip",
    "provider_4_zip",
    "provider_5_zip",
    "provider_6_zip",
    "completer_zip",
}


def _load_schema() -> dict:
    p = Path(__file__).parent.parent / "src" / "sub_rosa" / "schema" / "ssa_3368_bk.json"
    return json.loads(p.read_text())


def test_schema_phone_fields_tagged_exactly():
    schema = _load_schema()
    tagged = {
        f["key"] for f in schema["fields"]
        if f.get("content_hint") == "phone"
    }
    assert tagged == _EXPECTED_PHONE_KEYS
    assert len(tagged) == 14


def test_schema_zip_fields_tagged_exactly():
    schema = _load_schema()
    tagged = {
        f["key"] for f in schema["fields"]
        if f.get("content_hint") == "zip"
    }
    assert tagged == _EXPECTED_ZIP_KEYS
    assert len(tagged) == 11


def test_schema_no_other_content_hints():
    """Only `phone`, `zip`, and `street_address` hints are in the MVP
    vocabulary (Phase 2.5e + 2.5f)."""
    schema = _load_schema()
    hints = {
        f.get("content_hint") for f in schema["fields"]
        if f.get("content_hint") is not None
    }
    assert hints == {"phone", "zip", "street_address"}


def test_schema_fields_without_hints_untouched():
    """219 fields have no content_hint (Phase 2.5f added 12 street_address)."""
    schema = _load_schema()
    without = [f for f in schema["fields"] if "content_hint" not in f]
    assert len(without) == 256 - 14 - 11 - 12


# ---------------------------------------------------------------------------
# Integration: cleanup wires through anonymize_document (telemetry event)
# ---------------------------------------------------------------------------
def test_anonymize_document_invokes_cleanup_on_hinted_field():
    """When Presidio leaves raw digits on a hinted field, the cleanup
    pass takes over and emits a telemetry event."""
    events: list[tuple[str, dict]] = []

    def capture(event_type: str, **payload):
        events.append((event_type, payload))

    schema = [
        {
            "key": "claimant_phone_primary",
            "type": "string",
            "section": "1",
            "anonymize": True,
            "content_hint": "phone",
        },
    ]
    # "555-0182" is a 7-digit phone -- below Presidio's area-code floor,
    # so cleanup must take over.
    result = anonymize_document(
        {"claimant_phone_primary": "555-0182"},
        schema,
        on_event=capture,
    )
    assert result.fields["claimant_phone_primary"] == "<PHONE_NUMBER>"

    cleanup_events = [e for e in events if e[0] == "anonymize_cleanup_fired"]
    assert len(cleanup_events) == 1
    payload = cleanup_events[0][1]
    assert payload["field_key"] == "claimant_phone_primary"
    assert payload["content_hint"] == "phone"
    assert payload["digits_redacted_count"] == 7


def test_anonymize_document_cleanup_noop_when_presidio_caught_it():
    """When Presidio already redacted the phone (via area-coded match),
    the cleanup pass sees `<PHONE_NUMBER>`, finds no residual digit run,
    and does not emit a telemetry event."""
    events: list[tuple[str, dict]] = []

    def capture(event_type: str, **payload):
        events.append((event_type, payload))

    schema = [
        {
            "key": "claimant_phone_primary",
            "type": "string",
            "section": "1",
            "anonymize": True,
            "content_hint": "phone",
        },
    ]
    # "(312) 555-0182" has an area code, so Presidio catches it on its own.
    result = anonymize_document(
        {"claimant_phone_primary": "(312) 555-0182"},
        schema,
        on_event=capture,
    )
    assert result.fields["claimant_phone_primary"] == "<PHONE_NUMBER>"
    cleanup_events = [e for e in events if e[0] == "anonymize_cleanup_fired"]
    assert cleanup_events == []


def test_anonymize_document_cleanup_not_applied_to_unhinted_field():
    """claimant_height_inches has no content_hint; a bare digit must pass
    through untouched."""
    schema = [
        {
            "key": "claimant_height_inches",
            "type": "string",
            "section": "3",
            "anonymize": True,
        },
    ]
    result = anonymize_document(
        {"claimant_height_inches": "6"},
        schema,
    )
    assert result.fields["claimant_height_inches"] == "6"
