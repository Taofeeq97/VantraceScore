import pytest

from scoring.decisions import decide


@pytest.mark.parametrize(
    ("rules", "model", "expected"),
    [
        ([], "approve", "approve"),
        ([], "review", "review"),
        ([], "decline", "decline"),
        ([], None, "review"),
        (["review"], "approve", "review"),
        (["review"], "decline", "decline"),
        (["review"], None, "review"),
        (["decline"], "approve", "decline"),
        (["decline"], None, "decline"),
    ],
)
def test_decision_table(rules, model, expected):
    assert decide(rules, model) == expected


def test_later_model_can_release_a_timeout_review():
    assert decide([], None) == "review"
    assert decide([], "approve") == "approve"


def test_later_model_cannot_clear_a_rule_review():
    assert decide(["review"], "approve") == "review"
