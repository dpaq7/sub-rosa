# scrawlv2 — spike

This is a **time-boxed throwaway spike**, not a rebuild. The code in
`spike/` exists to answer one question:

> Does olmOCR-2-7B, prompted with a form schema and run on whole pages
> via mlx-vlm, produce acceptable field extraction accuracy and latency
> on real Social Security Disability case documents?

Read [`spike/FINDINGS.md`](spike/FINDINGS.md) for the answer. The code is
evidence-gathering machinery; the findings are the deliverable.

**Do not import, extend, or depend on anything in this repo.** It will
be deleted at the end of the spike week regardless of outcome. The
rebuild (if the spike recommends Go) is written fresh in a separate
repo, informed by what the spike learned.

## Scope — one form, one model, one architecture

- Form: **SSA-3368-BK**
- Model: **olmOCR-2-7B** via mlx-vlm
- Approach: whole-page structured JSON extraction

Nothing else this week.

## Prerequisites

Before Day 1 can begin, the human must place inputs in
`spike/inputs/`:

- `blank_ssa_3368.pdf` — reference blank form from ssa.gov
- 5–10 real SSA-3368-BK case PDFs spanning quality levels
  (clean scan, faxed, carbon/photocopy, difficult handwriting)
- Hand-labeled ground truth for 2–3 cases in
  `spike/inputs/ground_truth/` — JSON with ~15–25 critical fields each

If the quality distribution is incomplete, `FINDINGS.md` will document
the gap as a limit on what the spike can prove.

## Privacy posture

Real case files contain PHI. They are gitignored. Processing runs
entirely on-device via mlx-vlm — no network calls during inference.
The `pyproject.toml` pins only local-inference dependencies.
