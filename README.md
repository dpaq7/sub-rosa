# Sub Rosa

Local OCR + anonymization pipeline for SSA-3368-BK disability forms. Takes a
scanned PDF, returns anonymized markdown plus a feedback JSON. Runs entirely
on-device on Apple Silicon via mlx-vlm + olmOCR-2-7B.

This is a **client-beta build**, not a public release. The canonical
distribution path is Dan installing it in person over Zoom. No pip index, no
Homebrew tap, no binary release.

## Pointers

- **End-user usage** — [`docs/client-usage-guide.md`](docs/client-usage-guide.md)
- **Deploying to a client's Mac** — [`docs/client-install-guide.md`](docs/client-install-guide.md)
- **Spike context / why-we-built-it-this-way** — [`spike/FINDINGS.md`](spike/FINDINGS.md)
- **Future-rebuild lessons** — [`notes/rebuild-spec-seeds.md`](notes/rebuild-spec-seeds.md)

## Development

```bash
# Clone, then from repo root:
uv sync
uv run python -m spacy download en_core_web_lg      # must be AFTER uv sync

# Run the pipeline from CLI on a single PDF (writes JSON + markdown to out/):
uv run python -m sub_rosa.pipeline spike/inputs/ssa_3386_demo2_full.pdf

# Run the UI:
uv run streamlit run src/sub_rosa/app.py

# Tests (138 passing as of Phase 5):
uv run pytest tests/ -q
```

Python 3.11 or 3.12. Apple Silicon required — mlx-vlm has no CUDA or CPU fallback.

## Directory structure

```
src/sub_rosa/
├── app.py              # Streamlit entry point (upload → progress → review)
├── pipeline/           # Ingest, extract, merge, anonymize, date parsing, CLI
├── vlm/                # olmOCR-2 mlx-vlm wrapper (one-model-per-process)
├── schema/             # SSA-3368-BK field map + content_hint annotations
├── telemetry/          # Event accumulator (UI progress + evaluation JSON)
├── export/             # Markdown export, evaluation JSON builder
└── ui/                 # Streamlit upload / progress / review pages
scripts/
└── download_model.py   # Pre-pull olmOCR-2 (used by install.sh)
install.sh              # Client install (Dan runs during Zoom session)
launch.command          # Client one-click launcher
tests/                  # 138 pytest tests (PHI-leak guards, anonymization, UI isolation)
```

## The Phase 2.5 chain

Phase 2.5 turned into six sub-phases (a → f) as we chased anonymization edge
cases: schema-type-driven Presidio entity allowlists, post-anonymization
cleanup passes for whole-field patterns, and `content_hint` annotations on
structurally sensitive fields. The full trail is in `notes/rebuild-spec-seeds.md`
and `notes/phase-2.5d-diagnostic.md`. Read those before touching
`src/sub_rosa/pipeline/anonymize.py`.

## Client beta

This repo **is not intended for self-install**. If you're reading this because
you found it online: there is no public release, the schema is single-form,
and the only validated deployment path is a supervised install on a known
machine. Don't file issues asking for pip packaging.
