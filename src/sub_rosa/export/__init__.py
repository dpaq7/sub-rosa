"""Phase 4 export package -- deterministic renderers for download artifacts.

Both markdown and evaluation-JSON exports are pure functions with strict
PHI-containment contracts:

  - `markdown_from_extraction` is schema-driven: adversarial extra keys
    in the input dict that are NOT in `schema_fields` cannot escape to
    output. (Tested in `tests/test_markdown_phi_free.py`.)
  - `evaluation_json_from_state` scrubs every event payload value through
    an allowlist filter (`sub_rosa.telemetry.export_json._safe_value`),
    and NEVER reads extracted/corrected field values. (Tested in
    `tests/test_telemetry_phi_free.py` + `test_evaluation_json_phi_free.py`.)

Client corrections live only in session state; they do NOT flow to either
export. This is a PHI-containment invariant.
"""
from sub_rosa.export.markdown import markdown_from_extraction

__all__ = ["markdown_from_extraction"]
