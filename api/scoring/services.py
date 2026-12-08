"""Scoring use case.

Order: claim the idempotency row, reserve the velocity slot, call the model
once, then commit the decision with usage and the webhook outbox.
"""

import hashlib
import json
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.db.models import F
from django.utils import timezone

from scoring.base import Decision, IdempotencyStatus, ModelStatus
from scoring.constants import (
    API_KEY_PREFIX,
    API_KEY_PREFIX_LENGTH,
    DEFAULT_RULES,
    KEY_PREFIX_ATTEMPTS,
    RESPONSE_IDEMPOTENCY_CONFLICT,
    RESPONSE_IDEMPOTENCY_IN_PROGRESS,
    VELOCITY_WINDOW_SECONDS,
    WEBHOOK_SECRET_PREFIX,
)
from scoring.decisions import decide
from scoring.model_client import ModelScore, predict
from scoring.models import (
    ApiKey,
    BlocklistEntry,
    DecisionEvent,
    IdempotencyRecord,
    Rule,
    RuleHit,
    Transaction,
    UsageCounter,
)
from scoring.rules import evaluate_rules

logger = logging.getLogger(__name__)


class ScoreOutcome:
    def __init__(self, body, status_code):
        self.body = body
        self.status_code = status_code


class RequestRejected(Exception):
    def __init__(self, code, message, status):
        self.code = code
        self.message = message
        self.status = status


def issue_api_key(plan, webhook_url):
    raw_key, prefix, key_hash = _new_api_key()
    webhook_secret = WEBHOOK_SECRET_PREFIX + secrets.token_urlsafe(32)
    limit = settings.PLAN_RATE_LIMITS[plan]
    with transaction.atomic():
        api_key = ApiKey.is_active.create(
            prefix=prefix,
            key_hash=key_hash,
            plan=plan,
            rate_limit_per_minute=limit,
            webhook_url=webhook_url or "",
            webhook_secret=webhook_secret,
        )
        stamped_at = timezone.now()
        Rule.is_active.bulk_create(
            [
                Rule(
                    api_key=api_key,
                    code=item["code"],
                    outcome=item["outcome"],
                    parameters=dict(item["parameters"]),
                    enabled=True,
                    created_at=stamped_at,
                    updated_at=stamped_at,
                )
                for item in DEFAULT_RULES
            ]
        )
    logger.info("api_key_created key_prefix=%s plan=%s", prefix, plan)
    return {
        "api_key": raw_key,
        "plan": plan,
        "rate_limit_per_minute": limit,
        "webhook_url": webhook_url or "",
        "webhook_secret": webhook_secret,
    }


def score_transaction(api_key, fields, idempotency_key):
    started = timezone.now()
    claimed = _claim(api_key, idempotency_key, _request_hash(fields))
    if isinstance(claimed, ScoreOutcome):
        return claimed

    record = claimed
    if record.transaction_id is None:
        txn = _reserve(api_key, record, fields)
    else:
        txn = record.transaction
        if txn.model_status != ModelStatus.PENDING:
            body = transaction_body(txn)
            _mark_completed(record, body)
            return ScoreOutcome(body, 200)

    result = predict(
        settings.SCORING_MODEL_URL,
        _model_payload(txn),
        settings.MODEL_SYNC_TIMEOUT_SECONDS,
    )
    body = _finish(record, txn, result)
    elapsed_ms = int((timezone.now() - started).total_seconds() * 1000)
    logger.info(
        "transaction_scored transaction_id=%s key_prefix=%s model_status=%s decision=%s latency_ms=%s",
        txn.id,
        api_key.prefix,
        txn.model_status,
        txn.decision,
        elapsed_ms,
    )
    return ScoreOutcome(body, 201)


def apply_model_result(txn, model_result):
    """Worker path. Fills in a score that missed the request budget."""
    if txn.model_status == ModelStatus.SCORED:
        return
    hits = list(RuleHit.is_active.filter(transaction=txn).order_by("id"))
    previous = txn.decision
    final = decide([hit.outcome for hit in hits], model_result.decision)
    with transaction.atomic():
        txn.risk_score = model_result.risk_score
        txn.model_decision = model_result.decision
        txn.model_version = model_result.model_version
        txn.model_status = ModelStatus.SCORED
        txn.decision = final
        txn.save(
            update_fields=[
                "risk_score",
                "model_decision",
                "model_version",
                "model_status",
                "decision",
            ]
        )
        DecisionEvent.is_active.create(
            transaction=txn,
            decision=final,
            model_status=ModelStatus.SCORED,
            reason=_reason(hits, ModelStatus.SCORED, model_result.decision, final),
        )
        if final != previous and txn.api_key.webhook_url:
            from scoring.jobs import enqueue_webhook

            enqueue_webhook(
                txn.api_key,
                "transaction.updated",
                transaction_body(txn, hits=hits),
            )


