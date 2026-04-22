"""Telemetry subsystem for scrawlv2.

Carries per-stage events (ingest, extract, merge, anonymize) via a pluggable
`on_event` callback. The `EventAccumulator` is the canonical in-memory sink;
export layers (see `export_json.py`) serialize accumulators for evaluation
output with PHI-safety guarantees.
"""
from scrawlv2.telemetry.events import EventAccumulator, TelemetryEvent

__all__ = ["EventAccumulator", "TelemetryEvent"]
