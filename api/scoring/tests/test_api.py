from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from scoring.constants import API_KEY_PREFIX_LENGTH, RESPONSE_MISSING_IDEMPOTENCY_KEY, RESPONSE_OK
from scoring.model_client import ModelScore, ModelUnavailable
from scoring.models import ApiKey, Transaction

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def approve(monkeypatch):
    def fake_predict(url, payload, timeout):
        return ModelScore(risk_score=Decimal("0.4127"), decision="approve", model_version="v1.3.0")

    monkeypatch.setattr("scoring.services.predict", fake_predict)


def _create_key(client, **extra):
    payload = {"plan": "starter", **extra}
    response = client.post("/v1/api-keys", payload, format="json")
    assert response.status_code == 201, response.content
    return response.json()["data"]


def _auth(client, raw_key):
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw_key}")


def _score(client, idempotency_key, **overrides):
    body = {
        "amount": "250000.00",
        "currency": "NGN",
        "sender_account": "0123456789",
        "receiver_account": "9876543210",
    }
    body.update(overrides)
    return client.post(
        "/v1/transactions",
        body,
        format="json",
        HTTP_IDEMPOTENCY_KEY=idempotency_key,
    )


def test_missing_and_bad_keys_are_rejected(client, approve):
    issued = _create_key(client)
    response = _score(client, "k1")
    assert response.status_code == 401

    _auth(client, "vt_test_not-a-real-key")
    response = _score(client, "k1")
    assert response.status_code == 401

    _auth(client, issued["api_key"])
    response = client.post(
        "/v1/transactions",
        {
            "amount": "10.00",
            "currency": "NGN",
            "sender_account": "0123456789",
            "receiver_account": "9876543210",
        },
        format="json",
    )
    assert response.status_code == 400
    assert response.json()["response_code"] == RESPONSE_MISSING_IDEMPOTENCY_KEY.number


def test_scored_payment_returns_the_model_decision(client, approve):
    issued = _create_key(client)
    _auth(client, issued["api_key"])
    response = _score(client, "pay-1")
    assert response.status_code == 201
    body = response.json()
    assert body["message"] == "Request completed."
    assert body["response_code"] == RESPONSE_OK.number
    assert body["data"]["decision"] == "approve"
    assert body["data"]["model_status"] == "scored"
    assert body["data"]["risk_score"] == "0.4127"
    assert body["data"]["model_version"] == "v1.3.0"
    assert body["data"]["rules_fired"] == []


