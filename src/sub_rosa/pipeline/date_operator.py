"""Custom DATE_TIME anonymization operator -- year-only reduction.

Per Phase 2 spec: rather than emitting the default `<DATE_TIME>` token for
every DATE_TIME span, reduce the span to its 4-digit year when the span
unambiguously contains one. If the span contains a year range (YYYY-YYYY),
preserve the range. If unparseable or empty, fall back to the canonical
`<DATE_TIME>` placeholder so downstream consumers still see a token rather
than silently dropped PHI.

This module is import-safe (no spaCy/presidio dependency). It is invoked by
the anonymization stage via Presidio's custom operator plumbing (or the
documented fallback path -- see `pipeline/anonymize.py`).
"""
from __future__ import annotations

import re
from dateparser import parse as dp_parse

_PLACEHOLDER = "<DATE_TIME>"

# Cheap shortcut patterns so we don't pay dateparser cost for the common cases.
_YEAR_ONLY_RE = re.compile(r"^\s*(\d{4})\s*$")
_YEAR_RANGE_RE = re.compile(r"^\s*(\d{4})\s*[-\u2013\u2014]\s*(\d{4})\s*$")


def _is_plausible_year(y: int) -> bool:
    # Calendar years we'd expect on an SSA-3368 (birth dates back to ~1900
    # through projected onset/ongoing dates). Reject 0000, 9999 sentinels.
    return 1900 <= y <= 2100


def year_only(text: str) -> str:
    """Return 4-digit year for a DATE_TIME span, or '<DATE_TIME>' if unparseable.

    Per Phase 2 spec test matrix:
      "03/15/2019"   -> "2019"
      "January 2020" -> "2020"
      "2019-2024"    -> "2019-2024"
      "2019"         -> "2019"
      "ongoing"      -> "<DATE_TIME>"
      "13/45/2019"   -> "<DATE_TIME>"
      ""             -> "<DATE_TIME>"
    """
    if text is None:
        return _PLACEHOLDER
    s = str(text).strip()
    if not s:
        return _PLACEHOLDER

    # Fast paths before involving dateparser.
    m = _YEAR_ONLY_RE.match(s)
    if m:
        y = int(m.group(1))
        return str(y) if _is_plausible_year(y) else _PLACEHOLDER

    m = _YEAR_RANGE_RE.match(s)
    if m:
        y1, y2 = int(m.group(1)), int(m.group(2))
        if _is_plausible_year(y1) and _is_plausible_year(y2):
            return f"{y1}-{y2}"
        return _PLACEHOLDER

    # The permissive dateparser will happily interpret "ongoing" as a relative
    # date (today). Guard by requiring an explicit 4-digit year somewhere in
    # the input, which catches both "03/15/2019" and "January 2020" while
    # rejecting "ongoing", "N/A", etc.
    year_token = re.search(r"\b(\d{4})\b", s)
    if year_token is None:
        return _PLACEHOLDER

    try:
        dt = dp_parse(s)
    except Exception:
        dt = None
    if dt is None:
        # Had a year token but couldn't parse (e.g. "13/45/2019" -- impossible day).
        return _PLACEHOLDER
    y = dt.year
    return str(y) if _is_plausible_year(y) else _PLACEHOLDER
