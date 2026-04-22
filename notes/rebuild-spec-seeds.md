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
