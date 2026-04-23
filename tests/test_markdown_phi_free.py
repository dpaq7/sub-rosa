"""Adversarial PHI-safety rail for the Markdown export.

The markdown generator is SCHEMA-DRIVEN: it iterates `schema_fields` and
reads `anonymized_fields[key]` for each. Adversarial extra keys in the
input dict that are NOT in the schema cannot escape to output. That is
the real safety property -- anonymization is upstream, but if upstream
misses, the markdown layer cannot leak a key the schema doesn't know about.

Additionally we assert:
  - Presidio tokens present when provided as values.
  - Non-PHI pass-through values rendered verbatim.
  - Empty sections produce zero output (no header + blank).
  - Schema order preserved within / across sections.
  - `None` / empty string values skipped.
  - Bool values rendered as checked/unchecked.
"""
from __future__ import annotations

import re

from scrawlv2.export.markdown import markdown_from_extraction


SCHEMA_FIELDS_SAMPLE: list[dict] = [
    # Section 1 (Claimant Identity)
    {"key": "claimant_name", "label": "Name", "type": "string", "section": "1", "page": 3},
    {"key": "claimant_ssn", "label": "SSN", "type": "string", "section": "1", "page": 3},
    {"key": "claimant_phone_primary", "label": "Primary phone", "type": "string", "section": "1", "page": 3},
    {"key": "claimant_email", "label": "Email", "type": "string", "section": "1", "page": 3},
    {"key": "claimant_zip", "label": "ZIP", "type": "string", "section": "1", "page": 3},
    {"key": "claimant_state", "label": "State", "type": "string", "section": "1", "page": 3},
    {"key": "claimant_city", "label": "City", "type": "string", "section": "1", "page": 3},
    # Section 3 (Medical Conditions)
    {"key": "condition_1", "label": "Condition 1", "type": "string", "section": "3", "page": 5},
    # Section 4 (Work Status)
    {"key": "work_stopped_date", "label": "Work stopped date", "type": "string", "section": "4", "page": 6},
    {"key": "work_can_perform", "label": "Can perform work", "type": "bool", "section": "4", "page": 6},
    {"key": "work_stopped_reason_disability", "label": "Stopped due to disability", "type": "bool", "section": "4", "page": 6},
    # Section 7 (Medications)
    {"key": "med_1_name", "label": "Medication 1", "type": "string", "section": "7", "page": 9},
    # Section 11 (Remarks) -- always empty in this fixture
    {"key": "remarks_text", "label": "Remarks", "type": "narrative", "section": "11", "page": 13},
    # Section 12
    {"key": "completer_name", "label": "Completer", "type": "string", "section": "12", "page": 14},
]


ANONYMIZED_SAMPLE: dict[str, str] = {
    "claimant_name": "<PERSON>",
    "claimant_ssn": "<US_SSN>",
    "claimant_phone_primary": "<PHONE_NUMBER>",
    "claimant_email": "<EMAIL_ADDRESS>",
    "claimant_zip": "<LOCATION>",
    "claimant_state": "IL",            # non-PHI pass-through
    "claimant_city": "Chicago",        # raw (represents a Presidio miss; still in schema, still rendered)
    "condition_1": "<PERSON>",         # Presidio mis-classified; token still rendered
    "work_stopped_date": "2024",
    "work_can_perform": False,
    "work_stopped_reason_disability": True,
    "med_1_name": "Oxycodone",
    "remarks_text": "",
    "completer_name": None,
    # --- Adversarial extra keys NOT in schema ---
    "adversarial_leak_ssn": "900-42-8106",
    "adversarial_leak_name": "Eleanor Vance",
    "adversarial_leak_phone": "555-0182",
    "adversarial_leak_email": "evance@example.com",
}


METADATA_SAMPLE: dict = {
    "doc_hash": "abcdef123456",
    "extracted_at": "2026-04-18T12:00:00+00:00",
}


# ---------------------------------------------------------------------------
# The core safety test.
# ---------------------------------------------------------------------------
def test_schema_driven_iteration_drops_extra_keys():
    md = markdown_from_extraction(
        ANONYMIZED_SAMPLE, SCHEMA_FIELDS_SAMPLE, METADATA_SAMPLE
    )

    # Adversarial extras MUST NOT appear.
    assert "900-42-8106" not in md
    assert "Eleanor Vance" not in md
    assert "555-0182" not in md
    assert "evance@example.com" not in md
    assert "adversarial_leak_ssn" not in md
    assert "adversarial_leak_name" not in md


def test_presidio_tokens_render_verbatim():
    md = markdown_from_extraction(
        ANONYMIZED_SAMPLE, SCHEMA_FIELDS_SAMPLE, METADATA_SAMPLE
    )
    for token in ("<PERSON>", "<US_SSN>", "<PHONE_NUMBER>", "<EMAIL_ADDRESS>", "<LOCATION>"):
        assert token in md, f"missing presidio token: {token}"


