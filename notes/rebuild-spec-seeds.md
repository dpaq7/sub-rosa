# Rebuild-Spec Seeds

Running log of MVP-era observations that are worth carrying forward into the
rebuild spec. Log-for-rebuild, not act-now. Each entry is a seed, not a
prescription.

---

## Observation 1: Checkbox extraction needs a richer interpretation layer than a dict lookup

**Context**: Phase 2 added a `_BOOL_TRUE`/`_BOOL_FALSE` dict in
`src/scrawlv2/pipeline/extract.py::_coerce_bool` to translate model string output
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

## Observation 4: MVP anonymization uses per-field entity allowlists derived from schema types

**Context**: Phase 2.5d found Presidio's default DATE_TIME recognizer wins
at 0.85 confidence on 9-digit SSNs, 7-digit phones, 5-digit ZIPs, and
address house numbers -- drowning out the correct-but-lower-score
US_SSN (0.05), PHONE_NUMBER (0.4), and LOCATION matches. Because our
year-only custom operator falls through to `<DATE_TIME>` when it can't
parse a date, every numeric string field was rendering as `<DATE_TIME>`
in the UI. The fix: pass an `entities=[...]` allowlist to
`AnalyzerEngine.analyze`, derived from the field's schema `type`.

MVP mapping (see `src/scrawlv2/pipeline/anonymize.py::_ENTITIES_BY_TYPE`):
- `string`    -> `[PERSON, PHONE_NUMBER, EMAIL_ADDRESS, US_SSN, LOCATION]`
- `date`      -> `[DATE_TIME]`
- `narrative` -> Presidio defaults (free text may legitimately contain dates)
- `bool`/`enum` -> Presidio skipped entirely

Second-order wrinkle uncovered during diagnostic: the SSA-3368 canonical
schema types *every* field as `string` (the `type=date` bucket is empty
in practice). We worked around it with a key-name heuristic --
`_is_date_like_key()` -- that routes keys containing `_date` or ending
`_first`/`_last` to the date allowlist. This is MVP-shaped duct tape.

**Rebuild shape**: The rebuild should formalize this as a first-class
field attribute in the schema: `allowed_entities: [...]` explicit per
field, not derived from type. This lets nuanced cases (e.g., a `string`
field that should allow DATE_TIME because it stores a date string, or a
`narrative` field that should exclude PERSON because it's a list of
generic relationship terms) be declared at schema-authoring time rather
than hacked through type-mapping exceptions. For MVP, the type-driven
allowlist plus date-key heuristic is sufficient.

Related sub-observations worth carrying forward:
- Presidio's built-in PHONE_NUMBER recognizer requires an area code;
  7-digit phones (`555-0182`) don't match and therefore pass through
  un-redacted under the allowlist. Pre-fix these were wrongly marked
  `<DATE_TIME>`. The rebuild should either lower the phone recognizer's
  threshold, add an SSA-specific 7-digit recognizer, or document the
  expected phone format.
- Presidio's US_SSN recognizer *does* fire on bare 9-digit SSNs
  (`900428106`), but at 0.05 confidence -- below most default
  thresholds. The allowlist restores its primacy by removing DATE_TIME
  as a competing match.
- LOCATION does not fire on bare 5-digit ZIPs; ZIPs pass through
  un-redacted under the allowlist. Under HIPAA Safe Harbor, 5-digit
  ZIPs outside the retention-exempt population set must be redacted --
  the rebuild should add an explicit ZIP recognizer, not rely on
  LOCATION.
