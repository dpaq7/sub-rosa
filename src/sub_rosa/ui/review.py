"""Page 3 -- Review.

Grouped by schema section. Each section is an `st.expander`:
  - default expanded state: expanded if section has any populated fields
  - per-section "Show empty fields" toggle reveals empty rows
  - per-section anonymization judgment (correct / hid too much / missed PHI)

Each field row:
  - left: schema label
  - center: `st.text_input` prefilled with the anonymized value (edits captured in
    session_state["field_corrections"]; NEVER flows back into merged/anonymized)
  - right: flag checkbox; when flagged, a reason selectbox appears

Bottom:
  - overall rating (4-option radio)
  - comment box (<=500 chars) with loud PHI warning
  - three export placeholder buttons (Phase 4 will wire them up)
"""
from __future__ import annotations

from typing import Any, MutableMapping

import streamlit as st

from sub_rosa.pipeline.anonymize import AnonymizationResult
from sub_rosa.pipeline.merge import MergedDocument
from sub_rosa.ui import export as export_page


# ---------------------------------------------------------------------------
# Schema helpers
# ---------------------------------------------------------------------------
SECTION_TITLES: dict[str, str] = {
    "1": "Section 1 — Claimant Identity",
    "2": "Section 2 — Contacts & Height/Weight",
    "3": "Section 3 — Medical Conditions",
    "4": "Section 4 — Work History",
    "5": "Section 5 — Education & Training",
    "6": "Section 6 — Job Detail",
    "7": "Section 7 — Medicines",
    "8": "Section 8 — Medical Treatment",
    "9": "Section 9 — Other Medical Records",
    "10": "Section 10 — Vocational Rehab",
    "11": "Section 11 — Remarks",
    "12": "Section 12 — Completer Signature",
}

FAILURE_CATEGORIES_POPULATED = [
    "-- select reason --",
    "Wrong value",
    "Hidden too much",
    "Didn't hide something private",
    "Other",
]

FAILURE_CATEGORIES_EMPTY = FAILURE_CATEGORIES_POPULATED + ["Missing"]

OVERALL_RATINGS = [
    "excellent",
    "usable with edits",
    "significant problems",
    "unusable",
]

ANONYMIZATION_JUDGMENTS = ["correct", "hid too much", "missed some PHI"]


# ---------------------------------------------------------------------------
# Pure correction-handling (unit-tested in test_ui_corrections_isolation.py)
# ---------------------------------------------------------------------------
def apply_correction(
    field_key: str,
    new_value: str,
    session_state: MutableMapping[str, Any],
) -> None:
    """Store a client edit in `field_corrections` only. NEVER touches merged/anonymized.

    PHI-containment property: corrections are feedback signal, not product.
    They stay in the UI session; exports (Phase 4) use the raw anonymized
    values from the pipeline. The unit test in
    `tests/test_ui_corrections_isolation.py` asserts this invariant.
    """
    corrections: dict[str, str] = session_state.setdefault("field_corrections", {})
    corrections[field_key] = new_value


