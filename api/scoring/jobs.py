"""Postgres-backed jobs. The row is committed with the decision that caused it."""

import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Prefetch
from django.utils import timezone

from common.ids import uuid7
from scoring.base import JobStatus, JobType, ModelStatus
from scoring.constants import (
    MODEL_DELAYS_SECONDS,
    MODEL_MAX_ATTEMPTS,
    WEBHOOK_DELAYS_SECONDS,
    WEBHOOK_MAX_ATTEMPTS,
    WEBHOOK_TIMEOUT_SECONDS,
)
from scoring.model_client import ModelScore, ModelUnavailable, predict
from scoring.models import Job, RuleHit, Transaction
from scoring.webhooks import deliver

logger = logging.getLogger(__name__)


def enqueue_webhook(api_key, event_type, data):
    event = {
        "id": str(uuid7()),
        "type": event_type,
        "created_at": timezone.now().isoformat().replace("+00:00", "Z"),
        "data": data,
    }
    Job.is_active.create(
        api_key=api_key,
        job_type=JobType.DELIVER_WEBHOOK,
        payload={"url": api_key.webhook_url, "event": event},
        run_at=timezone.now(),
        status=JobStatus.PENDING,
    )


def enqueue_model_retry(txn):
    Job.is_active.create(
        api_key=txn.api_key,
        job_type=JobType.SCORE_MODEL,
        payload={"transaction_id": str(txn.id)},
        run_at=timezone.now(),
        status=JobStatus.PENDING,
    )


def run_due_jobs():
    job = _claim()
    if job is None:
        return False
    if job.job_type == JobType.SCORE_MODEL:
        process_score_job(job)
    else:
        process_webhook_job(job)
    return True


def process_score_job(job):
    txn = (
        Transaction.is_active.select_related("api_key")
        .prefetch_related(Prefetch("rule_hits", queryset=RuleHit.is_active.order_by("id")))
        .get(pk=job.payload["transaction_id"])
    )
    if txn.model_status == ModelStatus.SCORED:
        _done(job)
        return
    result = predict(
        settings.SCORING_MODEL_URL,
        {
            "amount": float(txn.amount),
            "currency": txn.currency,
            "sender_account": txn.sender_account,
            "receiver_account": txn.receiver_account,
        },
        settings.MODEL_WORKER_TIMEOUT_SECONDS,
    )
    if isinstance(result, ModelUnavailable):
        _retry_or_fail(job, result.reason, MODEL_DELAYS_SECONDS, MODEL_MAX_ATTEMPTS)
        return
    if isinstance(result, ModelScore):
        from scoring.services import apply_model_result

        apply_model_result(txn, result)
    _done(job)


def process_webhook_job(job):
    outcome, error = deliver(
        job.payload["url"],
        job.api_key.webhook_secret,
        job.payload["event"],
        timeout=WEBHOOK_TIMEOUT_SECONDS,
    )
    if outcome is True:
        _done(job)
        return
    if outcome is None:
        job.status = JobStatus.FAILED
        job.last_error = error
        job.save(update_fields=["status", "last_error"])
        return
    _retry_or_fail(job, error, WEBHOOK_DELAYS_SECONDS, WEBHOOK_MAX_ATTEMPTS)


def _claim():
    with transaction.atomic():
        job = (
            Job.is_active.select_for_update(skip_locked=True)
            .select_related("api_key")
            .filter(status=JobStatus.PENDING, run_at__lte=timezone.now())
            .order_by("run_at")
            .first()
        )
        if job is None:
            return None
        job.status = JobStatus.RUNNING
        job.attempts += 1
        job.save(update_fields=["status", "attempts"])
        return job


def _done(job):
    job.status = JobStatus.DONE
    job.last_error = ""
    job.save(update_fields=["status", "last_error"])


def _retry_or_fail(job, error, delays, max_attempts):
    job.last_error = error
    if job.attempts >= max_attempts:
        job.status = JobStatus.FAILED
        job.save(update_fields=["status", "last_error"])
        logger.info("job_failed job_id=%s job_type=%s error=%s", job.id, job.job_type, error)
        return
    index = max(job.attempts - 1, 0)
    delay = delays[min(index, len(delays) - 1)]
    job.status = JobStatus.PENDING
    job.run_at = timezone.now() + timedelta(seconds=delay)
    job.save(update_fields=["status", "last_error", "run_at"])
