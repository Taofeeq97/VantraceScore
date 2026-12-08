from django.contrib import admin

from scoring.models import (
    ApiKey,
    BlocklistEntry,
    DecisionEvent,
    IdempotencyRecord,
    Job,
    Rule,
    RuleHit,
    Transaction,
    UsageCounter,
)

admin.site.site_header = "Vantrace scoring"
admin.site.site_title = "Vantrace scoring"


@admin.register(ApiKey)
class ApiKeyAdmin(admin.ModelAdmin):
    list_display = ("prefix", "plan", "rate_limit_per_minute", "webhook_url", "created_at")
    search_fields = ("prefix",)
    exclude = ("key_hash",)


@admin.register(Rule)
class RuleAdmin(admin.ModelAdmin):
    list_display = ("code", "api_key", "enabled", "outcome")
    list_filter = ("enabled", "code")


@admin.register(BlocklistEntry)
class BlocklistEntryAdmin(admin.ModelAdmin):
    list_display = ("account", "api_key", "created_at")
    search_fields = ("account",)


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "api_key",
        "amount",
        "currency",
        "decision",
        "model_status",
        "risk_score",
        "created_at",
    )
    list_filter = ("decision", "model_status", "currency")
    search_fields = ("sender_account", "receiver_account")


@admin.register(RuleHit)
class RuleHitAdmin(admin.ModelAdmin):
    list_display = ("transaction", "code", "outcome", "created_at")
    list_filter = ("code", "outcome")


@admin.register(DecisionEvent)
class DecisionEventAdmin(admin.ModelAdmin):
    list_display = ("transaction", "decision", "model_status", "created_at")
    list_filter = ("decision", "model_status")


@admin.register(IdempotencyRecord)
class IdempotencyRecordAdmin(admin.ModelAdmin):
    list_display = ("idempotency_key", "api_key", "status", "status_code", "transaction", "started_at")
    search_fields = ("idempotency_key",)


@admin.register(UsageCounter)
class UsageCounterAdmin(admin.ModelAdmin):
    list_display = ("api_key", "month", "transaction_count")


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ("job_type", "api_key", "status", "attempts", "run_at")
    list_filter = ("job_type", "status")
