import logging

import httpx
from django.conf import settings
from django.db import OperationalError, connection
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from common.pagination import StandardPagination
from common.response import api_error, api_response
from scoring.constants import (
    HEALTH_CHECK_TIMEOUT_SECONDS,
    IDEMPOTENCY_KEY_MAX_LENGTH,
    RESPONSE_BLOCKLIST_NOT_FOUND,
    RESPONSE_CREATED,
    RESPONSE_DATABASE_UNAVAILABLE,
    RESPONSE_INVALID_MONTH,
    RESPONSE_MISSING_IDEMPOTENCY_KEY,
    RESPONSE_OK,
    RESPONSE_RULE_NOT_FOUND,
    RESPONSE_TRANSACTION_NOT_FOUND,
)
from scoring.models import BlocklistEntry, Rule, Transaction, UsageCounter
from scoring.queries import explained_transactions
from scoring.rate_limiting import ApiKeyRateThrottle, SandboxCreationThrottle
from scoring.serializers import (
    ApiKeyResponseSerializer,
    BlocklistDataSerializer,
    BlocklistResponseSerializer,
    BlocklistSerializer,
    CreateApiKeySerializer,
    HealthResponseSerializer,
    RuleDataSerializer,
    RuleResponseSerializer,
    RuleUpdateSerializer,
    ScoreTransactionSerializer,
    TransactionDataSerializer,
    TransactionDetailSerializer,
    TransactionResponseSerializer,
    UsageResponseSerializer,
    validate_rule_parameters,
)
from scoring.services import RequestRejected, issue_api_key, score_transaction, transaction_body

logger = logging.getLogger(__name__)


def _page(name, child):
    return inline_serializer(
        name=name,
        fields={
            "message": serializers.CharField(),
            "response_code": serializers.IntegerField(),
            "data": inline_serializer(
                name=f"{name}Data",
                fields={
                    "count": serializers.IntegerField(),
                    "page": serializers.IntegerField(),
                    "pages": serializers.IntegerField(),
                    "results": child(many=True),
                },
            ),
        },
    )

_IDEMPOTENCY = OpenApiParameter(
    name="Idempotency-Key",
    type=str,
    location=OpenApiParameter.HEADER,
    required=True,
)


class PublicSchemaView(SpectacularAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]


class PublicSwaggerView(SpectacularSwaggerView):
    authentication_classes = []
    permission_classes = [AllowAny]


class HealthView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=HealthResponseSerializer)
    def get(self, request):
        try:
            connection.ensure_connection()
        except OperationalError:
            logger.warning("health_database_unavailable")
            return api_error(RESPONSE_DATABASE_UNAVAILABLE, "Database is unavailable.", 503)
        return api_response({"status": "ok", "model": _model_status()})


class CreateApiKeyView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [SandboxCreationThrottle]

    @extend_schema(request=CreateApiKeySerializer, responses={201: ApiKeyResponseSerializer})
    def post(self, request):
        serializer = CreateApiKeySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        body = issue_api_key(
            serializer.validated_data["plan"],
            serializer.validated_data.get("webhook_url", ""),
        )
        return api_response(body, status=201, code=RESPONSE_CREATED)


class TransactionListCreateView(APIView):
    throttle_classes = [ApiKeyRateThrottle]

    @extend_schema(
        operation_id="list_transactions",
        responses=_page("TransactionPage", TransactionDataSerializer),
    )
    def get(self, request):
        queryset = explained_transactions(request.auth)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response([transaction_body(txn) for txn in page])

    @extend_schema(
        operation_id="score_transaction",
        parameters=[_IDEMPOTENCY],
        request=ScoreTransactionSerializer,
        responses={201: TransactionResponseSerializer, 200: TransactionResponseSerializer},
    )
    def post(self, request):
        idempotency_key = request.headers.get("Idempotency-Key", "").strip()
        if not idempotency_key or len(idempotency_key) > IDEMPOTENCY_KEY_MAX_LENGTH:
            return api_error(
                RESPONSE_MISSING_IDEMPOTENCY_KEY,
                "Idempotency-Key header is required.",
                400,
            )
        serializer = ScoreTransactionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            outcome = score_transaction(
                request.auth,
                serializer.validated_data,
                idempotency_key,
            )
        except RequestRejected as exc:
            return api_error(exc.code, exc.message, exc.status)
        return api_response(outcome.body, status=outcome.status_code)


