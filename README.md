# Sub Rosa

**Local-first OCR and anonymization workflow for SSA disability forms.**

Sub Rosa is a macOS Apple Silicon beta application for extracting structured fields from SSA-3368-BK Adult Disability Report PDFs, anonymizing protected health information with Microsoft Presidio, and exporting PHI-reduced markdown for downstream drafting workflows.

## Recruiter Summary

Sub Rosa demonstrates applied AI engineering for a sensitive-document workflow: local OCR/VLM inference, schema-driven extraction, PHI containment, human review, telemetry design, test coverage around anonymization failure modes, and desktop packaging with Tauri. It is intentionally narrow in scope and is not presented as a certified compliance product.

## Problem

Legal and disability case files often contain dense medical, employment, and personal history. Using cloud LLMs on raw documents can create privacy and compliance risk. Sub Rosa explores a safer workflow: keep extraction and anonymization local, let the user review output, and export only anonymized work product plus PHI-free evaluation telemetry.

## Technical Stack

- Python 3.11-3.12
- Tauri desktop shell around a localhost-only Streamlit UI
- PyMuPDF for PDF rendering
- `mlx-vlm` with `olmOCR-2-7B-1025` for local Apple Silicon inference
- Microsoft Presidio Analyzer and Anonymizer
- spaCy NER model for Presidio
- pytest
- uv package management

## What It Does

1. Ingests a scanned SSA-3368-BK PDF from local disk.
2. Extracts 256 canonical fields through per-section narrow-schema inference.
3. Applies schema-aware anonymization with entity allowlists and format-specific fallback redaction for values such as phone numbers, ZIP codes, and street addresses.
4. Presents a local desktop review UI for field-level review, correction, anonymization checks, and failure-mode tagging.
5. Exports anonymized markdown and a PHI-free evaluation JSON file.

The intended operating model is local-first: model inference, Presidio analysis, review, correction, and export all happen on the user's machine.

## Architecture

```text
PDF upload
  -> page rendering with PyMuPDF
  -> per-section extraction with local olmOCR-2 via MLX
  -> merge into 256 canonical schema fields
  -> schema-aware Presidio anonymization
  -> Tauri desktop shell
  -> localhost-only Streamlit review UI
  -> anonymized markdown + PHI-free evaluation JSON
```

Key design choices:

- **Narrow-schema extraction:** each section is extracted against a smaller schema rather than asking the model to infer the entire form at once.
- **Schema-aware anonymization:** field type and content hints restrict recognizers and add fallback cleanup for common PHI formats.
- **PHI containment by design:** evaluation JSON is generated from field keys, counts, categories, timings, and ratings, not raw values.
- **Human review:** users inspect extracted/anonymized output before using or sharing it.
- **Desktop packaging:** Tauri owns the local Streamlit process and opens the review workflow in `Sub Rosa.app`.

## Reproducible Quickstart

Sub Rosa is designed for macOS on Apple Silicon and has not been validated on other platforms.

Current desktop release:

- [Sub Rosa v0.1.2](https://github.com/dpaq7/sub-rosa/releases/tag/v0.1.2)
- DMG asset: `Sub.Rosa_0.1.2_aarch64.dmg`

For a first-time client install, use the full `sub-rosa` folder for the
dependency/model installer, then install `Sub Rosa.app` from the release DMG.
The DMG by itself is not a full first-time installer yet.

```bash
git clone https://github.com/dpaq7/sub-rosa.git
cd sub-rosa
./install.sh
```

The installer checks for macOS Apple Silicon, installs Python and uv as needed, runs `uv sync`, downloads model dependencies, creates working directories, and installs a local desktop app when a Tauri build is present in the repo drop. The fallback `SubRosa.command` launcher is also installed.

Launch from `~/Applications/Sub Rosa.app`. If the desktop app bundle is not present, run:

```bash
./launch.command
```

Developer checks:

```bash
uv run pytest
npm run release:tauri
```

See [`docs/tauri-release-guide.md`](docs/tauri-release-guide.md) for the current beta packaging flow and the DMG/self-contained-app boundary.

## Metrics and Evidence

Evidence currently available in the repository:

- 256 canonical SSA-3368-BK fields represented in `src/sub_rosa/schema/ssa_3368_bk.json`.
- Tests covering PHI-free telemetry, markdown export, entity allowlists, date handling, content-hint cleanup, street-address cleanup, UI correction isolation, and evaluation JSON behavior.
- Local usage documentation in `docs/client-install-guide.md` and `docs/client-usage-guide.md`.
- Tauri release documentation in `docs/tauri-release-guide.md`.
- Diagnostic and rebuild notes in `notes/phase-2.5d-diagnostic.md` and `notes/rebuild-spec-seeds.md`.

Observed development notes in the original README described per-section calls as lower latency than whole-page extraction and typical full-form extraction as several minutes on Apple Silicon. Those are development observations, not benchmarked release metrics. No formal accuracy, recall, or redaction benchmark is claimed.

## Screenshots and Project Links

Screenshots are not currently committed to the repository.

Useful project artifacts:

- [Client install guide](docs/client-install-guide.md)
- [Client first-time install guide](docs/client-first-time-install.md)
- [Client usage guide](docs/client-usage-guide.md)
- [Tauri release guide](docs/tauri-release-guide.md)
- [Rebuild notes](notes/rebuild-spec-seeds.md)
- [Diagnostic notes](notes/phase-2.5d-diagnostic.md)
- [Resume alignment](docs/resume_alignment.md)

## Limitations

Sub Rosa is a v0.1 beta with deliberately narrow scope.

- Supports only SSA-3368-BK forms.
- Processes one document at a time.
- Designed for macOS Apple Silicon.
- Packaged as an unsigned, ad-hoc-signed Tauri app/DMG; it is not Developer ID signed or notarized.
- The DMG is not a fully self-contained 8 GB installer; first-time Python dependencies, spaCy, and model weights are still installed by `install.sh`.
- Not HIPAA-certified and not independently security audited.
- Facility-name redaction relies on Presidio's default organization recognition and is not formally validated.
- Date handling keeps year-level information for some fields; users must review outputs for Safe Harbor edge cases such as claimants over 89.
- Extraction and anonymization outputs require human review before consequential use.

## Disclaimer

Sub Rosa is a research and development tool. It is not a HIPAA-certified product, has not undergone third-party security audit, and has not been validated for production medical or legal compliance use. Users handling protected information are responsible for their own compliance obligations, security controls, and review procedures.

No warranty is provided. Use at your own risk.

## Roadmap

Current rebuild candidates documented in `notes/rebuild-spec-seeds.md` include:

- A formal per-field redaction-class registry.
- Richer checkbox extraction.
- Per-section population-count validation.
- Multi-layout section routing.
- Positive, negative, and leak verification gates for anonymization.
- Multi-form support for additional SSA forms.

## License

MIT. See [LICENSE](LICENSE).
