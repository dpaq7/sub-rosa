"""One-off diagnostic helper: re-run Presidio over an already-merged field
map and emit `out/debug_anonymize/field_details.json`.

This exists so we can produce the diagnostic report without re-running the
slow VLM extraction stage. The permanent path for users remains the
`--debug-anonymize` CLI flag on the full pipeline.

Usage:
    uv run python scripts/run_anon_diagnostic.py out/demo2_merged.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from scrawlv2.pipeline.anonymize import anonymize_document
from scrawlv2.pipeline.extract import SCHEMA_FIELDS


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: run_anon_diagnostic.py <merged.json>", file=sys.stderr)
        return 2

    merged_path = Path(argv[1])
    merged = json.loads(merged_path.read_text())

    out_dir = Path("out/debug_anonymize")
    result = anonymize_document(
        merged,
        SCHEMA_FIELDS,
        debug_anonymize_dir=out_dir,
    )

    print(f"[ok] wrote {out_dir / 'field_details.json'}", file=sys.stderr)
    print(
        f"[ok] per-entity counts: "
        f"{dict(sorted(result.per_entity_counts.items()))}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
