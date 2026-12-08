from decimal import Decimal

from scoring.rules import evaluate_rules

_RULES = [
    {
        "code": "high_amount",
        "enabled": True,
        "outcome": "review",
        "parameters": {"threshold": "5000000", "currency": "NGN"},
    },
    {
        "code": "sender_velocity",
        "enabled": True,
        "outcome": "review",
        "parameters": {"max_count": 5, "window_seconds": 600},
    },
    {
        "code": "receiver_blocklist",
        "enabled": True,
        "outcome": "decline",
        "parameters": {},
    },
]


def _hits(**overrides):
    context = {
        "amount": Decimal("100.00"),
        "currency": "NGN",
        "velocity_place": 1,
        "receiver_listed": False,
        "receiver_account": "9876543210",
    }
    context.update(overrides)
    return evaluate_rules(_RULES, **context)


def test_amount_threshold_is_exclusive_and_currency_specific():
    assert _hits(amount=Decimal("5000000.00")) == []
    fired = _hits(amount=Decimal("5000000.01"))
    assert [hit.code for hit in fired] == ["high_amount"]
    assert _hits(amount=Decimal("6000000.00"), currency="USD") == []


def test_disabled_amount_rule_does_not_fire():
    rules = [dict(rule) for rule in _RULES]
    rules[0] = {**rules[0], "enabled": False}
    hits = evaluate_rules(
        rules,
        amount=Decimal("9000000.00"),
        currency="NGN",
        velocity_place=1,
        receiver_listed=False,
        receiver_account="1",
    )
    assert hits == []


def test_sixth_place_fires_velocity_and_fifth_does_not():
    assert _hits(velocity_place=5) == []
    fired = _hits(velocity_place=6)
    assert [hit.code for hit in fired] == ["sender_velocity"]


def test_blocklist_declines():
    fired = _hits(receiver_listed=True)
    assert fired[0].outcome == "decline"
    assert fired[0].snapshot == {"account": "9876543210"}
