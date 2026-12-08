from decimal import Decimal

import httpx

from scoring.model_client import ModelScore, ModelUnavailable, predict
from scoring.webhooks import sign


def test_predict_reports_timeout_and_passes_the_budget(monkeypatch):
    seen = {}

    def boom(*args, **kwargs):
        seen["timeout"] = kwargs.get("timeout")
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr("scoring.model_client.httpx.post", boom)
    result = predict("http://scoring-model:8001", {"amount": 1}, 0.1)

    assert isinstance(result, ModelUnavailable)
    assert result.reason == "timeout"
    assert seen["timeout"] == 0.1


def test_predict_returns_the_model_score(monkeypatch):
    class Response:
        status_code = 200

        def json(self):
            return {"risk_score": 0.4127, "decision": "approve", "model_version": "v1.3.0"}

    monkeypatch.setattr("scoring.model_client.httpx.post", lambda *args, **kwargs: Response())
    result = predict("http://scoring-model:8001", {"amount": 1}, 5)

    assert isinstance(result, ModelScore)
    assert result.risk_score == Decimal("0.4127")
    assert result.decision == "approve"
    assert result.model_version == "v1.3.0"


def test_webhook_signature_is_hmac_of_timestamp_and_body():
    import hashlib
    import hmac

    body = b'{"id":"evt"}'
    digest = hmac.new(b"whsec_test", b"1700000000." + body, hashlib.sha256).hexdigest()
    assert sign("whsec_test", "1700000000", body) == f"v1={digest}"
