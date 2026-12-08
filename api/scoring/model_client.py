"""One attempt against the mock scoring model. The caller chooses the timeout."""

from dataclasses import dataclass
from decimal import Decimal

import httpx


@dataclass(frozen=True)
class ModelScore:
    risk_score: Decimal
    decision: str
    model_version: str


@dataclass(frozen=True)
class ModelUnavailable:
    reason: str


def predict(base_url, payload, timeout):
    url = f"{base_url.rstrip('/')}/predict"
    try:
        response = httpx.post(url, json=payload, timeout=timeout)
    except httpx.TimeoutException:
        return ModelUnavailable("timeout")
    except httpx.HTTPError:
        return ModelUnavailable("connection_error")

    if response.status_code != 200:
        return ModelUnavailable(f"http_{response.status_code}")
    try:
        body = response.json()
        return ModelScore(
            risk_score=Decimal(str(body["risk_score"])),
            decision=body["decision"],
            model_version=body["model_version"],
        )
    except (KeyError, TypeError, ValueError):
        return ModelUnavailable("bad_response")
