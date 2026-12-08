from django.db import models
from django.utils import timezone

from common.ids import uuid7
from scoring.constants import (
    DECISION_APPROVE,
    DECISION_DECLINE,
    DECISION_PENDING,
    DECISION_REVIEW,
    IDEMPOTENCY_COMPLETED,
    IDEMPOTENCY_IN_PROGRESS,
    JOB_DELIVER_WEBHOOK,
    JOB_DONE,
    JOB_FAILED,
    JOB_PENDING,
    JOB_RUNNING,
    JOB_SCORE_MODEL,
    MODEL_STATUS_PENDING,
    MODEL_STATUS_SCORED,
    MODEL_STATUS_UNAVAILABLE,
    PLAN_GROWTH,
    PLAN_STARTER,
)


class Plan(models.TextChoices):
    STARTER = PLAN_STARTER, PLAN_STARTER
    GROWTH = PLAN_GROWTH, PLAN_GROWTH


class Decision(models.TextChoices):
    APPROVE = DECISION_APPROVE, DECISION_APPROVE
    REVIEW = DECISION_REVIEW, DECISION_REVIEW
    DECLINE = DECISION_DECLINE, DECISION_DECLINE
    PENDING = DECISION_PENDING, DECISION_PENDING


class ModelStatus(models.TextChoices):
    PENDING = MODEL_STATUS_PENDING, MODEL_STATUS_PENDING
    SCORED = MODEL_STATUS_SCORED, MODEL_STATUS_SCORED
    UNAVAILABLE = MODEL_STATUS_UNAVAILABLE, MODEL_STATUS_UNAVAILABLE


class IdempotencyStatus(models.TextChoices):
    IN_PROGRESS = IDEMPOTENCY_IN_PROGRESS, IDEMPOTENCY_IN_PROGRESS
    COMPLETED = IDEMPOTENCY_COMPLETED, IDEMPOTENCY_COMPLETED


class JobType(models.TextChoices):
    SCORE_MODEL = JOB_SCORE_MODEL, JOB_SCORE_MODEL
    DELIVER_WEBHOOK = JOB_DELIVER_WEBHOOK, JOB_DELIVER_WEBHOOK


class JobStatus(models.TextChoices):
    PENDING = JOB_PENDING, JOB_PENDING
    RUNNING = JOB_RUNNING, JOB_RUNNING
    DONE = JOB_DONE, JOB_DONE
    FAILED = JOB_FAILED, JOB_FAILED


class IsActiveQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_deleted=False)


class IsActiveManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(is_deleted=False)


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_deleted = models.BooleanField(default=False, db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    is_active = IsActiveManager()
    all_objects = models.Manager()

    class Meta:
        abstract = True
        default_manager_name = "is_active"
        base_manager_name = "all_objects"

    def soft_delete(self):
        now = timezone.now()
        self.is_deleted = True
        self.deleted_at = now
        self.save(update_fields=["is_deleted", "deleted_at", "updated_at"])

    def delete(self, using=None, keep_parents=False):
        self.soft_delete()

    def hard_delete(self, using=None, keep_parents=False):
        return super().delete(using=using, keep_parents=keep_parents)


class UUID7Model(TimeStampedModel):
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)

    class Meta:
        abstract = True
