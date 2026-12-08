from django.db import models

from scoring.base import (
    Decision,
    IdempotencyStatus,
    IsActiveManager,
    IsActiveQuerySet,
    JobStatus,
    JobType,
    ModelStatus,
    Plan,
    UUID7Model,
)
from scoring.constants import ACCOUNT_MAX_LENGTH, API_KEY_PREFIX_LENGTH, IDEMPOTENCY_KEY_MAX_LENGTH



class ApiKey(UUID7Model):
    prefix = models.CharField(max_length=API_KEY_PREFIX_LENGTH, unique=True)
    key_hash = models.CharField(max_length=64)
    plan = models.CharField(max_length=16, choices=Plan.choices)
    rate_limit_per_minute = models.PositiveIntegerField()
    webhook_url = models.URLField(max_length=500, blank=True, default="")
    webhook_secret = models.CharField(max_length=80)


class Rule(UUID7Model):
    api_key = models.ForeignKey(ApiKey, on_delete=models.CASCADE, related_name="rules")
    code = models.CharField(max_length=64)
    enabled = models.BooleanField(default=True)
    outcome = models.CharField(max_length=16)
    parameters = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["api_key", "code"], name="uniq_rule_per_key"),
        ]


class BlocklistEntry(UUID7Model):
    api_key = models.ForeignKey(ApiKey, on_delete=models.CASCADE, related_name="blocklist")
    account = models.CharField(max_length=ACCOUNT_MAX_LENGTH)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["api_key", "account"],
                condition=models.Q(is_deleted=False),
                name="uniq_blocklist_account",
            ),
        ]


class TransactionQuerySet(IsActiveQuerySet):
    def for_key(self, api_key):
        return self.filter(api_key=api_key).exclude(model_status=ModelStatus.PENDING)


class Transaction(UUID7Model):
    api_key = models.ForeignKey(ApiKey, on_delete=models.CASCADE, related_name="transactions")
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    currency = models.CharField(max_length=3)
    sender_account = models.CharField(max_length=ACCOUNT_MAX_LENGTH)
    receiver_account = models.CharField(max_length=ACCOUNT_MAX_LENGTH)
    model_status = models.CharField(max_length=16, choices=ModelStatus.choices)
    risk_score = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    model_decision = models.CharField(max_length=16, blank=True, default="")
    model_version = models.CharField(max_length=32, blank=True, default="")
    decision = models.CharField(max_length=16, choices=Decision.choices)

    is_active = IsActiveManager.from_queryset(TransactionQuerySet)()

    class Meta:
        indexes = [
            models.Index(
                fields=["api_key", "sender_account", "created_at"],
                name="txn_sender_window_idx",
            ),
            models.Index(fields=["api_key", "created_at"], name="txn_key_created_idx"),
        ]


class RuleHit(UUID7Model):
    transaction = models.ForeignKey(
        Transaction,
        on_delete=models.CASCADE,
        related_name="rule_hits",
    )
    code = models.CharField(max_length=64)
    outcome = models.CharField(max_length=16)
    snapshot = models.JSONField(default=dict)

    class Meta:
        indexes = [
            models.Index(fields=["transaction", "code"], name="rulehit_txn_code_idx"),
        ]


class DecisionEvent(UUID7Model):
    transaction = models.ForeignKey(
        Transaction,
        on_delete=models.CASCADE,
        related_name="events",
    )
    decision = models.CharField(max_length=16)
    model_status = models.CharField(max_length=16)
    reason = models.TextField()

    class Meta:
        indexes = [
            models.Index(fields=["transaction", "created_at"], name="event_txn_created_idx"),
        ]


class IdempotencyRecord(UUID7Model):
    api_key = models.ForeignKey(ApiKey, on_delete=models.CASCADE, related_name="idempotency_records")
    idempotency_key = models.CharField(max_length=IDEMPOTENCY_KEY_MAX_LENGTH)
    request_hash = models.CharField(max_length=64)
    status = models.CharField(max_length=16, choices=IdempotencyStatus.choices)
    status_code = models.PositiveSmallIntegerField(null=True, blank=True)
    response_body = models.JSONField(null=True, blank=True)
    transaction = models.ForeignKey(
        Transaction,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="idempotency_records",
    )
    started_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["api_key", "idempotency_key"],
                name="uniq_idempotency_key",
            ),
        ]


class UsageCounter(UUID7Model):
    api_key = models.ForeignKey(ApiKey, on_delete=models.CASCADE, related_name="usage_counters")
    month = models.CharField(max_length=7)
    transaction_count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["api_key", "month"], name="uniq_usage_month"),
        ]


class Job(UUID7Model):
    api_key = models.ForeignKey(ApiKey, on_delete=models.CASCADE, related_name="jobs")
    job_type = models.CharField(max_length=32, choices=JobType.choices)
    payload = models.JSONField(default=dict)
    run_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=16, choices=JobStatus.choices, default=JobStatus.PENDING)
    last_error = models.TextField(blank=True, default="")

    class Meta:
        indexes = [
            models.Index(fields=["status", "run_at"], name="job_due_idx"),
        ]
