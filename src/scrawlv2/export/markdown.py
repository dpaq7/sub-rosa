"""Pure Markdown renderer for anonymized SSA-3368-BK extractions.

Contract
--------
Pure function, no I/O, no session state, no client-correction injection.
Same inputs -> same outputs. No timestamps in the body (only in the header
`Extracted:` line, which is an input).

Safety property
---------------
The renderer iterates `schema_fields`; extra keys in `anonymized_fields`
that are NOT in the schema are IGNORED. That is the real adversarial
defense: injecting `adversarial_leak_ssn` into the dict cannot escape to
output unless the schema grows a matching field. Anonymization itself is
upstream; we trust the input values for the *schema's* keys.
"""
from __future__ import annotations

from typing import Any

# Hardcoded section titles -- labels match the review UI so the client's
# mental model carries over from review to download.
SECTION_TITLES: dict[str, str] = {
    "1": "Claimant Identity",
    "2": "Contact Persons",
    "3": "Medical Conditions, Height, Weight",
    "4": "Work Status",
    "5": "Education and Training",
    "6": "Work History",
    "7": "Medications",
    "8": "Healthcare Providers and Tests",
    "9": "Other Information Sources",
    "10": "Vocational Rehabilitation and Support",
    "11": "Remarks",
    "12": "Completer Signature Block",
}


def _render_value(value: Any, field_type: str) -> str | None:
    """Render a single field value for markdown output.

    Returns None to skip the field entirely (empty / None / unset).
    """
    if value is None:
        return None

    if field_type == "bool":
        if value is True:
            return "checked"
        if value is False:
            return "unchecked"
        # Stringy bools ("true"/"false") coerce like normal strings below.

    if isinstance(value, str):
        stripped = value.strip()
        if stripped == "":
            return None
        return value

    if isinstance(value, bool):
        # Non-bool-typed field that happens to carry a bool value; render
        # as string rather than dropping.
        return "checked" if value else "unchecked"

    # Numbers, other scalars -- stringify.
    return str(value)


def markdown_from_extraction(
    anonymized_fields: dict[str, str],
    schema_fields: list[dict],
    metadata: dict,
) -> str:
    """Render anonymized extraction to Markdown. Pure; deterministic.

    Parameters
    ----------
    anonymized_fields
        {key: post-Presidio-post-cleanup value}. Typically contains all 256
        schema keys but extra keys are tolerated (and silently dropped -- see
        safety note in module docstring).
    schema_fields
        The schema's "fields" array in schema order. Drives iteration.
    metadata
        {"doc_hash": str, "extracted_at": iso8601, "anonymization_note": str}.
        `anonymization_note` is optional; a sensible default is used if absent.
    """
    doc_hash = metadata.get("doc_hash", "?")
    extracted_at = metadata.get("extracted_at", "?")
    anon_note = metadata.get(
        "anonymization_note",
        "Presidio default (names, SSNs, phones, emails, dates, locations "
        "redacted) + content_hint cleanup (phone/ZIP fallback)",
    )

    # ---- Header block (always present) ---------------------------------
    lines: list[str] = [
        "# SSA-3368-BK Extraction",
        "",
        f"- Document: {doc_hash}",
        f"- Extracted: {extracted_at}",
        f"- Anonymization: {anon_note}",
        "",
        "> This file contains anonymized field values. Review before sharing externally.",
        "",
    ]

    # ---- Body: group schema_fields by section, in schema section order --
    sections_in_order: list[str] = []
    section_fields: dict[str, list[dict]] = {}
    for sf in schema_fields:
        sec = sf.get("section")
        if sec is None:
            continue
        sec_str = str(sec)
        if sec_str not in section_fields:
            section_fields[sec_str] = []
            sections_in_order.append(sec_str)
        section_fields[sec_str].append(sf)

    # Schema section order is 1..12 numerically; sort to be safe.
    def _sec_sort(s: str) -> tuple[int, str]:
        try:
            return (int(s), s)
        except ValueError:
            return (10_000, s)

    sections_in_order.sort(key=_sec_sort)

    for sec_str in sections_in_order:
        rendered_rows: list[str] = []
        for sf in section_fields[sec_str]:
            key = sf["key"]
            field_type = sf.get("type", "string")
            label = sf.get("label", key)

            if key not in anonymized_fields:
                # Schema-driven safety: missing key is empty.
                continue
            raw_val = anonymized_fields[key]
            rendered = _render_value(raw_val, field_type)
            if rendered is None:
                continue
            rendered_rows.append(f"- **{label}:** {rendered}")

        if not rendered_rows:
            # Spec 2: empty section -> zero output.
            continue

        title = SECTION_TITLES.get(sec_str, f"Section {sec_str}")
        lines.append(f"## Section {sec_str} — {title}")
        lines.append("")
        lines.extend(rendered_rows)
        lines.append("")

    # Trailing newline for POSIX friendliness.
    return "\n".join(lines).rstrip("\n") + "\n"
