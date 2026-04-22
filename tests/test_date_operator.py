"""Tests for the year-only DATE_TIME operator."""
from __future__ import annotations

import pytest

from scrawlv2.pipeline.date_operator import year_only


@pytest.mark.parametrize(
    "value,expected",
    [
        ("03/15/2019", "2019"),
        ("January 2020", "2020"),
        ("2019-2024", "2019-2024"),
        ("2019", "2019"),
        ("ongoing", "<DATE_TIME>"),
        ("13/45/2019", "<DATE_TIME>"),
        ("", "<DATE_TIME>"),
        ("   ", "<DATE_TIME>"),
        ("12-25-2020", "2020"),
        ("2020/12/25", "2020"),
    ],
)
def test_year_only_operator(value: str, expected: str) -> None:
    assert year_only(value) == expected
