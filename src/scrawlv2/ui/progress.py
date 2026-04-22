"""Page 2 -- Progress.

Runs the extraction pipeline in a background thread so Streamlit's main
thread is free to redraw the UI at ~2 Hz.

The worker thread writes into a `ProgressState` object (bridged from the
pipeline's `on_event` hook). The main thread polls `state.snapshot()` and
re-renders. When the worker finishes (stage="done" or "error") the loop
exits and we flip to the review page.
"""
from __future__ import annotations

import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import streamlit as st

from scrawlv2.pipeline.anonymize import anonymize_document
from scrawlv2.pipeline.extract import SCHEMA_FIELDS, extract_document
from scrawlv2.pipeline.ingest import render_pages
from scrawlv2.pipeline.merge import merge_extraction_results
from scrawlv2.telemetry.events import EventAccumulator
from scrawlv2.ui.progress_state import ProgressState, make_event_bridge


# ---------------------------------------------------------------------------
# Worker entry point
# ---------------------------------------------------------------------------
def _run_pipeline(
    pdf_bytes: bytes,
    state: ProgressState,
    events: EventAccumulator,
) -> None:
    """Worker-thread entry point.

    Writes pipeline results into `state.result_merged` / `state.result_anonymized`
    and flips `state.stage` to "done". On exception, sets stage="error" and
    `state.error`. Always sets `state.finished_at`.

    We intentionally do NOT touch `st.session_state` from this thread -- Streamlit
    session_state is bound to the main thread's ScriptRunContext. The main thread
    reads `state.snapshot()` at poll time and mirrors into session_state then.
    """
    bridge = make_event_bridge(state)

    def fanout(event_type: str, **payload: Any) -> None:
        """Fan events to both the telemetry accumulator and the progress bridge."""
        try:
            events.emit(event_type, **payload)
        except Exception:
            pass
        bridge(event_type, **payload)

    try:
        # The pipeline expects a PDF path on disk (ingest uses fitz.open(path)).
        with tempfile.NamedTemporaryFile(
            prefix="scrawlv2-ui-", suffix=".pdf", delete=False
        ) as tf:
            tf.write(pdf_bytes)
            tmp_path = Path(tf.name)

        pages = render_pages(tmp_path, on_event=fanout)
        results = extract_document(tmp_path, pages, on_event=fanout)
        merged = merge_extraction_results(results, SCHEMA_FIELDS, on_event=fanout)
        anon = anonymize_document(merged.fields, SCHEMA_FIELDS, on_event=fanout)

        state.update(
            stage="done",
            result_merged=merged,
            result_anonymized=anon,
            finished_at=time.time(),
        )
    except BaseException as exc:  # noqa: BLE001 -- surface to UI
        state.update(
            stage="error",
            error=exc,
            finished_at=time.time(),
        )


# ---------------------------------------------------------------------------
# Main-thread rendering helpers
# ---------------------------------------------------------------------------
def _format_elapsed(seconds: float) -> str:
    s = int(seconds)
    if s < 60:
        return f"{s}s"
    return f"{s // 60}m {s % 60:02d}s"


def _estimate_eta(snap: dict[str, Any], elapsed: float) -> str:
    """Very rough ETA. Demo 2 takes ~6 min end-to-end; we anchor off that."""
    stage = snap["stage"]
    if stage == "waiting":
        return "estimating..."
    if stage == "ingest":
        return "~6 min"
    if stage == "extract":
        sec = snap.get("current_section")
        total = snap.get("total_sections") or 12
        if sec and sec >= 1:
            frac = sec / total
            # Extract is ~90% of total runtime. Anchor 6 min full run.
            est_total = max(elapsed / max(frac * 0.9, 0.05), 60.0)
            remaining = max(0.0, est_total - elapsed)
            return f"~{_format_elapsed(remaining)}"
        return "~6 min"
    if stage == "anonymize":
        return "~30s"
    return "--"