def transaction_body(txn, *, include_events=False, hits=None):
    if hits is None:
        hits = list(RuleHit.is_active.filter(transaction=txn).order_by("id"))
    body = {
        "id": str(txn.id),
        "amount": f"{txn.amount:.2f}",
        "currency": txn.currency,
        "sender_account": txn.sender_account,
        "receiver_account": txn.receiver_account,
        "risk_score": None if txn.risk_score is None else f"{txn.risk_score:.4f}",
        "model_decision": txn.model_decision or None,
        "model_version": txn.model_version or None,
        "model_status": txn.model_status,
        "rules_fired": [
            {"code": hit.code, "outcome": hit.outcome, "snapshot": hit.snapshot} for hit in hits
        ],
        "decision": txn.decision,
    }
    if include_events:
        body["events"] = [
            {
                "decision": event.decision,
                "model_status": event.model_status,
                "reason": event.reason,
                "created_at": _iso(event.created_at),
            }
            for event in DecisionEvent.is_active.filter(transaction=txn).order_by("id")
        ]
    return body


def _replay_body(record):
    """A finished key returns the live row once the worker has stored a score."""
    txn = record.transaction
    if txn is not None and txn.model_status == ModelStatus.SCORED:
        return transaction_body(txn)
    return record.response_body


def _claim(api_key, idempotency_key, request_hash):
    now = timezone.now()
    try:
        with transaction.atomic():
            return IdempotencyRecord.is_active.create(
                api_key=api_key,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                status=IdempotencyStatus.IN_PROGRESS,
                started_at=now,
            )
    except IntegrityError:
        record = IdempotencyRecord.is_active.select_related("transaction").get(
            api_key=api_key,
            idempotency_key=idempotency_key,
        )
    if record.request_hash != request_hash:
        raise RequestRejected(
            RESPONSE_IDEMPOTENCY_CONFLICT,
            "This idempotency key was already used with a different request.",
            409,
        )
    if record.status == IdempotencyStatus.COMPLETED:
        return ScoreOutcome(_replay_body(record), 200)
    lock_for = timedelta(seconds=settings.IDEMPOTENCY_LOCK_SECONDS)
    if now - record.started_at < lock_for:
        raise RequestRejected(
            RESPONSE_IDEMPOTENCY_IN_PROGRESS,
            "A request with this idempotency key is already in progress.",
            409,
        )
    updated = IdempotencyRecord.is_active.filter(
        pk=record.pk,
        status=IdempotencyStatus.IN_PROGRESS,
        started_at=record.started_at,
    ).update(started_at=now)
    if not updated:
        raise RequestRejected(
            RESPONSE_IDEMPOTENCY_IN_PROGRESS,
            "A request with this idempotency key is already in progress.",
            409,
        )
    record.started_at = now
    return record


def _reserve(api_key, record, fields):
    rules = [
        {
            "code": rule.code,
            "enabled": rule.enabled,
            "outcome": rule.outcome,
            "parameters": rule.parameters,
        }
        for rule in Rule.is_active.filter(api_key=api_key)
    ]
    window_seconds = VELOCITY_WINDOW_SECONDS
    for rule in rules:
        if rule["code"] == "sender_velocity":
            window_seconds = int(rule["parameters"].get("window_seconds", VELOCITY_WINDOW_SECONDS))

    with transaction.atomic():
        _lock_sender(api_key.id, fields["sender_account"])
        cutoff = timezone.now() - timedelta(seconds=window_seconds)
        existing = Transaction.is_active.filter(
            api_key=api_key,
            sender_account=fields["sender_account"],
            created_at__gte=cutoff,
        ).count()
        listed = BlocklistEntry.is_active.filter(
            api_key=api_key,
            account=fields["receiver_account"],
        ).exists()
        txn = Transaction.is_active.create(
            api_key=api_key,
            amount=fields["amount"],
            currency=fields["currency"],
            sender_account=fields["sender_account"],
            receiver_account=fields["receiver_account"],
            model_status=ModelStatus.PENDING,
            decision=Decision.PENDING,
        )
        hits = evaluate_rules(
            rules,
            amount=fields["amount"],
            currency=fields["currency"],
            velocity_place=existing + 1,
            receiver_listed=listed,
            receiver_account=fields["receiver_account"],
        )
        stamped_at = timezone.now()
        RuleHit.is_active.bulk_create(
            [
                RuleHit(
                    transaction=txn,
                    code=hit.code,
                    outcome=hit.outcome,
                    snapshot=hit.snapshot,
                    created_at=stamped_at,
                    updated_at=stamped_at,
                )
                for hit in hits
            ]
        )
        record.transaction = txn
        record.save(update_fields=["transaction"])
    return txn


