"""Render a PDF to one PIL.Image per page at ~1288 px longest side."""
from __future__ import annotations

from pathlib import Path

import fitz
from PIL import Image


def render_pages(pdf_path: Path, longest_side_px: int = 1288) -> list[Image.Image]:
    """Rasterize every page to PIL RGB at ~longest_side_px longest side.

    Returns images in document order. Caller tracks 1-indexed page numbers
    externally; list index here is 0-indexed.
    """
    pdf_path = Path(pdf_path)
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
    return pages
