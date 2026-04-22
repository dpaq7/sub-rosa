"""CLI harness package: ingest -> extract -> merge -> JSON stdout + stderr summary.

Usage:
    uv run python -m scrawlv2.pipeline <pdf_path>
"""
from scrawlv2.pipeline.cli import main

__all__ = ["main"]
