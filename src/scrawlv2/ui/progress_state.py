"""Shared progress state between the pipeline worker thread and Streamlit main loop.

The pipeline's stages already take an `on_event: Callable | None` hook. We bridge
those hooks into `ProgressState.update(...)`. The Streamlit main thread polls
`snapshot()` every ~500 ms and redraws.

Intentionally stdlib-only. The dataclass contains a `Lock` to serialize the
writer thread and the reader thread.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from threading import Lock
from typing import Any


@dataclass
class ProgressState:
    """Shared progress state between pipeline worker thread and Streamlit main loop."""

    stage: str = "waiting"                      # "ingest" | "extract" | "anonymize" | "done" | "error"
    current_section: int | None = None          # 1-12 during extract stage
    total_sections: int = 12
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    error: BaseException | None = None
    result_merged: Any = None                   # MergedDocument when merge completes
    result_anonymized: Any = None               # AnonymizationResult when anonymize completes
    page_count: int | None = None               # set on ingest_completed
    _lock: Lock = field(default_factory=Lock)

    def update(self, **kwargs: Any) -> None:
        with self._lock:
            for k, v in kwargs.items():
                setattr(self, k, v)

    def snapshot(self) -> dict[str, Any]:
        """Return a dict copy of scalar state for UI rendering.

        Excludes the lock. Safe to call from the Streamlit thread.
        """
        with self._lock:
            return {
                "stage": self.stage,
                "current_section": self.current_section,
                "total_sections": self.total_sections,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "error": self.error,
                "result_merged": self.result_merged,
                "result_anonymized": self.result_anonymized,
                "page_count": self.page_count,
            }

    def elapsed(self) -> float:
        end = self.finished_at if self.finished_at is not None else time.time()
        return max(0.0, end - self.started_at)


def make_event_bridge(state: ProgressState):
    """Return an `on_event(event_type, **payload)` callable that updates `state`.

    Maps pipeline events -> ProgressState fields per the Phase 3 spec:
      - ingest_started           -> stage="ingest"
      - ingest_completed         -> page_count=<n>
      - extract_stage_started    -> stage="extract"
      - section_extract_started  -> current_section=int(payload["section"])
      - anonymize_started        -> stage="anonymize"

    Unknown events are ignored. Exceptions are swallowed -- telemetry must not
    break the pipeline.
    """

    def on_event(event_type: str, **payload: Any) -> None:
        try:
            if event_type == "ingest_started":
                state.update(stage="ingest")
            elif event_type == "ingest_completed":
                pc = payload.get("page_count")
                if pc is not None:
                    state.update(page_count=pc)
            elif event_type == "extract_stage_started":
                state.update(stage="extract")
            elif event_type == "section_extract_started":
                sec = payload.get("section")
                if sec is not None:
                    try:
                        state.update(current_section=int(sec))
                    except (TypeError, ValueError):
                        pass
            elif event_type == "anonymize_started":
                state.update(stage="anonymize")
        except Exception:
            # Bridge must never raise.
            pass

    return on_event
