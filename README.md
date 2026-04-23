# Sub Rosa

**Local-first document extraction and anonymization for Social Security Disability case files.**

Sub Rosa is a private, on-device tool that extracts structured data from SSA-3368-BK Adult Disability Report forms, redacts PHI via Microsoft Presidio, and produces anonymized output suitable for downstream work with cloud language models — all without the document or its extracted contents ever leaving the user's machine.

**Status:** v0.1 beta. Active development. Currently deployed to one legal practice for real-world feedback.

---

## What Sub Rosa does

1. **Ingests** a scanned SSA-3368-BK PDF from local disk
2. **Extracts** 256 structured fields via per-section narrow-schema inference using [olmOCR-2-7B](https://huggingface.co/allenai/olmOCR-2-7B-1025) running locally on Apple Silicon through [mlx-vlm](https://github.com/Blaizzy/mlx-vlm)
3. **Anonymizes** extracted values via [Microsoft Presidio](https://microsoft.github.io/presidio/) with schema-aware entity allowlists and format-specific fallback redaction
4. **Presents** a local Streamlit UI where the user reviews extraction and anonymization quality field by field
5. **Captures** structured feedback — per-field flags with categorical failure modes, per-section anonymization judgments, an overall quality rating, and an optional free-text comment
6. **Exports** two artifacts:
   - **Anonymized markdown** — the user's work product, suitable for pasting into an external LLM for downstream drafting work
   - **Evaluation JSON** — a PHI-free telemetry bundle of pipeline metrics, timing, and user feedback, suitable for emailing to the developer for analysis

The entire pipeline runs on the user's local machine. No network calls during inference. No document content, extracted values, or user corrections ever leave the machine.

---

## Architecture at a glance
PDF upload
↓
Per-page image render (pymupdf, 1288px)
↓
Per-section narrow-schema extraction (olmOCR-2 via mlx-vlm)
↓
Document merge (256 canonical fields)
↓
Presidio anonymization

schema-type entity allowlists (field-type-aware)
content_hint cleanup (format-specific fallback for phones, ZIPs, street addresses)
custom DATE_TIME operator (year-only retention per HIPAA Safe Harbor)
↓
Streamlit review UI
inline edit + flag with failure-mode categories
per-section anonymization judgments
overall rating + optional comment
↓
Dual export:
anonymized markdown (user's work product)
evaluation JSON (PHI-free telemetry, emailed to developer)


**Key architectural choices:**

- **Per-section narrow-schema extraction** over full-document whole-page extraction. Lower latency (~18s/call vs ~80s/page), better table handling, and better isolation of extraction failures.
- **Schema-type-aware anonymization.** Fields declare their type (`date`, `string`, `narrative`, `bool`, `enum`) and optional `content_hint` (`phone`, `zip`, `street_address`). Presidio's entity allowlist is derived per-field from these attributes, preventing the DATE_TIME recognizer from over-matching numeric non-date fields and ensuring format-specific fallback redaction catches what Presidio's defaults miss.
- **PHI containment by architecture, not by discipline.** The evaluation JSON is produced by a pure function that receives only field keys, failure categories, counts, and timing — never values. The markdown export is the post-Presidio anonymized output; user corrections made during review stay in session state and never flow to either export.
- **Local-first.** The olmOCR-2 model is pulled once during install and runs entirely on-device through MLX. Presidio runs locally. Streamlit binds to `localhost` only. No inference-time network calls.

---

## Installation

Sub Rosa is designed for macOS on Apple Silicon (M-series). It has not been tested on other platforms.

### Prerequisites (handled automatically by `install.sh`)

- macOS (Apple Silicon)
- Homebrew
- Python 3.12
- uv (package manager)
- ~6 GB disk space for the olmOCR-2-7B model weights
- ~2 GB disk space for spaCy model and Python dependencies

### Install

```bash
git clone https://github.com/<owner>/sub-rosa.git
cd sub-rosa
./install.sh
```

The install script will:

1. Verify Apple Silicon + macOS
2. Install Homebrew if not present (prompts for admin password)
3. Install Python 3.12, uv
4. Run `uv sync` to install Python dependencies
5. Pull the olmOCR-2-7B-1025-4bit model weights (~5.6 GB)
6. Download the Presidio spaCy NER model (`en_core_web_lg`)
7. Set up working directories
8. Install the launcher (`SubRosa.command`) to `~/Applications/`
9. Run an end-to-end smoke test

Expected install time: 30–45 minutes, dominated by the model download.

### Launch

Double-click `SubRosa.command` from `~/Applications/` (or run `./launch.command` from the repo). The app opens in your default browser at `http://localhost:8501`.

---

## Usage

See [`docs/client-usage-guide.md`](docs/client-usage-guide.md) for the full user guide.

In brief:

1. Upload a scanned SSA-3368-BK PDF
2. Wait for extraction (typically 5–7 minutes for a 13–15 page form)
3. Review the extracted and anonymized fields
4. Flag any fields that look wrong, using the built-in failure-mode categories
5. Rate the overall extraction quality and optionally leave a comment
6. Download the anonymized markdown (your work product) and the evaluation JSON (for developer analysis)

---

## Known limitations

Sub Rosa is v0.1 beta. Scope is deliberately narrow.

- **One form type.** Only SSA-3368-BK is supported. Other SSA disability forms (827, 3441-BK, 16-BK) are not.
- **One document at a time.** No batch processing, no multi-document case assembly.
- **English only.** Presidio's default NER models are English; multilingual documents are not supported.
- **Dates redacted to year only.** Full date precision is removed in the anonymized markdown per HIPAA Safe Harbor. For claimants over 89, even year-level retention is not Safe Harbor compliant — Sub Rosa does not implement the over-89 generalization; users handle this case by hand-editing the markdown after download.
- **Facility name redaction relies on Presidio's default `ORGANIZATION` recognizer.** Effectiveness on handwritten healthcare facility names is not yet validated on real data.
- **No custom installer or code-signed app.** Distribution is via `git clone` and an install script; the `.command` launcher is unsigned, which triggers macOS Gatekeeper warnings on first launch (right-click → Open to bypass).

The [`notes/rebuild-spec-seeds.md`](notes/rebuild-spec-seeds.md) file documents observations from the v0.1 build that are intended to shape the forthcoming rebuild.

---

## Disclaimer

Sub Rosa is a research and development tool. It is not a HIPAA-certified product, has not undergone third-party security audit, and has not been validated for use in production medical or legal compliance settings. The PHI-containment architecture is a design philosophy enforced by the software's structure, not a certification or a guarantee. Users handling real protected health information are responsible for their own compliance obligations, including any Business Associate Agreements, security assessments, and access controls appropriate to their practice.

The tool's extraction and anonymization outputs are not guaranteed to be accurate or complete. Users must review all outputs for correctness before relying on them for any consequential purpose. This is particularly important for fields central to legal or clinical decisions — names, dates, dosages, diagnoses, and identifying information.

No warranty of any kind is provided. Use at your own risk.

---

## Roadmap

Current focus is gathering real-distribution feedback from beta deployment. Findings from the beta phase will shape the rebuild, which is not yet scheduled.

Candidate improvements tracked in [`notes/rebuild-spec-seeds.md`](notes/rebuild-spec-seeds.md) include:

- Formal per-field redaction-class registry in the schema (generalizing the current `content_hint` mechanism)
- Richer checkbox extraction beyond dict-based coercion
- Per-section population-count gating criteria (addressing a gap in the v0.1 build's extraction validation)
- Intra-section routing for multi-layout pages (addressing field adjacency cross-contamination)
- Positive + negative + leak verification in anonymization test gates
- Multi-form support (SSA-827, SSA-3441-BK, SSA-16-BK)

---

## License

To be determined before first public release. Until a license is added, all rights are reserved by the author; no grant of use beyond reading the code is conveyed.

---

## Development

Tests:

```bash
uv run pytest
```

Debug mode (dumps raw VLM outputs and Presidio decisions to local files for diagnostic review):

```bash
uv run python -m sub_rosa.pipeline <pdf_path> --debug-raw-output --debug-anonymize
```

The project uses `uv` for package management, `pytest` for testing, Streamlit for the UI, and mlx-vlm for model inference. All dependencies pinned in `pyproject.toml`.

---

## Contact

This is a solo-developer project in beta. For questions about the code or architecture, open a GitHub issue. For questions about usage or deployment, the tool is currently deployed only to a single beta partner and is not yet available for general use.