class TransactionDetailView(APIView):
    @extend_schema(operation_id="get_transaction", responses=TransactionDetailSerializer)
    def get(self, request, transaction_id):
        try:
            txn = explained_transactions(request.auth, with_events=True).get(pk=transaction_id)
        except Transaction.DoesNotExist:
            return api_error(RESPONSE_TRANSACTION_NOT_FOUND, "Transaction not found.", 404)
        return api_response(transaction_body(txn, include_events=True))


class RuleListView(APIView):
    @extend_schema(responses=_page("RulePage", RuleDataSerializer))
    def get(self, request):
        queryset = Rule.is_active.filter(api_key=request.auth).select_related("api_key").order_by("code")
        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response([_rule_body(rule) for rule in page])


class RuleDetailView(APIView):
    @extend_schema(request=RuleUpdateSerializer, responses=RuleResponseSerializer)
    def patch(self, request, code):
        try:
            rule = Rule.is_active.select_related("api_key").get(api_key=request.auth, code=code)
        except Rule.DoesNotExist:
            return api_error(RESPONSE_RULE_NOT_FOUND, "Rule not found.", 404)
        serializer = RuleUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if "parameters" in data:
            rule.parameters = validate_rule_parameters(rule.code, data["parameters"])
        if "enabled" in data:
            rule.enabled = data["enabled"]
        if "outcome" in data:
            rule.outcome = data["outcome"]
        rule.save()
        return api_response(_rule_body(rule))


class BlocklistView(APIView):
    @extend_schema(responses=_page("BlocklistPage", BlocklistDataSerializer))
    def get(self, request):
        queryset = (
            BlocklistEntry.is_active.filter(api_key=request.auth)
            .select_related("api_key")
            .order_by("-created_at")
        )
        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response([_blocklist_body(entry) for entry in page])

    @extend_schema(request=BlocklistSerializer, responses={201: BlocklistResponseSerializer})
    def post(self, request):
        serializer = BlocklistSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        entry, created = BlocklistEntry.is_active.get_or_create(
            api_key=request.auth,
            account=serializer.validated_data["account"],
        )
        return api_response(
            _blocklist_body(entry),
            status=201 if created else 200,
            code=RESPONSE_CREATED if created else RESPONSE_OK,
        )


class BlocklistDetailView(APIView):
    @extend_schema(responses={204: None})
    def delete(self, request, account):
        entry = BlocklistEntry.is_active.filter(
            api_key=request.auth,
            account=account,
        ).first()
        if entry is None:
            return api_error(RESPONSE_BLOCKLIST_NOT_FOUND, "Account is not on the blocklist.", 404)
        entry.soft_delete()
        return api_response(None, status=204)


class UsageView(APIView):
    @extend_schema(responses=UsageResponseSerializer)
    def get(self, request):
        month = request.query_params.get("month") or _current_month()
        if len(month) != 7 or month[4] != "-":
            return api_error(RESPONSE_INVALID_MONTH, "Month must be YYYY-MM.", 422)
        counter = (
            UsageCounter.is_active.filter(api_key=request.auth, month=month)
            .select_related("api_key")
            .first()
        )
        count = 0 if counter is None else counter.transaction_count
        return api_response(
            {
                "month": month,
                "transaction_count": count,
                "plan": request.auth.plan,
            }
        )


def _rule_body(rule):
    return {
        "code": rule.code,
        "enabled": rule.enabled,
        "outcome": rule.outcome,
        "parameters": rule.parameters,
    }


def _blocklist_body(entry):
    return {"account": entry.account, "created_at": entry.created_at.isoformat().replace("+00:00", "Z")}


def _current_month():
    return timezone.now().strftime("%Y-%m")


def _model_status():
    try:
        response = httpx.get(
            f"{settings.SCORING_MODEL_URL.rstrip('/')}/health",
            timeout=HEALTH_CHECK_TIMEOUT_SECONDS,
        )
    except httpx.HTTPError:
        return "unreachable"
    if response.status_code == 200:
        return "ok"
    return "unreachable"
