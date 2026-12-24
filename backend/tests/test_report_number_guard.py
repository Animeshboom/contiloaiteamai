"""The report date must not vouch for invented counts: in December "12 scenes" is not a verified figure."""
import pytest

from app.services.report_ai import unverified_figures

METRICS = {"report_date": "2026-12-22", "totals": {"present": 1, "team_members": 4}}


@pytest.mark.parametrize("text, bad", [
    ("12 scenes were approved.", "12"),                 # the report's month
    ("22 scenes were approved.", "22"),                 # the report's day
    ("On 22 December, 12 scenes were approved.", "12"),
    ("Arjun delivered 22 shots.", "22"),
    ("Due 23 December.", "23"),                         # another day is not the report date
])
def test_a_date_part_used_as_a_count_is_rejected(text, bad):
    assert unverified_figures(text, METRICS) == [bad]


@pytest.mark.parametrize("text", [
    "Report for 22 December 2026: 1 of 4 present.",
    "Report for 22nd Dec.",
    "On December 22, 2026 the team had 1 of 4 present.",
    "Dec 22nd: 1 present.",
    "22 of December, 2026.",
    "Date 2026-12-22, 1 present.",
])
def test_the_report_date_written_out_is_accepted(text):
    assert unverified_figures(text, METRICS) == []
