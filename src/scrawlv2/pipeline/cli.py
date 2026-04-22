"""CLI harness for the scrawlv2 extraction pipeline.

Usage:
    uv run python -m scrawlv2.pipeline <pdf_path>

Emits the merged field map to stdout as JSON, and a per-section timing
summary plus total duration / peak RSS / validation errors to stderr.
"""
from __future__ import annotations

import json
import resource
import sys
import time
from collections import defaultdict
from pathlib import Path

from scrawlv2.pipeline.extract import SCHEMA_FIELDS, extract_document
from scrawlv2.pipeline.ingest import render_pages
from scrawlv2.pipeline.merge import merge_extraction_results


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 1:
        print("usage: python -m scrawlv2.pipeline <pdf_path>", file=sys.stderr)
        return 2

    pdf_path = Path(argv[0]).expanduser().resolve()
    if not pdf_path.exists():
        print(f"error: PDF not found: {pdf_path}", file=sys.stderr)
        return 1

    t_start = time.time()
    print(f"[ingest] rendering {pdf_path.name}...", file=sys.stderr)
    pages = render_pages(pdf_path)
    print(f"[ingest] {len(pages)} pages rendered", file=sys.stderr)

    print("[extract] running per-section extraction...", file=sys.stderr)
    results = extract_document(pdf_path, pages, on_event=None)

    print("[merge] merging extraction results...", file=sys.stderr)
    merged = merge_extraction_results(results, SCHEMA_FIELDS)

    total_sec = time.time() - t_start
    peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 / 1024

    # Per-section timing.
    per_section_ms: dict[str, int] = defaultdict(int)
    per_section_calls: dict[str, int] = defaultdict(int)
    validation_errors_by_section: dict[str, list[str]] = defaultdict(list)
    for r in results:
        per_section_ms[r.section] += r.duration_ms
        per_section_calls[r.section] += 1
        for err in r.validation_errors:
            validation_errors_by_section[r.section].append(err)

    print("", file=sys.stderr)
    print("=== Summary ===", file=sys.stderr)
    print(f"total duration: {total_sec:.1f}s", file=sys.stderr)
    print(f"peak RSS: {peak_mb:.0f} MB", file=sys.stderr)
    print(
        f"populated: {merged.populated_count}/{len(SCHEMA_FIELDS)}  "
        f"empty: {merged.empty_count}  conflicts: {len(merged.conflicts)}",
        file=sys.stderr,
    )
    print("", file=sys.stderr)
    print("Per-section timing:", file=sys.stderr)
    print(f"  {'section':>8}  {'calls':>6}  {'total_s':>8}  {'avg_s':>7}  errors", file=sys.stderr)
    for section in sorted(per_section_ms.keys(), key=lambda s: int(s)):
        calls = per_section_calls[section]
        total_s = per_section_ms[section] / 1000.0
        avg_s = total_s / max(calls, 1)
        errs = validation_errors_by_section[section]
        if errs:
            err_str = ", ".join(errs[:5]) + (f" (+{len(errs) - 5} more)" if len(errs) > 5 else "")
        else:
            err_str = "-"
        print(f"  {section:>8}  {calls:>6}  {total_s:>8.1f}  {avg_s:>7.1f}  {err_str}", file=sys.stderr)

    # JSON output to stdout.
    sys.stdout.write(json.dumps(merged.fields, indent=2))
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