def test_amount_must_be_a_string(client, approve):
    issued = _create_key(client)
    _auth(client, issued["api_key"])
    response = client.post(
        "/v1/transactions",
        {
            "amount": 250000,
            "currency": "NGN",
            "sender_account": "0123456789",
            "receiver_account": "9876543210",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="num",
    )
    assert response.status_code == 422


def test_idempotent_replay_does_not_score_or_bill_twice(client, approve):
    issued = _create_key(client)
    _auth(client, issued["api_key"])
    first = _score(client, "same")
    second = _score(client, "same")
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json() == first.json()
    assert Transaction.is_active.count() == 1

    usage = client.get("/v1/usage")
    assert usage.json()["data"]["transaction_count"] == 1

    conflict = _score(client, "same", amount="11.00")
    assert conflict.status_code == 409
    assert Transaction.is_active.count() == 1


def test_high_amount_and_blocklist_and_a_disabled_rule(client, approve):
    issued = _create_key(client)
    _auth(client, issued["api_key"])

    under = _score(client, "under", amount="5000000.00")
    assert under.json()["data"]["decision"] == "approve"

    over = _score(client, "over", amount="5000000.01", sender_account="222")
    assert over.json()["data"]["decision"] == "review"
    assert over.json()["data"]["rules_fired"][0]["code"] == "high_amount"

    other_currency = _score(client, "usd", amount="6000000.00", currency="USD", sender_account="333")
    assert other_currency.json()["data"]["decision"] == "approve"

    client.patch(
        "/v1/rules/high_amount",
        {"enabled": False},
        format="json",
    )
    disabled = _score(client, "disabled", amount="9000000.00", sender_account="444")
    assert disabled.json()["data"]["rules_fired"] == []
    assert disabled.json()["data"]["decision"] == "approve"

    client.patch(
        "/v1/rules/high_amount",
        {"enabled": True, "parameters": {"threshold": "10000000", "currency": "NGN"}},
        format="json",
    )
    raised = _score(client, "raised", amount="6000000.00", sender_account="555")
    assert raised.json()["data"]["rules_fired"] == []

    listed = client.post("/v1/blocklist", {"account": "999"}, format="json")
    assert listed.status_code == 201
    blocked = _score(client, "blocked", receiver_account="999", sender_account="666")
    assert blocked.json()["data"]["decision"] == "decline"
    assert blocked.json()["data"]["model_decision"] == "approve"


def test_velocity_window(client, approve):
    issued = _create_key(client)
    _auth(client, issued["api_key"])
    for index in range(5):
        response = _score(client, f"v{index}")
        assert response.json()["data"]["decision"] == "approve"
    sixth = _score(client, "v6")
    assert sixth.json()["data"]["decision"] == "review"
    assert any(hit["code"] == "sender_velocity" for hit in sixth.json()["data"]["rules_fired"])

    other_sender = _score(client, "other", sender_account="0001112223")
    assert other_sender.json()["data"]["decision"] == "approve"

    Transaction.is_active.filter(sender_account="0123456789").update(
        created_at=timezone.now() - timedelta(minutes=11)
    )
    later = _score(client, "later")
    assert later.json()["data"]["decision"] == "approve"


def test_model_timeout_still_decides(client, monkeypatch):
    def unavailable(url, payload, timeout):
        return ModelUnavailable("timeout")

    monkeypatch.setattr("scoring.services.predict", unavailable)
    issued = _create_key(client)
    _auth(client, issued["api_key"])
    response = _score(client, "slow")
    assert response.status_code == 201
    assert response.json()["data"]["model_status"] == "unavailable"
    assert response.json()["data"]["risk_score"] is None
    assert response.json()["data"]["decision"] == "review"

    client.post("/v1/blocklist", {"account": "9876543210"}, format="json")
    blocked = _score(client, "slow-blocked", sender_account="888")
    assert blocked.json()["data"]["decision"] == "decline"
    assert blocked.json()["data"]["model_status"] == "unavailable"


def test_rate_limit_uses_the_key_allowance(client, approve):
    issued = _create_key(client)
    ApiKey.is_active.filter(prefix=issued["api_key"][:API_KEY_PREFIX_LENGTH]).update(
        rate_limit_per_minute=2
    )
    _auth(client, issued["api_key"])
    assert _score(client, "r1").status_code == 201
    assert _score(client, "r2").status_code == 201
    limited = _score(client, "r3")
    assert limited.status_code == 429
    assert limited["Retry-After"]
    assert Transaction.is_active.count() == 2


def test_transaction_list_is_paginated_and_prefetches_hits(client, approve):
    issued = _create_key(client)
    _auth(client, issued["api_key"])
    for index in range(3):
        _score(client, f"p{index}", sender_account=f"acct{index}")
    page = client.get("/v1/transactions?page_size=2")
    body = page.json()
    assert body["response_code"] == RESPONSE_OK.number
    assert body["data"]["count"] == 3
    assert body["data"]["pages"] == 2
    assert len(body["data"]["results"]) == 2

    detail = client.get(f"/v1/transactions/{body['data']['results'][0]['id']}")
    assert detail.status_code == 200
    assert "events" in detail.json()["data"]


def test_soft_deleted_blocklist_entry_is_hidden(client, approve):
    issued = _create_key(client)
    _auth(client, issued["api_key"])
    assert client.post("/v1/blocklist", {"account": "999"}, format="json").status_code == 201
    blocked = _score(client, "blocked", receiver_account="999", sender_account="111")
    assert blocked.json()["data"]["decision"] == "decline"

    assert client.delete("/v1/blocklist/999").status_code == 204
    assert client.get("/v1/blocklist").json()["data"]["count"] == 0
    released = _score(client, "released", receiver_account="999", sender_account="222")
    assert released.json()["data"]["decision"] == "approve"

    again = client.post("/v1/blocklist", {"account": "999"}, format="json")
    assert again.status_code == 201
    reblocked = _score(client, "reblocked", receiver_account="999", sender_account="333")
    assert reblocked.json()["data"]["decision"] == "decline"
