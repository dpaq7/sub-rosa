"""CLI harness package: ingest -> extract -> merge -> JSON stdout + stderr summary.

Usage:
    uv run python -m sub_rosa.pipeline <pdf_path>
"""
from sub_rosa.pipeline.cli import main

__all__ = ["main"]