def apply_flag(
    field_key: str,
    action: str,
    category: str | None,
    session_state: MutableMapping[str, Any],
) -> None:
    """Store a flag action in `field_flags` only. Also isolated from export paths."""
    flags: dict[str, dict[str, Any]] = session_state.setdefault("field_flags", {})
    if action == "unflagged":
        flags.pop(field_key, None)
        return
    flags[field_key] = {"action": action, "category": category}


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
def _group_fields_by_section(schema_fields: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for f in schema_fields:
        out.setdefault(f["section"], []).append(f)
    return out


def _is_populated(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str) and value.strip() == "":
        return False
    return True


def _run_metadata_strip() -> None:
    """Small muted text at top -- doc_hash + counts + duration. No filename."""
    doc_hash = st.session_state.get("doc_hash", "?")
    page_count = st.session_state.get("page_count", "?")

    merged: MergedDocument | None = st.session_state.get("merged")
    anon: AnonymizationResult | None = st.session_state.get("anonymized")
    progress_state = st.session_state.get("progress_state")

    populated = merged.populated_count if merged is not None else "?"
    total_fields = (
        merged.populated_count + merged.empty_count if merged is not None else "?"
    )
    duration_s = f"{progress_state.elapsed():.1f}s" if progress_state is not None else "?"
    anon_ms = (
        anon.total_duration_ms if isinstance(anon, AnonymizationResult) else "?"
    )

    st.caption(
        f"doc_hash=`{doc_hash}` · {page_count} pages · "
        f"{populated}/{total_fields} fields populated · "
        f"duration={duration_s} · anonymize={anon_ms} ms"
    )


def _render_field_row(
    schema_field: dict,
    anon_value: str,
    *,
    is_populated: bool,
    events: Any,
) -> None:
    """One field row -- label | text_input | flag checkbox (+ reason selectbox)."""
    key = schema_field["key"]
    label = schema_field.get("label", key)

    col_label, col_value, col_flag = st.columns([3, 5, 2])

    with col_label:
        st.markdown(f"**{label}**")
        st.caption(f"`{key}`")

    with col_value:
        widget_key = f"field_input::{key}"
        prior = st.session_state.get("field_corrections", {}).get(key, anon_value)
        new_val = st.text_input(
            "value",
            value=prior,
            key=widget_key,
            label_visibility="collapsed",
        )
        if new_val != anon_value:
            # Client edited -> record correction (but DO NOT touch merged/anon).
            apply_correction(key, new_val, st.session_state)
            # Telemetry: NO value content in payload.
            events.emit("field_action", field_key=key, action="edited")

    with col_flag:
        flag_key = f"flag_cb::{key}"
        flagged = st.checkbox("🚩", key=flag_key)

    if flagged:
        cats = (
            FAILURE_CATEGORIES_POPULATED if is_populated else FAILURE_CATEGORIES_EMPTY
        )
        sel_key = f"flag_cat::{key}"
        category = st.selectbox(
            f"Reason for flagging `{key}`",
            cats,
            key=sel_key,
        )
        if category == cats[0]:
            # Placeholder sentinel -- treat as "flagged, no category yet".
            apply_flag(key, "flagged", None, st.session_state)
        else:
            apply_flag(key, "flagged", category, st.session_state)
            events.emit(
                "field_action",
                field_key=key,
                action="flagged",
                failure_category=category,
            )
    else:
        apply_flag(key, "unflagged", None, st.session_state)


def _render_section(
    section_id: str,
    section_fields: list[dict],
    anon_fields: dict[str, str],
    events: Any,
) -> None:
    title = SECTION_TITLES.get(section_id, f"Section {section_id}")
    populated_fields = [
        sf for sf in section_fields if _is_populated(anon_fields.get(sf["key"]))
    ]
    empty_fields = [
        sf for sf in section_fields if not _is_populated(anon_fields.get(sf["key"]))
    ]

    default_expanded = len(populated_fields) > 0

    with st.expander(
        f"{title}  ({len(populated_fields)}/{len(section_fields)} populated)",
        expanded=default_expanded,
    ):
        show_empty_key = f"show_empty::{section_id}"
        show_empty = st.checkbox("Show empty fields", key=show_empty_key)

        # Populated fields first.
        for sf in populated_fields:
            _render_field_row(
                sf,
                str(anon_fields.get(sf["key"], "")),
                is_populated=True,
                events=events,
            )

        if show_empty:
            if populated_fields:
                st.divider()
            st.caption(f"{len(empty_fields)} empty fields in this section")
            for sf in empty_fields:
                _render_field_row(
                    sf,
                    str(anon_fields.get(sf["key"], "")),
                    is_populated=False,
                    events=events,
                )

        # Per-section anonymization judgment.
        st.divider()
        judgment_key = f"anon_judgment::{section_id}"
        # Use empty sentinel as "no judgment".
        judgment = st.radio(
            "Anonymization judgment for this section",
            ["no judgment"] + ANONYMIZATION_JUDGMENTS,
            index=0,
            horizontal=True,
            key=judgment_key,
        )
        sec_map: dict[int, str] = st.session_state.setdefault(
            "section_anonymization", {}
        )
        prior = sec_map.get(int(section_id))
        if judgment == "no judgment":
            sec_map.pop(int(section_id), None)
        else:
            sec_map[int(section_id)] = judgment
            if prior != judgment:
                events.emit(
                    "section_anonymization_judgment",
                    section=int(section_id),
                    judgment=judgment,
                )


def _render_overall(events: Any) -> None:
    st.subheader("Overall rating")
    rating_key = "overall_rating_widget"
    rating = st.radio(
        "How usable is this extraction overall?",
        ["-- not rated --"] + OVERALL_RATINGS,
        index=0,
        horizontal=True,
        key=rating_key,
    )
    prior = st.session_state.get("overall_rating")
    if rating == "-- not rated --":
        st.session_state["overall_rating"] = None
    else:
        st.session_state["overall_rating"] = rating
        if prior != rating:
            events.emit("overall_rating", rating=rating)


def _render_comment(events: Any) -> None:
    st.subheader("Optional comment")
    st.warning(
        "This text will be emailed to Dan. Do NOT include claimant names, SSNs, "
        "dates, or case-specific details. General notes only.",
        icon="⚠️",
    )

    def _on_change() -> None:
        val = st.session_state.get("comment_textarea", "")
        st.session_state["comment"] = val
        events.emit("comment_set", comment=val)

    st.text_area(
        "Comment (max 500 chars)",
        key="comment_textarea",
        max_chars=500,
        on_change=_on_change,
        value=st.session_state.get("comment", ""),
    )


def render() -> None:
    merged: MergedDocument | None = st.session_state.get("merged")
    anon: AnonymizationResult | None = st.session_state.get("anonymized")
    if merged is None or anon is None:
        st.error("No extraction results in session. Return to upload.")
        if st.button("Back to upload"):
            st.session_state["page"] = "upload"
            st.rerun()
        return

    from sub_rosa.pipeline.extract import SCHEMA_FIELDS

    st.title("Review extraction")
    _run_metadata_strip()

    events = st.session_state["events"]

    # Group by section, then render.
    by_section = _group_fields_by_section(SCHEMA_FIELDS)
    # Preserve numeric order, not lexical.
    for section_id in sorted(by_section.keys(), key=lambda s: int(s)):
        _render_section(section_id, by_section[section_id], anon.fields, events)

    st.divider()
    _render_overall(events)
    st.divider()
    _render_comment(events)
    st.divider()
    export_page.render()

    # Debug panel -- handy for Phase 3 gate verification.
    with st.expander("Debug: session state", expanded=False):
        st.write({
            "field_corrections": st.session_state.get("field_corrections", {}),
            "field_flags": st.session_state.get("field_flags", {}),
            "section_anonymization": st.session_state.get("section_anonymization", {}),
            "overall_rating": st.session_state.get("overall_rating"),
            "comment_len": len(st.session_state.get("comment", "")),
            "event_count": len(events),
        })
