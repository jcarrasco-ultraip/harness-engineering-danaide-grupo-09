import json
from collections.abc import Iterator

import pytest

from app.sla import SlaEvaluation
from app.sla_compliance import summarize_sla_evaluations

EXAMPLE = (
    SlaEvaluation("cumplido", "cumplido"),
    SlaEvaluation("cumplido", "incumplido"),
    SlaEvaluation("incumplido", "incumplido"),
    SlaEvaluation("incumplido", "pendiente"),
    SlaEvaluation("pendiente", "pendiente"),
)


def test_r7_counts_each_ticket_once_per_group():
    def evaluations() -> Iterator[SlaEvaluation]:
        yield from EXAMPLE

    report = summarize_sla_evaluations(evaluations())

    assert report["first_response"] == {
        "met": 2, "breached": 2, "pending": 1, "denominator": 4, "compliance_percentage": 50,
    }
    assert report["resolution"] == {
        "met": 1, "breached": 2, "pending": 2, "denominator": 3, "compliance_percentage": 33.33,
    }


def test_r8_excludes_pending_from_each_groups_denominator():
    original = summarize_sla_evaluations(EXAMPLE)
    extended = summarize_sla_evaluations((*EXAMPLE, SlaEvaluation("pendiente", "pendiente")))

    for group, denominator in (("first_response", 4), ("resolution", 3)):
        assert original[group]["denominator"] == extended[group]["denominator"] == denominator
        assert extended[group]["pending"] == original[group]["pending"] + 1


@pytest.mark.parametrize(
    ("met", "breached", "expected"),
    [(1, 2, 33.33), (1, 31, 3.13), (0, 1, 0)],
    ids=["repeating-decimal", "half-up-tie", "zero-percent"],
)
def test_r9_rounds_numeric_percentage(met, breached, expected):
    evaluations = (
        [SlaEvaluation("cumplido", "cumplido")] * met
        + [SlaEvaluation("incumplido", "incumplido")] * breached
    )

    report = json.loads(json.dumps(summarize_sla_evaluations(evaluations)))
    assert report["first_response"]["compliance_percentage"] == expected
    assert report["resolution"]["compliance_percentage"] == expected


def test_r7_r10_returns_zero_counts_and_null_percentages_when_empty():
    report = summarize_sla_evaluations(iter(()))

    expected = {"met": 0, "breached": 0, "pending": 0, "denominator": 0, "compliance_percentage": None}
    assert report == {"first_response": expected, "resolution": expected}


def test_r10_returns_null_for_the_group_with_only_pending_evaluations():
    report = summarize_sla_evaluations([SlaEvaluation("cumplido", "pendiente")])

    assert report["first_response"] == {
        "met": 1, "breached": 0, "pending": 0, "denominator": 1, "compliance_percentage": 100,
    }
    assert report["resolution"] == {
        "met": 0, "breached": 0, "pending": 1, "denominator": 0, "compliance_percentage": None,
    }
