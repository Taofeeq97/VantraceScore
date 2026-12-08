import re
from decimal import Decimal, InvalidOperation

from rest_framework import serializers

from scoring.constants import ACCOUNT_MAX_LENGTH, DECISION_OUTCOMES, PLAN_CHOICES

_ACCOUNT = re.compile(r"\S(?:.*\S)?")


class CreateApiKeySerializer(serializers.Serializer):
    plan = serializers.ChoiceField(choices=PLAN_CHOICES)
    webhook_url = serializers.URLField(required=False, allow_blank=True, default="")


class ScoreTransactionSerializer(serializers.Serializer):
    amount = serializers.CharField()
    currency = serializers.CharField()
    sender_account = serializers.CharField()
    receiver_account = serializers.CharField()

    def validate(self, attrs):
        raw_amount = self.initial_data.get("amount")
        if not isinstance(raw_amount, str):
            raise serializers.ValidationError({"amount": "Amount must be a decimal string."})
        return attrs

    def validate_amount(self, value):
        try:
            parsed = Decimal(value)
        except InvalidOperation as exc:
            raise serializers.ValidationError("Amount must be a decimal string.") from exc
        if parsed <= 0:
            raise serializers.ValidationError("Amount must be greater than zero.")
        exponent = parsed.as_tuple().exponent
        if isinstance(exponent, int) and exponent < -2:
            raise serializers.ValidationError("Amount must have at most 2 decimal places.")
        if len(parsed.as_tuple().digits) > 18:
            raise serializers.ValidationError("Amount is too large.")
        return parsed.quantize(Decimal("0.01"))

    def validate_currency(self, value):
        if not re.fullmatch(r"[A-Za-z]{3}", value or ""):
            raise serializers.ValidationError("Currency must be three letters.")
        return value.upper()

    def validate_sender_account(self, value):
        return _account(value)

    def validate_receiver_account(self, value):
        return _account(value)


class RuleUpdateSerializer(serializers.Serializer):
    enabled = serializers.BooleanField(required=False)
    outcome = serializers.ChoiceField(choices=DECISION_OUTCOMES, required=False)
    parameters = serializers.DictField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide enabled, outcome, or parameters.")
        return attrs


class BlocklistSerializer(serializers.Serializer):
    account = serializers.CharField()

    def validate_account(self, value):
        return _account(value)


class ApiKeyDataSerializer(serializers.Serializer):
    api_key = serializers.CharField()
    plan = serializers.CharField()
    rate_limit_per_minute = serializers.IntegerField()
    webhook_url = serializers.CharField(allow_blank=True)
    webhook_secret = serializers.CharField()


class ApiKeyResponseSerializer(serializers.Serializer):
    message = serializers.CharField()
    response_code = serializers.IntegerField()
    data = ApiKeyDataSerializer()


class RuleHitSerializer(serializers.Serializer):
    code = serializers.CharField()
    outcome = serializers.CharField()
    snapshot = serializers.DictField()


class TransactionDataSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    amount = serializers.CharField()
    currency = serializers.CharField()
    sender_account = serializers.CharField()
    receiver_account = serializers.CharField()
    risk_score = serializers.CharField(allow_null=True)
    model_decision = serializers.CharField(allow_null=True)
    model_version = serializers.CharField(allow_null=True)
    model_status = serializers.CharField()
    rules_fired = RuleHitSerializer(many=True)
    decision = serializers.CharField()


class DecisionEventSerializer(serializers.Serializer):
    decision = serializers.CharField()
    model_status = serializers.CharField()
    reason = serializers.CharField()
    created_at = serializers.DateTimeField()


class TransactionDetailDataSerializer(TransactionDataSerializer):
    events = DecisionEventSerializer(many=True)


class TransactionResponseSerializer(serializers.Serializer):
    message = serializers.CharField()
    response_code = serializers.IntegerField()
    data = TransactionDataSerializer()


class TransactionDetailSerializer(serializers.Serializer):
    message = serializers.CharField()
    response_code = serializers.IntegerField()
    data = TransactionDetailDataSerializer()


class RuleDataSerializer(serializers.Serializer):
    code = serializers.CharField()
    enabled = serializers.BooleanField()
    outcome = serializers.CharField()
    parameters = serializers.DictField()


class RuleResponseSerializer(serializers.Serializer):
    message = serializers.CharField()
    response_code = serializers.IntegerField()
    data = RuleDataSerializer()


class BlocklistDataSerializer(serializers.Serializer):
    account = serializers.CharField()
    created_at = serializers.DateTimeField()


class BlocklistResponseSerializer(serializers.Serializer):
    message = serializers.CharField()
    response_code = serializers.IntegerField()
    data = BlocklistDataSerializer()


class UsageDataSerializer(serializers.Serializer):
    month = serializers.CharField()
    transaction_count = serializers.IntegerField()
    plan = serializers.CharField()


class UsageResponseSerializer(serializers.Serializer):
    message = serializers.CharField()
    response_code = serializers.IntegerField()
    data = UsageDataSerializer()


class HealthDataSerializer(serializers.Serializer):
    status = serializers.CharField()
    model = serializers.CharField()


class HealthResponseSerializer(serializers.Serializer):
    message = serializers.CharField()
    response_code = serializers.IntegerField()
    data = HealthDataSerializer()


def _account(value):
    if not isinstance(value, str):
        raise serializers.ValidationError("Account must be a string.")
    cleaned = value.strip()
    if not cleaned or len(cleaned) > ACCOUNT_MAX_LENGTH:
        raise serializers.ValidationError(f"Account must be 1 to {ACCOUNT_MAX_LENGTH} characters.")
    return cleaned


def validate_rule_parameters(code, parameters):
    if code == "high_amount":
        currency = parameters.get("currency")
        if not isinstance(currency, str) or not re.fullmatch(r"[A-Za-z]{3}", currency):
            raise serializers.ValidationError({"parameters": "Currency must be three letters."})
        try:
            threshold = Decimal(str(parameters.get("threshold")))
        except InvalidOperation as exc:
            raise serializers.ValidationError({"parameters": "Threshold must be a decimal."}) from exc
        if threshold <= 0:
            raise serializers.ValidationError({"parameters": "Threshold must be greater than zero."})
        return {"threshold": format(threshold, "f"), "currency": currency.upper()}

    if code == "sender_velocity":
        try:
            max_count = int(parameters.get("max_count"))
            window_seconds = int(parameters.get("window_seconds"))
        except (TypeError, ValueError) as exc:
            raise serializers.ValidationError(
                {"parameters": "max_count and window_seconds must be integers."}
            ) from exc
        if max_count < 1 or window_seconds < 1:
            raise serializers.ValidationError({"parameters": "Window values must be at least 1."})
        return {"max_count": max_count, "window_seconds": window_seconds}

    if code == "receiver_blocklist":
        if parameters:
            raise serializers.ValidationError({"parameters": "Blocklist has no parameters."})
        return {}

    raise serializers.ValidationError({"parameters": "Unknown rule."})
