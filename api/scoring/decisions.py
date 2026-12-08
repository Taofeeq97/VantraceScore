"""Final decision policy. No I/O.

decline beats review. review beats approve.
A missing model result becomes review only when no rule fired.
"""

from scoring.constants import DECISION_RANK, DECISION_REVIEW


def decide(rule_outcomes, model_decision):
    if model_decision is None:
        if not rule_outcomes:
            return DECISION_REVIEW
        return max(rule_outcomes, key=DECISION_RANK.__getitem__)
    return max((*rule_outcomes, model_decision), key=DECISION_RANK.__getitem__)
