from decimal import Decimal

import pytest
from django.utils import timezone

from scoring.base import JobStatus, JobType
from scoring.constants import API_KEY_PREFIX_LENGTH
from scoring.jobs import process_score_job, process_webhook_job
from scoring.model_client import ModelScore
from scoring.models import ApiKey, Job, Transaction
from scoring.services import issue_api_key, score_transaction

pytestmark = pytest.mark.django_db


def _unavailable(url, payload, timeout):
    from scoring.model_client import ModelUnavailable

    return ModelUnavailable("timeout")


def test_later_score_can_change_only_a_timeout_review(monkeypatch):
    monkeypatch.setattr("scoring.services.predict", _unavailable)
    issued = issue_api_key("starter", "https://partner.example/hook")
    key = ApiKey.is_active.get(prefix=issued["api_key"][:API_KEY_PREFIX_LENGTH])
    outcome = score_transaction(
        key,
        {
            "amount": Decimal("10.00"),
            "currency": "NGN",
            "sender_account": "0123456789",
            "receiver_account": "9876543210",
        },
        "late-1",
    )
    assert outcome.body["decision"] == "review"
    waiting = score_transaction(
        key,
        {
            "amount": Decimal("10.00"),
            "currency": "NGN",
            "sender_account": "0123456789",
            "receiver_account": "9876543210",
        },
        "late-1",
    )
    assert waiting.status_code == 200
    assert waiting.body["model_status"] == "unavailable"
    assert waiting.body["risk_score"] is None
    job = Job.is_active.get(job_type=JobType.SCORE_MODEL)
    job.attempts = 1
    job.status = JobStatus.RUNNING
    job.save(update_fields=["attempts", "status"])

    def approved(url, payload, timeout):
        return ModelScore(Decimal("0.4127"), "approve", "v1.3.0")

    monkeypatch.setattr("scoring.jobs.predict", approved)
    process_score_job(job)
    txn = Transaction.is_active.get()
    assert txn.decision == "approve"
    assert txn.model_status == "scored"
    updated = Job.is_active.filter(job_type=JobType.DELIVER_WEBHOOK, payload__event__type="transaction.updated")
    assert updated.exists()

    replay = score_transaction(
        key,
        {
            "amount": Decimal("10.00"),
            "currency": "NGN",
            "sender_account": "0123456789",
            "receiver_account": "9876543210",
        },
        "late-1",
    )
    assert replay.status_code == 200
    assert replay.body["decision"] == "approve"
    assert replay.body["model_status"] == "scored"
    assert replay.body["risk_score"] == "0.4127"
    assert replay.body["model_decision"] == "approve"
    assert replay.body["model_version"] == "v1.3.0"


def test_webhook_retries_http_500_and_stops_on_400(monkeypatch):
    issued = issue_api_key("growth", "https://partner.example/hook")
    key = ApiKey.is_active.get(prefix=issued["api_key"][:API_KEY_PREFIX_LENGTH])
    calls = {"n": 0}

    def flaky(url, secret, event, timeout):
        calls["n"] += 1
        if calls["n"] == 1:
            return False, "http_500"
        return True, ""

    monkeypatch.setattr("scoring.jobs.deliver", flaky)
    job = Job.is_active.create(
        api_key=key,
        job_type=JobType.DELIVER_WEBHOOK,
        payload={"url": key.webhook_url, "event": {"id": "evt", "type": "transaction.scored", "data": {}}},
        run_at=timezone.now(),
        attempts=1,
        status=JobStatus.RUNNING,
    )
    process_webhook_job(job)
    job.refresh_from_db()
    assert job.status == JobStatus.PENDING
    assert job.run_at > timezone.now()

    job.attempts = 2
    job.status = JobStatus.RUNNING
    job.save(update_fields=["attempts", "status"])
    process_webhook_job(job)
    job.refresh_from_db()
    assert job.status == JobStatus.DONE

    def rejected(url, secret, event, timeout):
        return None, "http_400"

    monkeypatch.setattr("scoring.jobs.deliver", rejected)
    bad = Job.is_active.create(
        api_key=key,
        job_type=JobType.DELIVER_WEBHOOK,
        payload={"url": key.webhook_url, "event": {"id": "evt2", "type": "transaction.scored", "data": {}}},
        run_at=timezone.now(),
        attempts=1,
        status=JobStatus.RUNNING,
    )
    process_webhook_job(bad)
    bad.refresh_from_db()
    assert bad.status == JobStatus.FAILED
    assert bad.attempts == 1
