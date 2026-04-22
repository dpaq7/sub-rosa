"""Render a PDF to one PIL.Image per page at ~1288 px longest side."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

import fitz
from PIL import Image


def _emit(on_event: Callable | None, event_type: str, **payload: Any) -> None:
    if on_event is None:
        return
    try:
        on_event(event_type, **payload)
    except Exception:
        # Telemetry must never break ingest.
        pass


def render_pages(
    pdf_path: Path,
    longest_side_px: int = 1288,
    on_event: Callable | None = None,
) -> list[Image.Image]:
    """Rasterize every page to PIL RGB at ~longest_side_px longest side.

    Returns images in document order. Caller tracks 1-indexed page numbers
    externally; list index here is 0-indexed.
    """
    pdf_path = Path(pdf_path)
    _emit(on_event, "ingest_started", longest_side_px=longest_side_px)

    t0 = time.time()
    pages: list[Image.Image] = []
    doc = fitz.open(pdf_path)
    try:
        for page in doc:
            rect = page.rect
            scale = longest_side_px / max(rect.width, rect.height)
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            pages.append(img)
    finally:
        doc.close()

    _emit(
        on_event,
        "ingest_completed",
        page_count=len(pages),
        duration_ms=int((time.time() - t0) * 1000),
    )
    return pages
