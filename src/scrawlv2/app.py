"""Streamlit entry point for scrawlv2 (Phase 3).

Launch via:

    uv run streamlit run src/scrawlv2/app.py

Three-page flow routed by `st.session_state["page"]`:
  upload   -> progress -> review

Session state keys (normalized across modules):
  page                    str: "upload" | "progress" | "review"
  uploaded_file           bytes: PDF file content
  uploaded_filename       str: original filename (display-only, NOT exported)
  doc_hash                str: 12-char sha256 prefix of pdf bytes
  page_count              int: from PyMuPDF
  events                  EventAccumulator
  progress_state          ProgressState
  pipeline_thread         threading.Thread
  extraction_complete     bool
  merged                  MergedDocument
  anonymized              AnonymizationResult
  field_corrections       dict[str, str]  (UI-only; NEVER exported)
  field_flags             dict[str, dict]
  section_anonymization   dict[int, str]
  overall_rating          str | None
  comment                 str
"""
from __future__ import annotations

import streamlit as st

from scrawlv2.telemetry.events import EventAccumulator
from scrawlv2.ui import progress, review, upload


def main() -> None:
    st.set_page_config(page_title="scrawlv2", layout="wide")

    # Session-state init (idempotent across reruns).
    if "page" not in st.session_state:
        st.session_state["page"] = "upload"
    if "events" not in st.session_state:
        st.session_state["events"] = EventAccumulator()

    page = st.session_state["page"]
    if page == "upload":
        upload.render()
    elif page == "progress":
        progress.render()
    elif page == "review":
        review.render()
    else:
        st.error(f"Unknown page: {page}")


if __name__ == "__main__":
    main()
