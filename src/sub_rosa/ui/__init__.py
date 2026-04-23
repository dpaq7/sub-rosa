"""Streamlit UI surface for Sub Rosa (Phase 3).

Three-page flow (upload -> progress -> review). `app.py` is the entry point
and routes via `st.session_state["page"]`. Each page module exposes `render()`.
"""
