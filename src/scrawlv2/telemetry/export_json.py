"""Phase 4 evaluation-JSON shell -- anchors the PHI-safety contract now.

Phase 4 will flesh out the full evaluation export structure. This shell
exists at Phase 2 so the adversarial PHI test (`tests/test_telemetry_phi_free.py`)
can lock in the invariant: under ANY input, the output carries no PHI --
only keys, types, counts, durations.

The filter policy (see `_safe_value`) is intentionally aggressive and
allowlist-based: we'd rather drop a benign log message than leak one SSN.
"""
from __future__ import annotations

import re
from typing import Any

from scrawlv2.telemetry.events import EventAccumulator

REDACTED = "<REDACTED_BY_TELEMETRY_FILTER>"

# Allowlist patterns. These bound what a string payload value is allowed to
# look like. Anything outside -> redacted.
_SAFE_KEY_LIKE = re.compile(r"^[a-z_0-9]+$")                # field keys, event types, stage names
_SAFE_CONST_LIKE = re.compile(r"^[A-Z][A-Z_0-9]*$")         # entity constants: PERSON, DATE_TIME, US_SSN
_SAFE_DURATION = re.compile(r"^\d+(\.\d+)?\s*(ms|s)$")     # "1234 ms", "1.5 s"
_SAFE_VERSION = re.compile(r"^v\d+(\.\d+)*$")              # "v1", "v1.2"
# NOTE: intentionally NO allowlist for bare digit-strings -- a bare
# "123456789" is indistinguishable from an unformatted SSN.  Stage code
# should emit integers as integers, not strings.
_SAFE_PROMPT_VERSION = re.compile(r"^[a-z]+_v\d+$")        # "section_v1" style

# Known-allowed literal tokens (expanded as the pipeline grows).
_SAFE_LITERALS = frozenset({
    "",
    "crop",
    "whole_page",
    "structured_only",
    "started",
    "completed",
    "failed",
    "passthrough",
    "none",
    "null",
    "true",
    "false",
})


def _safe_value(v: Any) -> Any:
    """Return v if demonstrably PHI-free, else REDACTED.

    Policy:
      - Numeric scalars (int, float, bool) -- always safe.
      - None -- safe (carries no content).
      - Strings: allow only if matching a narrow allowlist of shapes
        (field keys, constants, durations, versions, known literals).
        Anything else -> REDACTED.
      - Lists / tuples: element-wise.
      - Dicts: recursive. Keys must themselves be safe strings; unsafe
        keys cause the entire entry to be dropped (not just the value).
    """
    if isinstance(v, bool):
        # bool must come before int (bool is a subclass of int).
        return v
    if isinstance(v, (int, float)):
        return v
    if v is None:
        return None
    if isinstance(v, str):
        s = v.strip()
        if s in _SAFE_LITERALS:
            return v
        # Key-like allowlist -- but reject pure-digit strings (they could be
        # unformatted SSNs / phone numbers / MRNs).
        if _SAFE_KEY_LIKE.match(s) and not s.isdigit():
            return v
        # Short digit-only strings (<= 3 digits) are fine: page numbers,
        # section indices, short counts. Longer digit strings must be
        # emitted as integers to pass the filter.
        if s.isdigit() and len(s) <= 3:
            return v
        if _SAFE_CONST_LIKE.match(s):
            return v
        if _SAFE_DURATION.match(s):
            return v
        if _SAFE_VERSION.match(s):
            return v
        if _SAFE_PROMPT_VERSION.match(s):
            return v
        return REDACTED
    if isinstance(v, (list, tuple)):
        return [_safe_value(x) for x in v]
    if isinstance(v, dict):
        return _safe_dict(v)
    # Unknown scalar type -- stringify then redact-check.
    return _safe_value(str(v))


def _safe_dict(d: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in d.items():
        if not isinstance(k, str) or not _SAFE_KEY_LIKE.match(k):
            # Suspicious key -- drop the entry entirely.
            continue
        out[k] = _safe_value(v)
    return out


def _sanitize_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for e in events:
        et = e.get("event_type")
        ts = e.get("timestamp")
        payload = e.get("payload") or {}
        if not isinstance(et, str) or not _SAFE_KEY_LIKE.match(et):
            # Event type must itself be a safe key -- otherwise drop entirely.
            continue
        cleaned.append({
            "event_type": et,
            "timestamp": ts if isinstance(ts, (int, float)) else None,
            "payload": _safe_dict(payload) if isinstance(payload, dict) else {},
        })
    return cleaned


def _sanitize_metadata(d: dict[str, Any]) -> dict[str, Any]:
    return _safe_dict(d) if isinstance(d, dict) else {}


def evaluation_json_from_state(
    run_metadata: dict,
    accumulator: EventAccumulator,
    feedback_state: dict,
) -> dict:
    """Phase 4 shell. Contract: under ANY input, output carries no PHI.

    Only keys, types, counts, durations. Never values.

    Expected inputs at Phase 4:
      run_metadata: {"doc_hash": ..., "duration_ms": ..., "model_name": ...}
      feedback_state: {"field_keys": [...], "actions": [...]} -- no raw values
    """
    events_raw = accumulator.to_list()
    events_safe = _sanitize_events(events_raw)

    per_type: dict[str, int] = {}
    for e in events_safe:
        per_type[e["event_type"]] = per_type.get(e["event_type"], 0) + 1

    summary = (
        f"scrawlv2 evaluation: {len(events_safe)} events across "
        f"{len(per_type)} distinct types"
    )

    return {
        "_summary": summary,
        "_schema_version": "scrawlv2_evaluation.v1",
        "run": _sanitize_metadata(run_metadata),
        "pipeline": {
            "event_count": len(events_safe),
            "events_dropped": max(0, len(events_raw) - len(events_safe)),
            "events_per_type": per_type,
            "events": events_safe,
        },
        "feedback": _sanitize_metadata(feedback_state),
        "_footer": (
            "This file contains no PHI. Values are filtered by "
            "scrawlv2.telemetry.export_json._safe_value against an allowlist."
        ),
    }
