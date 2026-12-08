"""Values shared by the models, the decision policy, and the HTTP layer."""

API_KEY_PREFIX = "vt_test_"
API_KEY_PREFIX_LENGTH = 16
WEBHOOK_SECRET_PREFIX = "whsec_"
KEY_PREFIX_ATTEMPTS = 3

PLAN_STARTER = "starter"
PLAN_GROWTH = "growth"
PLAN_RATE_LIMITS = {
    PLAN_STARTER: 60,
    PLAN_GROWTH: 600,
}

DECISION_APPROVE = "approve"
DECISION_REVIEW = "review"
DECISION_DECLINE = "decline"
DECISION_PENDING = "pending"
DECISION_RANK = {
    DECISION_APPROVE: 0,
    DECISION_REVIEW: 1,
    DECISION_DECLINE: 2,
}
DECISION_OUTCOMES = (
    (DECISION_APPROVE, DECISION_APPROVE),
    (DECISION_REVIEW, DECISION_REVIEW),
    (DECISION_DECLINE, DECISION_DECLINE),
)
PLAN_CHOICES = (
    (PLAN_STARTER, PLAN_STARTER),
    (PLAN_GROWTH, PLAN_GROWTH),
)

MODEL_STATUS_PENDING = "pending"
MODEL_STATUS_SCORED = "scored"
MODEL_STATUS_UNAVAILABLE = "unavailable"

IDEMPOTENCY_IN_PROGRESS = "in_progress"
IDEMPOTENCY_COMPLETED = "completed"
IDEMPOTENCY_KEY_MAX_LENGTH = 255
IDEMPOTENCY_LOCK_SECONDS = 30

JOB_SCORE_MODEL = "score_model"
JOB_DELIVER_WEBHOOK = "deliver_webhook"
JOB_PENDING = "pending"
JOB_RUNNING = "running"
JOB_DONE = "done"
JOB_FAILED = "failed"

ACCOUNT_MAX_LENGTH = 34
CURRENCY_LENGTH = 3

HIGH_AMOUNT_THRESHOLD = "5000000"
HIGH_AMOUNT_CURRENCY = "NGN"
VELOCITY_MAX_COUNT = 5
VELOCITY_WINDOW_SECONDS = 600

DEFAULT_RULES = (
    {
        "code": "high_amount",
        "outcome": DECISION_REVIEW,
        "parameters": {
            "threshold": HIGH_AMOUNT_THRESHOLD,
            "currency": HIGH_AMOUNT_CURRENCY,
        },
    },
    {
        "code": "sender_velocity",
        "outcome": DECISION_REVIEW,
        "parameters": {
            "max_count": VELOCITY_MAX_COUNT,
            "window_seconds": VELOCITY_WINDOW_SECONDS,
        },
    },
    {
        "code": "receiver_blocklist",
        "outcome": DECISION_DECLINE,
        "parameters": {},
    },
)

MODEL_SYNC_TIMEOUT_SECONDS = 0.1
MODEL_WORKER_TIMEOUT_SECONDS = 5.0
MODEL_DELAYS_SECONDS = (1, 4, 15)
MODEL_MAX_ATTEMPTS = 4
HEALTH_CHECK_TIMEOUT_SECONDS = 0.05

WEBHOOK_DELAYS_SECONDS = (30, 120, 600, 1800)
WEBHOOK_MAX_ATTEMPTS = 5
WEBHOOK_TIMEOUT_SECONDS = 5

RATE_LIMIT_WINDOW_SECONDS = 60
RATE_LIMIT_KEY_TTL_SECONDS = 70
SANDBOX_KEYS_PER_MINUTE = 10

PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


class ResponseCode(tuple):
    def __new__(cls, number, name, message):
        return super().__new__(cls, (number, name, message))

    @property
    def number(self):
        return self[0]

    @property
    def name(self):
        return self[1]

    @property
    def message(self):
        return self[2]


RESPONSE_OK = ResponseCode(1000, "ok", "Request completed.")
RESPONSE_CREATED = ResponseCode(1001, "created", "Resource created.")
RESPONSE_MISSING_IDEMPOTENCY_KEY = ResponseCode(1002, "missing_idempotency_key", "Idempotency-Key header is required.")
RESPONSE_VALIDATION_ERROR = ResponseCode(1003, "validation_error", "Request body is invalid.")
RESPONSE_INVALID_MONTH = ResponseCode(1004, "invalid_month", "Month must be YYYY-MM.")
RESPONSE_UNAUTHORIZED = ResponseCode(1005, "unauthorized", "API key is missing or not recognized.")
RESPONSE_FORBIDDEN = ResponseCode(1006, "forbidden", "The caller is not allowed.")
RESPONSE_TRANSACTION_NOT_FOUND = ResponseCode(1007, "transaction_not_found", "Transaction not found.")
RESPONSE_RULE_NOT_FOUND = ResponseCode(1008, "rule_not_found", "Rule not found.")
RESPONSE_BLOCKLIST_NOT_FOUND = ResponseCode(1009, "blocklist_not_found", "Account is not on the blocklist.")
RESPONSE_IDEMPOTENCY_CONFLICT = ResponseCode(1010, "idempotency_conflict", "This idempotency key was already used with a different request.")
RESPONSE_IDEMPOTENCY_IN_PROGRESS = ResponseCode(1011, "idempotency_in_progress", "A request with this idempotency key is already in progress.")
RESPONSE_RATE_LIMITED = ResponseCode(1012, "rate_limited", "Rate limit exceeded.")
RESPONSE_DATABASE_UNAVAILABLE = ResponseCode(1013, "database_unavailable", "Database is unavailable.")
RESPONSE_SERVER_ERROR = ResponseCode(1014, "server_error", "Something went wrong.")
RESPONSE_ERROR = ResponseCode(1015, "error", "Request failed.")
RESPONSE_NOT_FOUND = ResponseCode(1016, "not_found", "Not found.")
