"""CLI harness for the sub_rosa extraction pipeline (Phase 2).

Chains all four stages: ingest -> extract -> merge -> anonymize.
Emits the anonymized field map to stdout as JSON, and a per-section timing
summary plus total duration / peak RSS / validation errors to stderr.

Also writes:
  - out/demo2_anonymized.json  (final, PHI-redacted field map)
  - out/demo2_events.json      (telemetry event log)
  - out/demo2_merged.json      (pre-anonymization merge, preserved for Phase 4
    comparisons; gitignored like the rest of out/)
Both under `out/` which is gitignored.
"""
from __future__ import annotations

import json
import resource
import sys
import time
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

from datetime import datetime, timezone

from sub_rosa.export.markdown import markdown_from_extraction
from sub_rosa.pipeline.anonymize import anonymize_document
from sub_rosa.pipeline.extract import PROMPT_VERSION, SCHEMA_FIELDS, extract_document
from sub_rosa.pipeline.ingest import render_pages
from sub_rosa.pipeline.merge import merge_extraction_results
from sub_rosa.telemetry import EventAccumulator
from sub_rosa.telemetry.export_json import evaluation_json_from_state


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]

    # Optional flag: --debug-raw-output dumps pre-validation raw VLM output to
    # out/debug_raw/section_{N}_page_{P}_subcall_{i}.txt for diagnostics.
    # Optional flag: --debug-anonymize writes a per-field Presidio diagnostic
    # JSON (PHI-safe patterns, not raw values) to out/debug_anonymize/
    # field_details.json. Permanent instrumentation; off by default.
    debug_raw = False
    debug_anon = False
    positional: list[str] = []
    for a in argv:
        if a == "--debug-raw-output":
            debug_raw = True
        elif a == "--debug-anonymize":
            debug_anon = True
        else:
            positional.append(a)

    if len(positional) != 1:
        print(
            "usage: python -m sub_rosa.pipeline "
            "[--debug-raw-output] [--debug-anonymize] <pdf_path>",
            file=sys.stderr,
        )
        return 2

    pdf_path = Path(positional[0]).expanduser().resolve()
    if not pdf_path.exists():
        print(f"error: PDF not found: {pdf_path}", file=sys.stderr)
        return 1

    out_dir = Path("out")
    out_dir.mkdir(exist_ok=True)

    debug_raw_dir = out_dir / "debug_raw" if debug_raw else None
    if debug_raw_dir is not None:
        debug_raw_dir.mkdir(parents=True, exist_ok=True)
        print(f"[debug] raw VLM output will be dumped to {debug_raw_dir}/", file=sys.stderr)

    debug_anon_dir = out_dir / "debug_anonymize" if debug_anon else None
    if debug_anon_dir is not None:
        debug_anon_dir.mkdir(parents=True, exist_ok=True)
        print(
            f"[debug] Presidio per-field diagnostic will be written to "
            f"{debug_anon_dir}/field_details.json",
            file=sys.stderr,
        )

    acc = EventAccumulator()
    t_start = time.time()

    # ---- Stage 1: ingest ----
    print(f"[ingest] rendering {pdf_path.name}...", file=sys.stderr)
    pages = render_pages(pdf_path, on_event=acc.emit)
    print(f"[ingest] {len(pages)} pages rendered", file=sys.stderr)

    # ---- Stage 2: extract ----
    print("[extract] running per-section extraction...", file=sys.stderr)
    results = extract_document(
        pdf_path, pages, on_event=acc.emit, debug_raw_dir=debug_raw_dir
    )

    # ---- Stage 3: merge ----
    print("[merge] merging extraction results...", file=sys.stderr)
    merged = merge_extraction_results(results, SCHEMA_FIELDS, on_event=acc.emit)

    # Preserve pre-anon merge for comparison.
    (out_dir / "demo2_merged.json").write_text(
        json.dumps(merged.fields, indent=2)
    )

    # ---- Stage 4: anonymize ----
    print("[anonymize] running Presidio per-field anonymization...", file=sys.stderr)
    anon = anonymize_document(
        merged.fields,
        SCHEMA_FIELDS,
        on_event=acc.emit,
        debug_anonymize_dir=debug_anon_dir,
    )

    (out_dir / "demo2_anonymized.json").write_text(
        json.dumps(anon.fields, indent=2)
    )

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
    print(
        f"anonymization: {anon.total_duration_ms} ms, "
        f"per-entity: {dict(sorted(anon.per_entity_counts.items()))}",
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

    # ---- Telemetry event log + evaluation export (Phase 4) ----
    (out_dir / "demo2_events.json").write_text(
        json.dumps(acc.to_list(), indent=2, default=str)
    )

    # doc_hash: SHA256-prefix of the PDF bytes, matching the UI convention.
    import hashlib
    doc_hash = hashlib.sha256(pdf_path.read_bytes()).hexdigest()[:12]
    now = datetime.now(timezone.utc)
    timestamp_iso = now.isoformat(timespec="seconds")

    prompt_versions = {
        f"section_{sf['section']}": PROMPT_VERSION for sf in SCHEMA_FIELDS
    }
    run_metadata = {
        "run_id": doc_hash,
        "doc_hash": doc_hash,
        "timestamp_started": timestamp_iso,
        "timestamp_completed": timestamp_iso,
        "duration_seconds": int(total_sec),
        "pipeline_version": "v1",
        "model_name": "olmocr_v1",
        "schema_version": "v1",
        "prompt_versions": prompt_versions,
    }

    # Minimal feedback_state for the CLI (no UI corrections/flags).
    feedback_state = {
        "field_corrections": {},
        "field_flags": {},
        "section_anonymization": {},
        "overall_rating": None,
        "comment": "",
        "schema_fields": SCHEMA_FIELDS,
    }

    evaluation = evaluation_json_from_state(
        run_metadata=run_metadata,
        accumulator=acc,
        feedback_state=feedback_state,
    )
    (out_dir / "demo2_evaluation.json").write_text(
        json.dumps(evaluation, indent=2)
    )

    markdown_str = markdown_from_extraction(
        anonymized_fields=anon.fields,
        schema_fields=SCHEMA_FIELDS,
        metadata={"doc_hash": doc_hash, "extracted_at": timestamp_iso},
    )
    (out_dir / "demo2_markdown.md").write_text(markdown_str)

    # Print a short preview to stderr so operator sees it without scrolling.
    preview = {
        "_summary": evaluation["_summary"],
        "_schema_version": evaluation["_schema_version"],
        "pipeline_event_count": evaluation["pipeline"]["event_count"],
        "pipeline_events_per_type": evaluation["pipeline"]["events_per_type"],
    }
    print("", file=sys.stderr)
    print("=== Evaluation JSON preview (Phase 4) ===", file=sys.stderr)
    print(json.dumps(preview, indent=2), file=sys.stderr)
    print(
        f"[phase4] wrote {out_dir / 'demo2_evaluation.json'} "
        f"and {out_dir / 'demo2_markdown.md'}",
        file=sys.stderr,
    )

    # JSON anonymized output to stdout.
    sys.stdout.write(json.dumps(anon.fields, indent=2))
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