def test_non_phi_pass_through_values_render():
    md = markdown_from_extraction(
        ANONYMIZED_SAMPLE, SCHEMA_FIELDS_SAMPLE, METADATA_SAMPLE
    )
    assert "IL" in md
    assert "Chicago" in md
    assert "2024" in md
    assert "Oxycodone" in md


def test_bool_rendering():
    md = markdown_from_extraction(
        ANONYMIZED_SAMPLE, SCHEMA_FIELDS_SAMPLE, METADATA_SAMPLE
    )
    assert "**Can perform work:** unchecked" in md
    assert "**Stopped due to disability:** checked" in md


def test_empty_sections_skipped():
    md = markdown_from_extraction(
        ANONYMIZED_SAMPLE, SCHEMA_FIELDS_SAMPLE, METADATA_SAMPLE
    )
    # Section 11 has only `remarks_text=""` and section 12 has
    # `completer_name=None`. Neither header should appear.
    assert "## Section 11" not in md
    assert "## Section 12" not in md
    # Spec 2: no dangling blank header.
    assert "Remarks" not in md.split("# SSA-3368-BK Extraction")[-1].split("## Section")[-1]


def test_populated_sections_emit_header_once():
    md = markdown_from_extraction(
        ANONYMIZED_SAMPLE, SCHEMA_FIELDS_SAMPLE, METADATA_SAMPLE
    )
    assert "## Section 1 — Claimant Identity" in md
    assert "## Section 3 — Medical Conditions, Height, Weight" in md
    assert "## Section 4 — Work Status" in md
    assert "## Section 7 — Medications" in md


def test_section_order_preserved():
    md = markdown_from_extraction(
        ANONYMIZED_SAMPLE, SCHEMA_FIELDS_SAMPLE, METADATA_SAMPLE
    )
    idx_1 = md.index("## Section 1")
    idx_3 = md.index("## Section 3")
    idx_4 = md.index("## Section 4")
    idx_7 = md.index("## Section 7")
    assert idx_1 < idx_3 < idx_4 < idx_7


def test_field_order_within_section_preserved():
    md = markdown_from_extraction(
        ANONYMIZED_SAMPLE, SCHEMA_FIELDS_SAMPLE, METADATA_SAMPLE
    )
    # In section 1: Name before SSN before Phone before Email before ZIP
    # before State before City (schema order).
    section1 = md.split("## Section 1")[1].split("## Section")[0]
    idx_name = section1.index("**Name:**")
    idx_ssn = section1.index("**SSN:**")
    idx_phone = section1.index("**Primary phone:**")
    idx_email = section1.index("**Email:**")
    idx_zip = section1.index("**ZIP:**")
    idx_state = section1.index("**State:**")
    idx_city = section1.index("**City:**")
    assert idx_name < idx_ssn < idx_phone < idx_email < idx_zip < idx_state < idx_city


def test_header_block_present():
    md = markdown_from_extraction(
        ANONYMIZED_SAMPLE, SCHEMA_FIELDS_SAMPLE, METADATA_SAMPLE
    )
    assert md.startswith("# SSA-3368-BK Extraction")
    assert "- Document: abcdef123456" in md
    assert "- Extracted: 2026-04-18T12:00:00+00:00" in md
    assert "- Anonymization:" in md
    assert "> This file contains anonymized field values." in md


def test_empty_value_skipped_in_populated_section():
    md = markdown_from_extraction(
        ANONYMIZED_SAMPLE, SCHEMA_FIELDS_SAMPLE, METADATA_SAMPLE
    )
    # remarks_text is "" -- its whole section is skipped already, but also
    # ensure we don't produce a bare "**Remarks:**" row anywhere.
    assert "**Remarks:**" not in md


def test_deterministic_same_inputs_same_output():
    a = markdown_from_extraction(
        ANONYMIZED_SAMPLE, SCHEMA_FIELDS_SAMPLE, METADATA_SAMPLE
    )
    b = markdown_from_extraction(
        ANONYMIZED_SAMPLE, SCHEMA_FIELDS_SAMPLE, METADATA_SAMPLE
    )
    assert a == b


def test_only_populated_section_headers_present_in_output():
    """Regression: a section with ALL fields empty must emit zero bytes."""
    fields = [
        {"key": "a", "label": "A", "type": "string", "section": "1", "page": 1},
        {"key": "b", "label": "B", "type": "string", "section": "2", "page": 2},
    ]
    anon = {"a": "hello", "b": ""}
    md = markdown_from_extraction(anon, fields, METADATA_SAMPLE)
    assert "## Section 1" in md
    assert "## Section 2" not in md