def _stage_label(stage: str, snap: dict[str, Any]) -> str:
    if stage == "waiting":
        return "Waiting to start..."
    if stage == "ingest":
        return "Ingesting PDF (rasterizing pages)..."
    if stage == "extract":
        sec = snap.get("current_section")
        total = snap.get("total_sections") or 12
        if sec:
            return f"Extracting Section {sec} of {total}..."
        return "Extracting fields..."
    if stage == "anonymize":
        return "Anonymizing (Presidio)..."
    if stage == "done":
        return "Done."
    if stage == "error":
        return "Error."
    return stage


def _stage_fraction(snap: dict[str, Any]) -> float:
    """Rough progress fraction for the progress bar."""
    stage = snap["stage"]
    if stage in ("waiting",):
        return 0.0
    if stage == "ingest":
        return 0.05
    if stage == "extract":
        sec = snap.get("current_section") or 0
        total = snap.get("total_sections") or 12
        # extract occupies 0.05 .. 0.92
        return 0.05 + 0.87 * (sec / max(total, 1))
    if stage == "anonymize":
        return 0.95
    if stage in ("done", "error"):
        return 1.0
    return 0.0


# ---------------------------------------------------------------------------
# Page entry point
# ---------------------------------------------------------------------------
def render() -> None:
    st.title("scrawlv2 — running extraction")

    pdf_bytes = st.session_state.get("uploaded_file")
    if pdf_bytes is None:
        st.error("No uploaded file in session. Return to upload.")
        if st.button("Back to upload"):
            st.session_state["page"] = "upload"
            st.rerun()
        return

    # One-time thread launch. Guarded so Streamlit reruns don't spawn dupes.
    if "progress_state" not in st.session_state:
        state = ProgressState()
        st.session_state["progress_state"] = state
        st.session_state["events"] = EventAccumulator()
        thread = threading.Thread(
            target=_run_pipeline,
            args=(pdf_bytes, state, st.session_state["events"]),
            daemon=True,
            name="scrawlv2-pipeline",
        )
        st.session_state["pipeline_thread"] = thread
        thread.start()

    state: ProgressState = st.session_state["progress_state"]

    # Poll loop -- redraw ~2 Hz until the worker flips stage to done/error.
    status_box = st.empty()
    bar_box = st.empty()
    meta_box = st.empty()

    # Polling with a bounded loop; each iteration re-renders into the empty slots.
    # We exit the loop as soon as stage is done/error, then let Streamlit's natural
    # flow continue to route to the review page.
    poll_interval = 0.5
    max_iters = 60 * 60 * 2  # cap at ~1 hour as a safety rail
    for _ in range(max_iters):
        snap = state.snapshot()
        elapsed = state.elapsed()
        frac = _stage_fraction(snap)

        status_box.markdown(f"**Stage:** {_stage_label(snap['stage'], snap)}")
        bar_box.progress(min(max(frac, 0.0), 1.0))
        meta_box.caption(
            f"Elapsed: {_format_elapsed(elapsed)}  ·  ETA: {_estimate_eta(snap, elapsed)}"
        )

        if snap["stage"] in ("done", "error"):
            break
        time.sleep(poll_interval)

    final = state.snapshot()
    if final["stage"] == "error":
        exc = final["error"]
        st.error(f"Pipeline error: {type(exc).__name__}: {exc}")
        if st.button("Start over"):
            for k in (
                "progress_state",
                "pipeline_thread",
                "extraction_complete",
                "merged",
                "anonymized",
                "uploaded_file",
                "uploaded_filename",
                "doc_hash",
            ):
                st.session_state.pop(k, None)
            st.session_state["page"] = "upload"
            st.rerun()
        return

    # Done -- stash results in session_state (main-thread-owned) and route.
    st.session_state["merged"] = final["result_merged"]
    st.session_state["anonymized"] = final["result_anonymized"]
    st.session_state["extraction_complete"] = True
    st.session_state["page"] = "review"
    st.rerun()
