"""In-memory telemetry event accumulator.

Stage code emits events via a plain callable (`on_event(event_type, **payload)`)
so tests can inject trivial stubs and production can route to this accumulator.
The CLI dumps the accumulator to `out/demo2_events.json` at end-of-run.

Intentionally dependency-free (stdlib only). PHI filtering lives in
`scrawlv2.telemetry.export_json`, not here -- keeping `emit` cheap means stage
code need not sanitize at call sites.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any
import time


@dataclass
class TelemetryEvent:
    event_type: str
    timestamp: float
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class EventAccumulator:
    events: list[TelemetryEvent] = field(default_factory=list)

    def emit(self, event_type: str, **payload: Any) -> None:
        """Append an event. Never raises -- telemetry must not break stages."""
        self.events.append(
            TelemetryEvent(
                event_type=event_type,
                timestamp=time.time(),
                payload=payload,
            )
        )

    def events_of(self, event_type: str) -> list[TelemetryEvent]:
        return [e for e in self.events if e.event_type == event_type]

    def to_list(self) -> list[dict[str, Any]]:
        return [asdict(e) for e in self.events]

    def __len__(self) -> int:
        return len(self.events)