def _finish(record, txn, model_result):
    hits = list(RuleHit.is_active.filter(transaction=txn).order_by("id"))
    outcomes = [hit.outcome for hit in hits]
    if isinstance(model_result, ModelScore):
        model_status = ModelStatus.SCORED
        model_decision = model_result.decision
        final = decide(outcomes, model_decision)
        risk_score = model_result.risk_score
        model_version = model_result.model_version
        retry_model = False
    else:
        model_status = ModelStatus.UNAVAILABLE
        model_decision = None
        final = decide(outcomes, None)
        risk_score = None
        model_version = ""
        retry_model = True

    with transaction.atomic():
        txn.model_status = model_status
        txn.model_decision = model_decision or ""
        txn.model_version = model_version
        txn.risk_score = risk_score
        txn.decision = final
        txn.save(
            update_fields=[
                "model_status",
                "model_decision",
                "model_version",
                "risk_score",
                "decision",
            ]
        )
        DecisionEvent.is_active.create(
            transaction=txn,
            decision=final,
            model_status=model_status,
            reason=_reason(hits, model_status, model_decision, final),
        )
        _increment_usage(txn.api_key)
        body = transaction_body(txn, hits=hits)
        _mark_completed(record, body)
        from scoring.jobs import enqueue_model_retry
        from scoring.jobs import enqueue_webhook

        if txn.api_key.webhook_url:
            enqueue_webhook(txn.api_key, "transaction.scored", body)
        if retry_model:
            enqueue_model_retry(txn)
    return body


def _mark_completed(record, body):
    record.status = IdempotencyStatus.COMPLETED
    record.status_code = 201
    record.response_body = body
    record.save(update_fields=["status", "status_code", "response_body"])


def _increment_usage(api_key):
    month = timezone.now().strftime("%Y-%m")
    try:
        with transaction.atomic():
            counter, _created = UsageCounter.is_active.get_or_create(
                api_key=api_key,
                month=month,
                defaults={"transaction_count": 0},
            )
    except IntegrityError:
        counter = UsageCounter.is_active.get(api_key=api_key, month=month)
    UsageCounter.is_active.filter(pk=counter.pk).update(transaction_count=F("transaction_count") + 1)


def _lock_sender(api_key_id, sender):
    """Held only until this transaction commits, which is before the model call."""
    digest = hashlib.sha256(f"{api_key_id}:{sender}".encode()).digest()
    key_1 = int.from_bytes(digest[:4], "big", signed=True)
    key_2 = int.from_bytes(digest[4:8], "big", signed=True)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [key_1, key_2])


def _model_payload(txn):
    return {
        "amount": float(txn.amount),
        "currency": txn.currency,
        "sender_account": txn.sender_account,
        "receiver_account": txn.receiver_account,
    }


def _request_hash(fields):
    payload = {
        "amount": f"{fields['amount']:.2f}",
        "currency": fields["currency"],
        "sender_account": fields["sender_account"],
        "receiver_account": fields["receiver_account"],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _new_api_key():
    for _attempt in range(KEY_PREFIX_ATTEMPTS):
        raw_key = API_KEY_PREFIX + secrets.token_urlsafe(32)
        prefix = raw_key[:API_KEY_PREFIX_LENGTH]
        if not ApiKey.all_objects.filter(prefix=prefix).exists():
            digest = hashlib.sha256(raw_key.encode()).hexdigest()
            return raw_key, prefix, digest
    raise RuntimeError("Could not allocate an API key prefix.")


def _reason(hits, model_status, model_decision, final):
    fired = ", ".join(f"{hit.code}={hit.outcome}" for hit in hits) or "none"
    if model_status == ModelStatus.SCORED:
        return f"Rules fired: {fired}. Model {model_decision}. Final {final}."
    return f"Rules fired: {fired}. Model unavailable. Final {final}."


def _iso(value):
    return value.isoformat().replace("+00:00", "Z")
