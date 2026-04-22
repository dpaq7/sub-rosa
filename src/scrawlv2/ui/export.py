"""Page 3 bottom -- export button row.

Phase 3 scope: buttons are non-functional placeholders. Clicking shows an
info message pointing at Phase 4.
"""
from __future__ import annotations

import streamlit as st


_PLACEHOLDER = (
    "Phase 4 will implement this. Phase 3 scope is UI + controls; exports arrive "
    "with Phase 4."
)


def render() -> None:
    st.subheader("Export")
    col_preview, col_eval, col_md = st.columns(3)

    with col_preview:
        if st.button("Preview evaluation JSON"):
            st.info(_PLACEHOLDER)
    with col_eval:
        if st.button("Download evaluation JSON"):
            st.info(_PLACEHOLDER)
    with col_md:
        if st.button("Download markdown"):
            st.info(_PLACEHOLDER)
