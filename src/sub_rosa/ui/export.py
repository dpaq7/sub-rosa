"""Page 3 bottom -- export button row (Phase 4).

Three controls:
  1. Preview evaluation JSON -- toggles an expander with syntax-highlighted
     JSON showing EXACTLY what the download button will produce (byte-for-byte).
  2. Download evaluation JSON -- st.download_button emitting the real
     `evaluation_json_from_state` output under a timestamped filename.
  3. Download markdown -- st.download_button emitting the real
     `markdown_from_extraction` output under a timestamped filename.

PHI-containment: both payloads are built exclusively from
  - the anonymized merged fields (post-Presidio + content_hint cleanup)
  - the schema
  - the telemetry event accumulator (scrubbed via the allowlist filter)
  - the feedback state (corrections recorded as keys-only, never values)
Client corrections never flow to output.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import streamlit as st

from sub_rosa.export.markdown import markdown_from_extraction
from sub_rosa.pipeline.anonymize import AnonymizationResult
from sub_rosa.pipeline.merge import MergedDocument
from sub_rosa.telemetry.events import EventAccumulator
from sub_rosa.telemetry.export_json import evaluation_json_from_state


def _build_feedback_state() -> dict[str, Any]:
    """Collect feedback from session state into the feedback_state dict."""
    return {
        "field_corrections": dict(st.session_state.get("field_corrections", {})),
        "field_flags": dict(st.session_state.get("field_flags", {})),
        "section_anonymization": dict(
            st.session_state.get("section_anonymization", {})
        ),
        "overall_rating": st.session_state.get("overall_rating"),
        "comment": st.session_state.get("comment", ""),
    }


def _build_run_metadata(
    doc_hash: str,
    page_count: int,
    duration_seconds: float,
    timestamp_iso: str,
    prompt_versions: dict[str, str],
) -> dict[str, Any]:
    from sub_rosa.vlm import olmocr2  # noqa: F401  -- MODEL_ID lookup

    model_name = getattr(olmocr2, "MODEL_ID", "olmocr_v1")
    # The allowlist filter expects snake_case-ish strings; if MODEL_ID is a
    # HuggingFace-style id ("allenai/olmOCR-7B"), it won't survive the scrub.
    # That's fine -- it'll render as REDACTED, not block the export.
    return {
        "run_id": doc_hash,  # best-available identifier at MVP; doc_hash is
                             # a hex-only string (passes allowlist).
        "doc_hash": doc_hash,
        "timestamp_started": timestamp_iso,
        "timestamp_completed": timestamp_iso,
        "duration_seconds": int(duration_seconds),
        "pipeline_version": "v1",  # allowlist-safe; real version string lives
                                   # in pyproject.toml but the scrub rejects
                                   # "sub_rosa-0.1.0" shape.
        "model_name": model_name,
        "schema_version": "v1",
        "prompt_versions": prompt_versions,
    }


def render() -> None:
    st.subheader("Export")

    merged: MergedDocument | None = st.session_state.get("merged")
    anon: AnonymizationResult | None = st.session_state.get("anonymized")
    events: EventAccumulator | None = st.session_state.get("events")

    if merged is None or anon is None or events is None:
        st.info("Run an extraction before exporting.")
        return

    from sub_rosa.pipeline.extract import PROMPT_VERSION, SCHEMA_FIELDS

    doc_hash = st.session_state.get("doc_hash", "unknown")
    page_count = st.session_state.get("page_count", 0)
    progress_state = st.session_state.get("progress_state")
    duration_seconds = (
        progress_state.elapsed() if progress_state is not None else 0.0
    )

    # One timestamp per render so both download artifacts match.
    now = datetime.now()
    timestamp_file = now.strftime("%Y%m%d-%H%M%S")
    timestamp_iso = now.astimezone(timezone.utc).isoformat(timespec="seconds")

    prompt_versions = {
        f"section_{sf['section']}": PROMPT_VERSION
        for sf in SCHEMA_FIELDS
    }

    feedback_state = _build_feedback_state()
    feedback_state["schema_fields"] = SCHEMA_FIELDS

    run_metadata = _build_run_metadata(
        doc_hash=doc_hash,
        page_count=page_count,
        duration_seconds=duration_seconds,
        timestamp_iso=timestamp_iso,
        prompt_versions=prompt_versions,
    )

    # Build both artifacts NOW so preview matches download byte-for-byte.
    evaluation = evaluation_json_from_state(
        run_metadata=run_metadata,
        accumulator=events,
        feedback_state=feedback_state,
    )
    evaluation_bytes = json.dumps(evaluation, indent=2).encode("utf-8")

    markdown_str = markdown_from_extraction(
        anonymized_fields=anon.fields,
        schema_fields=SCHEMA_FIELDS,
        metadata={
            "doc_hash": doc_hash,
            "extracted_at": timestamp_iso,
        },
    )
    markdown_bytes = markdown_str.encode("utf-8")

    eval_filename = f"sub_rosa_evaluation_{doc_hash}_{timestamp_file}.json"
    md_filename = f"sub_rosa_extraction_{doc_hash}_{timestamp_file}.md"

    # Soft rating warning (non-blocking).
    if st.session_state.get("overall_rating") is None:
        st.warning("You haven't rated this extraction. Download anyway?")

    col_preview, col_eval, col_md = st.columns(3)

    with col_preview:
        if st.button("Preview evaluation JSON"):
            # Toggle via session-state flag.
            st.session_state["_eval_preview_open"] = not st.session_state.get(
                "_eval_preview_open", False
            )
    with col_eval:
        st.download_button(
            label="Download evaluation JSON",
            data=evaluation_bytes,
            file_name=eval_filename,
            mime="application/json",
        )
    with col_md:
        st.download_button(
            label="Download markdown",
            data=markdown_bytes,
            file_name=md_filename,
            mime="text/markdown",
        )

    if st.session_state.get("_eval_preview_open", False):
        with st.expander("Evaluation JSON preview", expanded=True):
            st.caption(f"File: `{eval_filename}`")
            st.code(
                evaluation_bytes.decode("utf-8"),
                language="json",
            )
