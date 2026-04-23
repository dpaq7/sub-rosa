"""Adversarial PHI leak tests for the Phase 2.5e cleanup pass.

These tests run a real Presidio pass through ``anonymize_document`` on
fields with the ``content_hint`` schema attribute, and assert that the
final output does not contain the raw PHI digits.

The Phase 2 telemetry-export PHI test is a different layer (it scrubs the
event log). These tests guard the *anonymized field map* itself --
the user-facing artifact -- against the leak that Phase 2.5d introduced.
"""
from __future__ import annotations

import pytest

from sub_rosa.pipeline.anonymize import anonymize_document


def test_zip_5digit_does_not_leak_to_output():
    """A bare 5-digit ZIP on a zip-hinted field must NOT survive into
    the anonymized field map. <LOCATION> must take its place.

    This is the load-bearing leak: production SSA case files always have
    5-digit ZIPs, and Presidio's LOCATION recognizer never catches them.
    """
    schema = [
        {
            "key": "claimant_zip",
            "type": "string",
            "section": "1",
            "anonymize": True,
            "content_hint": "zip",
        },
    ]
    raw_zip = "60614"
    result = anonymize_document({"claimant_zip": raw_zip}, schema)
    out = result.fields["claimant_zip"]
    assert raw_zip not in out, f"raw ZIP {raw_zip!r} leaked into output: {out!r}"
    assert out == "<LOCATION>"


def test_phone_7digit_does_not_leak_to_output():
    """A bare 7-digit phone on a phone-hinted field must NOT survive
    into the anonymized field map. <PHONE_NUMBER> must take its place.

    Demo 2 has `555-0182` (no area code) -- Presidio's PHONE_NUMBER
    recognizer requires the area code, so 2.5d alone left this raw.
    """
    schema = [
        {
            "key": "claimant_phone_primary",
            "type": "string",
            "section": "1",
            "anonymize": True,
            "content_hint": "phone",
        },
    ]
    raw_phone = "555-0182"
    result = anonymize_document(
        {"claimant_phone_primary": raw_phone}, schema
    )
    out = result.fields["claimant_phone_primary"]
    assert raw_phone not in out, (
        f"raw phone {raw_phone!r} leaked into output: {out!r}"
    )
    # Also assert no 4+ consecutive digits remain (a tighter check).
    import re
    assert re.search(r"\d{4,}", out) is None, (
        f"4+ consecutive digits leaked into output: {out!r}"
    )
    assert out == "<PHONE_NUMBER>"


def test_zip_in_extended_form_does_not_leak():
    """`60614-1234` (ZIP+4) is 9 digits in two groups; it must be
    redacted on a zip-hinted field. The cleanup regex matches multi-
    group digit runs.

    Note: 9 digits also matches Presidio's US_SSN allowlist for the
    `string` field type, so the redacted token may be `<US_SSN>` or
    `<LOCATION>` depending on which Presidio recognizer wins. The
    invariant we care about is that the raw digits do not leak; the
    exact token chosen is acceptable either way under HIPAA Safe
    Harbor.
    """
    schema = [
        {
            "key": "claimant_zip",
            "type": "string",
            "section": "1",
            "anonymize": True,
            "content_hint": "zip",
        },
    ]
    raw_zip = "60614-1234"
    result = anonymize_document({"claimant_zip": raw_zip}, schema)
    out = result.fields["claimant_zip"]
    assert raw_zip not in out
    assert "60614" not in out
    # Either token is acceptable -- both are properly redacted.
    assert out in ("<LOCATION>", "<US_SSN>")


def test_phone_already_redacted_field_no_double_redaction():
    """An already-redacted <PHONE_NUMBER> token must remain a single
    token, not a duplicated `<PHONE_NUMBER><PHONE_NUMBER>`."""
    schema = [
        {
            "key": "claimant_phone_primary",
            "type": "string",
            "section": "1",
            "anonymize": True,
            "content_hint": "phone",
        },
    ]
    # An area-coded phone is caught by Presidio; the cleanup pass then
    # sees only the angle-bracket token and must leave it alone.
    result = anonymize_document(
        {"claimant_phone_primary": "(312) 555-0182"}, schema
    )
    assert result.fields["claimant_phone_primary"] == "<PHONE_NUMBER>"


