"""Page 1 -- Upload.

Single PDF uploader. On upload we show filename + page count (fast PyMuPDF
metadata read -- no rasterization). A "Run extraction" button stashes the
bytes into session state and flips the page to `progress`.
"""
from __future__ import annotations

import hashlib
import io

import fitz
import streamlit as st


def _page_count(pdf_bytes: bytes) -> int:
    """Return PyMuPDF page count without rendering."""
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        return doc.page_count


def render() -> None:
    st.title("Sub Rosa — SSA-3368-BK extraction")
    st.caption(
        "Upload a scanned SSA-3368-BK Adult Disability Report (PDF). "
        "The pipeline rasterizes every page, extracts 256 fields via mlx-vlm, "
        "and anonymizes per HIPAA Safe Harbor before you review."
    )

    uploaded = st.file_uploader(
        "PDF file",
        type=["pdf"],
        accept_multiple_files=False,
        help="Single-PDF upload. Phase 3 MVP does not support batch.",
    )

    if uploaded is None:
        return

    pdf_bytes = uploaded.getvalue()
    try:
        page_count = _page_count(pdf_bytes)
    except Exception as exc:  # noqa: BLE001 -- surface to UI
        st.error(f"Could not read PDF: {exc}")
        return

    doc_hash = hashlib.sha256(pdf_bytes).hexdigest()[:12]

    st.success(f"Loaded **{uploaded.name}** — {page_count} pages")
    st.caption(f"doc_hash = `{doc_hash}`")

    if st.button("Run extraction", type="primary"):
        st.session_state["uploaded_file"] = pdf_bytes
        st.session_state["uploaded_filename"] = uploaded.name
        st.session_state["doc_hash"] = doc_hash
        st.session_state["page_count"] = page_count
        # Clear any prior run's state.
        for k in (
            "progress_state",
            "pipeline_thread",
            "extraction_complete",
            "merged",
            "anonymized",
            "field_corrections",
            "field_flags",
            "section_anonymization",
            "overall_rating",
            "comment",
        ):
            st.session_state.pop(k, None)
        st.session_state["page"] = "progress"
        st.rerun()
