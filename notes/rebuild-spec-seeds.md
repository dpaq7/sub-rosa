# Rebuild-Spec Seeds

Running log of MVP-era observations that are worth carrying forward into the
rebuild spec. Log-for-rebuild, not act-now. Each entry is a seed, not a
prescription.

---

## Observation 1: Checkbox extraction needs a richer interpretation layer than a dict lookup

**Context**: Phase 2 added a `_BOOL_TRUE`/`_BOOL_FALSE` dict in
`src/sub_rosa/pipeline/extract.py::_coerce_bool` to translate model string output
into booleans. Phase 2 observed one set of variants (empty-like) on the
then-being-routed-to boilerplate page. Phase 2.5 fixed the off-by-one that was
routing to the wrong page, and Phase 2.5b inspection revealed the model emits
yet another encoding on the real filled page.

On the filled Section 4 page, for radio-style grouped checkboxes ("NO, I have
never worked" / "NO, I have stopped working" / "YES, I am currently working"),
the model does not return a per-checkbox boolean. It appears to have collapsed
the group into a single-selection semantics and stuffed the selected option's
label text into multiple fields. E.g., observed raw output for Demo 2 Section 4
page 4:

```json
{
  "work_never_worked":      "NO, I have stopped working (Go to question 4.C.)",
  "work_stopped_working":   "09/22/2024",
  "work_currently_working": "NO, I have stopped working (Go to question 4.C.)",
  ...
}
```

No dict-lookup extension of `_BOOL_TRUE`/`_BOOL_FALSE` can recover the correct
per-field booleans from this output, because the model is answering a
different question than the schema asks. GT is
(`work_never_worked=False`, `work_stopped_working=True`, `work_currently_working=False`),
and none of the three raw values map to these truths under any coherent
string-to-bool function.

Both the Phase 2 empty-string behavior and the Phase 2.5 label-stuffing behavior
are *defensible in context*: empty fields naturally get empty-like string
representations, filled checkboxes get label-stuffed or truthy encodings. MVP's
dict lookup is sufficient for simple independent checkboxes, but it fails for
radio-grouped checkbox clusters.

**Rebuild shape**: The long-term layer between "model's perception of what's on
the page" and "our boolean schema" is richer than a dict:

- Per-field prompts that ask *only* about one checkbox at a time (so the model
  can't collapse a group into a radio), OR
- A group-aware schema that expresses "exactly one of {a, b, c}" as a single
  enum field instead of three independent booleans, OR
- A post-extraction translator that takes the LLM's group-level answer and
  projects it back into per-field booleans.

The dict is a leaf; what's actually needed is a small translator with
awareness of field grouping semantics.

---

## Observation 2: Phase 1 gate criterion was insufficiently discerning

**Context**: The Phase 1 gate was *"schema validation passes on >=10/12 sections"*.
This let sections that returned schema-valid `{}` pass a gate they should have
failed. Section 1 returned empty JSON objects on the wrong page; those parsed
cleanly; the gate said PASS; and the off-by-one bug wasn't caught until Phase
2.5.

**Rebuild shape**: The per-section gate criterion should be
*population-aware*, not just schema-valid. Roughly:

- Require at least one populated field per section for a non-trivial form
  page, OR
- Require per-section population >= some percentage of expected fields (based
  on schema defaults or prior-run statistics), OR
- Per-field expected-population heuristics (some fields are legitimately
  optional; gate should know which).

"Parses to valid JSON" is necessary but not sufficient. The rebuild should
have a pre-flight test-run against GT that establishes expected-population
distributions per section, and gate against that.

---

## Observation 3: Narrow-schema field adjacency can produce cross-contamination

**Context**: On Section 4, the `work_stopped_working` checkbox field received
`"09/22/2024"` from olmOCR-2 -- a value that visually belongs to the adjacent
`work_stopped_date` field on the form. The narrow-schema prompt's per-field
strictness (asking only about the listed keys) was insufficient to prevent the
model from spilling data between visually-adjacent form regions when both
regions sit inside the same schema call.

Phase 2.5c's work-cluster inference incidentally handles this instance: the
stray date doesn't match any phrase family in the 3-bool cluster, so it gets
scrubbed and reported via the `work_cluster_unrecognized` telemetry event
(PHI-safe), and the cluster bools are then derived from whichever cluster
field *did* capture the radio-group label. In Demo 2 the single-family match
fired cleanly (NEVER/STOPPED/CURRENTLY single-hit), so no telemetry events
were emitted for the cluster.

**Rebuild shape**: MVP's post-parse inference is sufficient for the one known
cluster on SSA-3368. The broader pattern -- values from field A appearing in
field B's slot -- is a rebuild concern. Mitigations to carry forward:

- Explicit field-region hints at the prompt layer: bbox crops per field so
  each field's inference sees only its own visual region. More expensive
  per-page but eliminates the spill.
- Prompt-level anchoring: include the field's label text near the schema
  entry so the model can align its visual search to the correct region.
- Structural validation: detect known cross-contamination shapes (e.g.
  date-like string in a bool-typed field) and route through a per-field
  re-inference with tighter visual scope, rather than discarding the value.

Related: Observation 1 (radio-group collapse) and this observation both
stem from the same root cause -- the model treats a narrow-schema call as
a single reading task over the whole visible page, not as N independent
per-field extractions. Phase 2.5c patches a specific symptom; the rebuild
should address the mechanism.

---

## Observation 4 (updated): MVP anonymization is two layers -- type-driven entity allowlist + content_hint cleanup pass

**Context**: MVP's anonymization uses per-field entity allowlists derived
from schema types (`type: date|string|narrative|bool|enum` -> Presidio
`entities` parameter; Phase 2.5d) AND a `content_hint` attribute for
post-Presidio cleanup on known-shape fields. Three `content_hint` values
are established:

- `"phone"` (Phase 2.5e) -- digit runs >=7 digits -> `<PHONE_NUMBER>`
- `"zip"` (Phase 2.5e) -- digit runs >=5 digits -> `<LOCATION>`
- `"street_address"` (Phase 2.5f) -- whole-field replacement ->
  `<LOCATION>`. Safe Harbor requires geographic subdivisions redacted as
  a unit, not by format fragments -- partial redaction like `<LOCATION>
  Revello Drive` still carries the street name, and combined with an
  already-redacted city/ZIP is enough to re-identify the claimant.

The pattern generalizes: **any field format Presidio's default
recognizers miss but the schema can tag gets a `content_hint` +
cleanup-rule pair.** The rebuild should formalize this into a registry
where each content hint has:

- an associated pattern-matcher or trigger condition (digit-run regex
  for phone/zip; unconditional for street_address);
- a redaction policy (partial-substitution for phone/zip,
  whole-field-replacement for street_address, or custom);
- an optional validation rule (expected format when a value IS present
  and not redacted).

This becomes `redaction_class` as a first-class schema attribute rather
than the current two-layer (`type` + `content_hint`) derivation. MVP's
pattern is the seed.

The two layers exist because each catches a different failure mode:

1. **Type-driven allowlist (Phase 2.5d)** prevents Presidio's aggressive
   DATE_TIME recognizer from drowning out lower-confidence US_SSN /
   PHONE_NUMBER / LOCATION matches on numeric `string` fields. Pre-fix,
   `<DATE_TIME>` was rendering on 9-digit SSNs, 7-digit phones, 5-digit
   ZIPs, and address house numbers in the UI.

2. **content_hint cleanup pass (Phases 2.5e + 2.5f)** patches gaps in
   Presidio's default recognizers: PHONE_NUMBER requires an area code so
   7-digit fragments leak, LOCATION never fires on bare 5-digit ZIPs,
   and LOCATION also misses most `"1630 Revello Drive"`-format street
   addresses. The cleanup pass replaces residual digit runs (phone, zip)
   or the entire field value (street_address) with the appropriate
   token.

MVP mapping (see `src/sub_rosa/pipeline/anonymize.py`):
- `_ENTITIES_BY_TYPE`: `string` -> `[PERSON, PHONE_NUMBER, EMAIL_ADDRESS,
  US_SSN, LOCATION]`; `date` -> `[DATE_TIME]`; `narrative` -> Presidio
  defaults; `bool`/`enum` -> skipped entirely.
- `_HINT_TOKEN`: `phone` -> `<PHONE_NUMBER>`; `zip` -> `<LOCATION>`
  (digit-run substitution). `street_address` is handled via a separate
  branch in `_cleanup_pass` that returns `<LOCATION>` for the whole
  value unless already bare `<LOCATION>` or `<ADDRESS>` (idempotent).
- 14 phone + 11 ZIP + 12 street_address fields tagged in
  `src/sub_rosa/schema/ssa_3368_bk.json` (37 tagged total).

Second-order wrinkle: the SSA-3368 canonical schema types *every* field
as `string` (the `type=date` bucket is empty in practice). We worked
around it with a key-name heuristic -- `_is_date_like_key()` -- that
routes keys containing `_date` or ending `_first`/`_last` to the date
allowlist. This is MVP-shaped duct tape.

**Rebuild shape**: The rebuild should formalize **both** layers as a
single first-class per-field redaction policy in the schema, e.g.:

```json
{
  "key": "claimant_zip",
  "redaction": {
    "entities": ["LOCATION"],
    "fallback": "us_zip_5_or_9"
  }
}
```

This collapses MVP's two-layer (type + content_hint) derivation into a
single declarative attribute. Nuanced cases (a `string` field that
should allow DATE_TIME because it stores a date string, a `narrative`
field that should exclude PERSON because it's a list of generic
relationship terms, a `string` field whose phone fallback should be a
custom area-coded recognizer) become schema-authoring decisions rather
than code-level exceptions.

Related sub-observations worth carrying forward:
- The cleanup pass is **idempotent**: the regex `\d+(?:[-.\s]\d+)*`
  matches outside-of-angle-brackets digit runs only, so already-redacted
  tokens (`<PHONE_NUMBER>`, `<LOCATION>`, `<DATE_TIME>`, ...) are never
  re-processed. Important property to preserve in the rebuild's
  fallback machinery.
- The 9-digit `60614-1234` (ZIP+4) is currently caught by Presidio's
  US_SSN recognizer before cleanup runs, so it surfaces as `<US_SSN>`
  rather than `<LOCATION>`. The token mismatch is cosmetic (still PHI-
  free) but the rebuild's per-field policy should explicitly resolve
  the disambiguation.
- The cleanup pass emits an `anonymize_cleanup_fired` telemetry event
  per invocation (with `field_key`, `content_hint`,
  `digits_redacted_count`). Useful for beta diagnostics: tracks which
  fields had Presidio gaps in production.

---

## Observation 6: Python environment as a first-class install concern

The v0.1 build surfaced two related install-fragility issues, both
rooted in uv's handling of dependencies outside pyproject.toml:

(a) URL-installed spaCy models are pruned by any uv operation that
recomputes the environment. The spaCy en_core_web_lg model (required
by Presidio) is installed via `python -m spacy download`, which puts
it outside uv's dependency graph. Both `uv sync` and
`--reinstall-package <anything>` prune it. The v0.1 workaround is
ordering rules in install.sh ("never run uv sync after the spaCy
download"), which is fragile and opaque to future maintainers.

(b) Virtual environments aren't portable across directory renames.
`.venv/` scripts contain hardcoded shebang paths to the creation
directory. Any rename, symlink change, or path-sensitive restructure
silently breaks `uv run` commands (tools fall through to system
Python without visible error). The rename commit (173fb0f) required
`uv sync --reinstall-package pytest` after the `mv`.

Rebuild implication: Every tool-required runtime dependency should be
expressible in pyproject.toml as a direct dependency, a direct-URL
dependency, or a version-pinned extra. When that's not possible, the
install flow should include an explicit environment-verification step
that checks the model is present and re-downloads if missing — not
rely on ordering rules in the install script. Directory rename and
machine migration workflows should include an explicit
`uv sync --reinstall` step in documentation, or better, a helper
script that handles it uniformly.
