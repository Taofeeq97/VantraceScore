"""Rule handlers. Each one receives already-loaded values and returns a hit or nothing."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class RuleHit:
    code: str
    outcome: str
    snapshot: dict


def evaluate_rules(rules, *, amount, currency, velocity_place, receiver_listed, receiver_account):
    hits = []
    for rule in rules:
        if not rule["enabled"]:
            continue
        hit = _evaluate(
            rule,
            amount=amount,
            currency=currency,
            velocity_place=velocity_place,
            receiver_listed=receiver_listed,
            receiver_account=receiver_account,
        )
        if hit is not None:
            hits.append(hit)
    return hits


def _evaluate(rule, *, amount, currency, velocity_place, receiver_listed, receiver_account):
    code = rule["code"]
    outcome = rule["outcome"]
    parameters = rule["parameters"]
    if code == "high_amount":
        return _high_amount(outcome, parameters, amount, currency)
    if code == "sender_velocity":
        return _sender_velocity(outcome, parameters, velocity_place)
    if code == "receiver_blocklist":
        return _receiver_blocklist(outcome, receiver_listed, receiver_account)
    return None


def _high_amount(outcome, parameters, amount, currency):
    if currency != parameters["currency"]:
        return None
    threshold = Decimal(parameters["threshold"])
    if amount <= threshold:
        return None
    return RuleHit(
        code="high_amount",
        outcome=outcome,
        snapshot={
            "amount": format(amount, "f"),
            "threshold": parameters["threshold"],
            "currency": currency,
        },
    )


def _sender_velocity(outcome, parameters, velocity_place):
    max_count = int(parameters["max_count"])
    if velocity_place <= max_count:
        return None
    return RuleHit(
        code="sender_velocity",
        outcome=outcome,
        snapshot={
            "count": velocity_place,
            "max_count": max_count,
            "window_seconds": int(parameters["window_seconds"]),
        },
    )


def _receiver_blocklist(outcome, receiver_listed, receiver_account):
    if not receiver_listed:
        return None
    return RuleHit(
        code="receiver_blocklist",
        outcome=outcome,
        snapshot={"account": receiver_account},
    )
