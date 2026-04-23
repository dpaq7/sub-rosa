"""Tests for the bad_bool coercion path in extract validation."""
from __future__ import annotations

import pytest

from sub_rosa.pipeline.extract import _coerce_bool


@pytest.mark.parametrize(
    "raw,expected",
    [
        (True, True),
        (False, False),
        (None, None),
        ("true", True),
        ("True", True),
        ("TRUE", True),
        ("yes", True),
        ("Y", True),
        ("x", True),
        ("checked", True),
        ("\u2713", True),
        ("false", False),
        ("FALSE", False),
        ("no", False),
        ("n", False),
        ("unchecked", False),
        ("", False),
        ("   ", False),
        ("maybe", None),
        ("probably", None),
        ("42", None),
    ],
)
def test_coerce_bool_truth_table(raw, expected):
    assert _coerce_bool(raw) == expected