def test_street_address_does_not_leak_to_output():
    """Phase 2.5f: a raw street address on a street_address-hinted field
    must NOT survive into the anonymized field map. The whole-field
    replacement means the entire value is ``<LOCATION>`` -- not a
    fragment redaction like ``<LOCATION> Revello Drive`` that still
    carries the street name.

    Demo 2's `claimant_address = "1630 Revello Drive"` is the canonical
    leak -- Phase 4 verification surfaced it. This guards the fix.
    """
    schema = [
        {
            "key": "claimant_address",
            "type": "string",
            "section": "1",
            "anonymize": True,
            "content_hint": "street_address",
        },
    ]
    raw_addr = "1630 Revello Drive"
    result = anonymize_document({"claimant_address": raw_addr}, schema)
    out = result.fields["claimant_address"]
    # Whole-field replacement: no street-name fragment survives.
    assert "Revello" not in out, f"street name leaked: {out!r}"
    assert "1630" not in out, f"house number leaked: {out!r}"
    assert "Drive" not in out, f"street suffix leaked: {out!r}"
    assert out == "<LOCATION>"


def test_street_address_po_box_does_not_leak_to_output():
    """Phase 2.5f: PO Box format on a street_address-hinted field must
    be fully redacted. City tokens embedded in the address field also
    must not leak.
    """
    schema = [
        {
            "key": "contact_1_address",
            "type": "string",
            "section": "2",
            "anonymize": True,
            "content_hint": "street_address",
        },
    ]
    raw_addr = "PO Box 4321, Springfield"
    result = anonymize_document({"contact_1_address": raw_addr}, schema)
    out = result.fields["contact_1_address"]
    assert "4321" not in out, f"box number leaked: {out!r}"
    assert "Springfield" not in out, f"city leaked: {out!r}"
    assert "PO Box" not in out, f"PO Box token leaked: {out!r}"
    assert out == "<LOCATION>"


def test_street_address_leak_blocked_in_markdown_export():
    """Phase 2.5f: the Phase 4 leak path end-to-end. Run anonymize_document
    on an address, pipe to markdown_from_extraction, and assert no
    street-name fragment survives into the rendered markdown.
    """
    from sub_rosa.export.markdown import markdown_from_extraction

    schema = [
        {
            "key": "claimant_address",
            "label": "Mailing address",
            "type": "string",
            "section": "1",
            "page": 3,
            "anonymize": True,
            "content_hint": "street_address",
        },
    ]
    raw_addr = "1630 Revello Drive"
    result = anonymize_document({"claimant_address": raw_addr}, schema)

    md = markdown_from_extraction(
        result.fields,
        schema,
        {"doc_hash": "testhash", "extracted_at": "2026-04-18T00:00:00+00:00"},
    )
    assert "Revello" not in md
    assert "1630" not in md
    assert "Drive" not in md
    assert "<LOCATION>" in md


def test_unhinted_numeric_field_is_unchanged_no_false_redaction():
    """An unhinted field with a numeric value must survive verbatim.
    Guards against accidental over-eager cleanup on non-PHI numerics
    (e.g., claimant_height_inches=6, work_hours_per_day=8)."""
    schema = [
        {
            "key": "claimant_height_inches",
            "type": "string",
            "section": "3",
            "anonymize": True,
        },
        {
            "key": "claimant_height_feet",
            "type": "string",
            "section": "3",
            "anonymize": True,
        },
    ]
    result = anonymize_document(
        {
            "claimant_height_inches": "6",
            "claimant_height_feet": "5",
        },
        schema,
    )
    assert result.fields["claimant_height_inches"] == "6"
    assert result.fields["claimant_height_feet"] == "5"
