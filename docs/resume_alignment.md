# Resume Alignment: Sub Rosa

## Target Roles

- Junior data scientist working with sensitive or regulated data
- Applied AI analyst
- Machine learning/data engineering associate
- AI prototyping engineer for document workflows

## Skills Demonstrated

- Local-first applied AI workflow design
- OCR/VLM-based document extraction
- Schema-driven data modeling
- PHI anonymization and defensive export design
- Streamlit review interface development
- pytest coverage for privacy and edge-case behavior
- Clear limitation and compliance-risk documentation

## Evidence-Based Resume Bullets

- Built a local-first Python and Streamlit workflow that extracts 256 canonical fields from SSA-3368-BK disability forms using Apple Silicon VLM inference and schema-guided processing.
- Implemented PHI-reduction safeguards with Microsoft Presidio, schema-aware entity allowlists, content-hint cleanup, and tests for telemetry, markdown export, dates, addresses, and entity handling.
- Designed a human-review and evaluation workflow that exports anonymized markdown plus PHI-free JSON telemetry while documenting limitations, compliance boundaries, and rebuild priorities.

## Interview Talking Points

- Why local-first architecture matters for sensitive document workflows.
- How schema design reduces extraction ambiguity and improves downstream validation.
- How the project avoids sending user corrections or raw field values into telemetry.
- Why the README avoids compliance certification claims and frames the project as beta R&D.
- What would be needed for production readiness: formal evaluation data, security review, packaging, redaction benchmarks, and broader form support.

