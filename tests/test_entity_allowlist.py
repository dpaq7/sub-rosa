"""Tests for the schema-type-driven Presidio entity allowlist (Phase 2.5d).

The allowlist keeps Presidio's aggressive DATE_TIME recognizer from
drowning out correct-but-lower-confidence entity matches (US_SSN,
PHONE_NUMBER, LOCATION) on non-date numeric string fields.

These tests pin the mapping table and the per-type call-skip semantics.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from scrawlv2.pipeline.anonymize import (
    _ENTITIES_BY_TYPE,
    _entities_for,
    _pattern_of,
    anonymize_document,
)


# ---------------------------------------------------------------------------
# _entities_for mapping
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "field_type,expected",
    [
        ("date", ["DATE_TIME"]),
        (
            "string",
            ["PERSON", "PHONE_NUMBER", "EMAIL_ADDRESS", "US_SSN", "LOCATION"],
        ),
        ("narrative", None),
        ("bool", []),
        ("enum", []),
        ("unknown", None),  # fallback to default
        ("", None),
    ],
)
def test_entities_by_type_mapping(field_type, expected):
    assert _entities_for(field_type) == expected


def test_entities_by_type_string_excludes_date_time():
    """The point of Phase 2.5d: DATE_TIME must NOT be allowlisted on
    generic string fields, because Presidio fires DATE_TIME at 0.85
    confidence on phones, SSNs, ZIPs, and address numbers."""
    assert "DATE_TIME" not in _ENTITIES_BY_TYPE["string"]


# ---------------------------------------------------------------------------
# anonymize_document: skip-Presidio paths for empty allowlists
# ---------------------------------------------------------------------------
def _fake_analyzer() -> MagicMock:
    a = MagicMock()
    a.analyze.return_value = []
    return a


def test_bool_fields_skip_presidio_analyze():
    analyzer = _fake_analyzer()
    schema = [
        {"key": "work_stopped_working", "type": "bool", "section": "4",
         "anonymize": True},
    ]
    result = anonymize_document(
        {"work_stopped_working": True},
        schema,
        analyzer=analyzer,
    )
    analyzer.analyze.assert_not_called()
    # Boolean is coerced to "true" and passed through unchanged.
    assert result.fields["work_stopped_working"] == "true"


def test_enum_fields_skip_presidio_analyze():
    analyzer = _fake_analyzer()
    schema = [
        {"key": "some_enum_field", "type": "enum", "section": "1",
         "anonymize": True},
    ]
    result = anonymize_document(
        {"some_enum_field": "OPTION_A"},
        schema,
        analyzer=analyzer,
    )
    analyzer.analyze.assert_not_called()
    assert result.fields["some_enum_field"] == "OPTION_A"


def test_string_field_passes_allowlist_to_analyze():
    analyzer = _fake_analyzer()
    schema = [
        {"key": "claimant_name", "type": "string", "section": "1",
         "anonymize": True},
    ]
    anonymize_document(
        {"claimant_name": "Eleanor Vance"},
        schema,
        analyzer=analyzer,
    )
    # The allowlist for string fields must be passed as `entities=...`.
    _, kwargs = analyzer.analyze.call_args
    assert kwargs.get("entities") == _ENTITIES_BY_TYPE["string"]
    assert "DATE_TIME" not in kwargs["entities"]


def test_narrative_field_uses_presidio_default_allowlist():
    """Narrative (free-text) fields can legitimately contain dates;
    they must NOT have an `entities=` allowlist passed, so Presidio
    analyzes across its full entity set (including DATE_TIME for the
    year-only operator)."""
    analyzer = _fake_analyzer()
    schema = [
        {"key": "condition_description", "type": "narrative", "section": "3",
         "anonymize": True},
    ]
    anonymize_document(
        {"condition_description": "Patient onset 2019; pain since."},
        schema,
        analyzer=analyzer,
    )
    _, kwargs = analyzer.analyze.call_args
    # None -> no `entities` kwarg at all, i.e. Presidio defaults.
    assert "entities" not in kwargs


def test_date_field_restricted_to_date_time():
    analyzer = _fake_analyzer()
    schema = [
        {"key": "some_date_field", "type": "date", "section": "4",
         "anonymize": True},
    ]
    anonymize_document(
        {"some_date_field": "09/22/2024"},
        schema,
        analyzer=analyzer,
    )
    _, kwargs = analyzer.analyze.call_args
    assert kwargs.get("entities") == ["DATE_TIME"]


@pytest.mark.parametrize(
    "key,expected_allowlist",
    [
        # Date-carrying string keys fall through to DATE_TIME.
        ("work_stopped_date", ["DATE_TIME"]),
        ("provider_1_date_first", ["DATE_TIME"]),
        ("provider_2_date_last", ["DATE_TIME"]),
        ("condition_onset_date", ["DATE_TIME"]),
        # Non-date string keys keep the full non-DATE_TIME allowlist.
        ("claimant_name",   _ENTITIES_BY_TYPE["string"]),
        ("claimant_phone_primary", _ENTITIES_BY_TYPE["string"]),
        ("claimant_ssn",    _ENTITIES_BY_TYPE["string"]),
    ],
)
def test_date_like_string_keys_get_date_allowlist(key, expected_allowlist):
    """The schema types every SSA-3368 field as ``string`` -- the
    ``type=date`` bucket is empty. Date-like keys (``_date`` in name, or
    ``_first``/``_last`` suffix) must fall through to DATE_TIME so the
    year-only operator still fires."""
    assert _entities_for("string", key) == expected_allowlist


# ---------------------------------------------------------------------------
# End-to-end (real Presidio): phone/SSN/ZIP recovery on Demo-2-style fields
# ---------------------------------------------------------------------------
def test_string_phone_classified_as_phone_not_date():
    """Integration: a phone-shaped string with an area code should
    redact to <PHONE_NUMBER>, not <DATE_TIME>, under the allowlist."""
    schema = [
        {"key": "claimant_phone_primary", "type": "string", "section": "1",
         "anonymize": True},
    ]
    result = anonymize_document(
        {"claimant_phone_primary": "(312) 555-0182"},
        schema,
    )
    assert result.fields["claimant_phone_primary"] == "<PHONE_NUMBER>"


def test_string_dated_key_year_only_redaction():
    """Date-carrying string fields (type=string, key contains _date) must
    still be recognized as DATE_TIME and redacted via the year-only
    operator, not pass through raw."""
    schema = [
        {"key": "work_stopped_date", "type": "string", "section": "4",
         "anonymize": True},
        {"key": "provider_1_date_first", "type": "string", "section": "7",
         "anonymize": True},
    ]
    result = anonymize_document(
        {
            "work_stopped_date": "09/22/2024",
            "provider_1_date_first": "09/2019",
        },
        schema,
    )
    assert result.fields["work_stopped_date"] == "2024"
    assert result.fields["provider_1_date_first"] == "2019"


def test_string_ssn_classified_as_ssn_not_date():
    """Integration: a raw 9-digit SSN is claimed by DATE_TIME (0.85),
    US_PASSPORT (0.05), US_BANK_NUMBER (0.05), US_SSN (0.05), and
    US_DRIVER_LICENSE (0.01) under Presidio defaults. With DATE_TIME
    excluded, US_SSN should survive and drive the redaction."""
    schema = [
        {"key": "claimant_ssn", "type": "string", "section": "1",
         "anonymize": True},
    ]
    result = anonymize_document(
        {"claimant_ssn": "900428106"},
        schema,
    )
    assert result.fields["claimant_ssn"] == "<US_SSN>"


# ---------------------------------------------------------------------------
# PHI-safe pattern helper
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "value,pattern",
    [
        ("555-0182", "NNN-NNNN"),
        ("Eleanor Vance", "LLLLLLL LLLLL"),
        ("evance@example.com", "LLLLLL@LLLLLLL.LLL"),
        ("", ""),
        ("900428106", "NNNNNNNNN"),
    ],
)
def test_pattern_of_basic(value, pattern):
    assert _pattern_of(value) == pattern


def test_pattern_of_truncates_long_values():
    long = "A" * 100
    pat = _pattern_of(long)
    # 30 "L" plus "..." marker.
    assert pat == "L" * 30 + "..."
