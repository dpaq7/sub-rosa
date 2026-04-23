"""Tests for the Phase 2.5f ``street_address`` content_hint.

Under HIPAA Safe Harbor, street addresses are identifier #2 (geographic
subdivisions smaller than state). Partial redaction like
``<LOCATION> Revello Drive`` still carries the street name, which
combined with already-redacted city/ZIP can re-identify the claimant.
The fix is whole-field replacement keyed off the schema-declared
``content_hint="street_address"``.

These tests pin the semantics of the cleanup for the new hint and the
schema tagging of exactly 12 address fields.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from sub_rosa.pipeline.anonymize import _cleanup_pass, anonymize_document


# ---------------------------------------------------------------------------
# 8 required unit tests for _cleanup_pass with street_address hint
# ---------------------------------------------------------------------------
def test_raw_address_full_redaction():
    """Canonical raw street address gets full-field replacement."""
    assert _cleanup_pass("1630 Revello Drive", "street_address") == "<LOCATION>"


def test_apartment_prefix_full_redaction():
    """Apartment prefix does not confuse the whole-field replacement."""
    assert (
        _cleanup_pass("Apt 4, 1630 Revello Drive", "street_address")
        == "<LOCATION>"
    )


def test_po_box_full_redaction():
    """PO Box format is a street address under HIPAA and gets redacted."""
    assert _cleanup_pass("PO Box 4321", "street_address") == "<LOCATION>"


def test_rural_route_full_redaction():
    """Rural route format is a street address and gets redacted."""
    assert (
        _cleanup_pass("Rural Route 3, Box 42", "street_address")
        == "<LOCATION>"
    )


def test_commercial_format_full_redaction():
    """Commercial addresses with suite numbers get redacted whole."""
    assert (
        _cleanup_pass("2815 Addison St, Suite 4", "street_address")
        == "<LOCATION>"
    )


def test_already_redacted_bare_token_idempotent():
    """Bare ``<LOCATION>`` token must pass through unchanged."""
    assert _cleanup_pass("<LOCATION>", "street_address") == "<LOCATION>"


def test_already_redacted_whitespace_idempotent():
    """Whitespace-padded ``<LOCATION>`` must pass through unchanged."""
    assert _cleanup_pass(" <LOCATION> ", "street_address") == " <LOCATION> "


def test_already_redacted_address_token_idempotent():
    """Bare ``<ADDRESS>`` token must also pass through unchanged."""
    assert _cleanup_pass("<ADDRESS>", "street_address") == "<ADDRESS>"


def test_nonaddress_field_with_digits_no_cleanup_fires():
    """No hint -> whole-field replacement must NOT fire.

    Synthetic case: claimant_height_inches = "6" has content_hint=None.
    The cleanup pass must return the value verbatim.
    """
    assert _cleanup_pass("6", None) == "6"


# ---------------------------------------------------------------------------
# Telemetry: anonymize_cleanup_fired emitted on street_address hit
# ---------------------------------------------------------------------------
def test_street_address_cleanup_emits_telemetry():
    """When the street_address cleanup fires, the event must be emitted
    with field_key, content_hint, and digits_redacted_count matching the
    existing phone/zip hint shape."""
    events: list[tuple[str, dict]] = []

    def capture(event_type: str, **payload):
        events.append((event_type, payload))

    _cleanup_pass(
        "1630 Revello Drive",
        "street_address",
        on_event=capture,
        field_key="claimant_address",
    )

    hits = [e for e in events if e[0] == "anonymize_cleanup_fired"]
    assert len(hits) == 1
    payload = hits[0][1]
    assert payload["field_key"] == "claimant_address"
    assert payload["content_hint"] == "street_address"
    # "1630" has 4 digits; the house number drives the digit count.
    assert payload["digits_redacted_count"] == 4


def test_street_address_idempotent_does_not_emit_telemetry():
    """Already-redacted ``<LOCATION>`` must not re-fire the event."""
    events: list[tuple[str, dict]] = []

    def capture(event_type: str, **payload):
        events.append((event_type, payload))

    _cleanup_pass(
        "<LOCATION>",
        "street_address",
        on_event=capture,
        field_key="claimant_address",
    )
    hits = [e for e in events if e[0] == "anonymize_cleanup_fired"]
    assert hits == []


# ---------------------------------------------------------------------------
# Schema sanity: exactly 12 street_address fields tagged
# ---------------------------------------------------------------------------
_EXPECTED_STREET_ADDRESS_KEYS = {
    "claimant_address",
    "contact_1_address",
    "contact_2_address",
    "training_address",
    "provider_1_address",
    "provider_2_address",
    "provider_3_address",
    "provider_4_address",
    "provider_5_address",
    "provider_6_address",
    "other_org_address",
    "completer_address",
}

# Facility/org name fields must NOT be tagged; Presidio's ORGANIZATION
# recognizer handles those. Separate beta finding if it doesn't.
_FACILITY_NAME_KEYS = {
    "education_school_name",
    "special_ed_school_name",
    "training_facility_name",
    "support_facility_name",
}


def _load_schema() -> dict:
    p = (
        Path(__file__).parent.parent
        / "src"
        / "sub_rosa"
        / "schema"
        / "ssa_3368_bk.json"
    )
    return json.loads(p.read_text())


def test_schema_street_address_fields_tagged_exactly():
    """Exactly the 12 address fields get the street_address hint."""
    schema = _load_schema()
    tagged = {
        f["key"] for f in schema["fields"]
        if f.get("content_hint") == "street_address"
    }
    assert tagged == _EXPECTED_STREET_ADDRESS_KEYS
    assert len(tagged) == 12


def test_schema_facility_name_fields_have_no_hint():
    """Facility/org name fields must not carry a content_hint --
    Presidio's ORGANIZATION recognizer is expected to handle them."""
    schema = _load_schema()
    for f in schema["fields"]:
        if f["key"] in _FACILITY_NAME_KEYS:
            assert "content_hint" not in f, (
                f"{f['key']} must not have a content_hint "
                f"(got {f.get('content_hint')!r}) -- it's an org name, "
                f"not a street address."
            )


def test_schema_total_tagged_fields_is_37():
    """Phase 2.5e + 2.5f: 14 phone + 11 zip + 12 street_address = 37 tagged."""
    schema = _load_schema()
    tagged = [
        f for f in schema["fields"]
        if f.get("content_hint") is not None
    ]
    assert len(tagged) == 37


# ---------------------------------------------------------------------------
# anonymize_document integration: the 12 tagged fields redact to <LOCATION>
# ---------------------------------------------------------------------------
def test_anonymize_document_redacts_street_address_field():
    """End-to-end: a raw street address on a tagged field comes out as
    ``<LOCATION>`` through the full anonymize_document flow."""
    schema = [
        {
            "key": "claimant_address",
            "type": "string",
            "section": "1",
            "anonymize": True,
            "content_hint": "street_address",
        },
    ]
    result = anonymize_document(
        {"claimant_address": "1630 Revello Drive"},
        schema,
    )
    assert result.fields["claimant_address"] == "<LOCATION>"
