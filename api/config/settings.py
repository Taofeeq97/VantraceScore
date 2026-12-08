import os
from pathlib import Path

import environ

from scoring.constants import (
    IDEMPOTENCY_LOCK_SECONDS as DEFAULT_IDEMPOTENCY_LOCK_SECONDS,
    MODEL_SYNC_TIMEOUT_SECONDS as DEFAULT_MODEL_SYNC_TIMEOUT_SECONDS,
    MODEL_WORKER_TIMEOUT_SECONDS as DEFAULT_MODEL_WORKER_TIMEOUT_SECONDS,
    PAGE_SIZE,
    PLAN_RATE_LIMITS,
    SANDBOX_KEYS_PER_MINUTE as DEFAULT_SANDBOX_KEYS_PER_MINUTE,
)

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    MODEL_SYNC_TIMEOUT_SECONDS=(float, DEFAULT_MODEL_SYNC_TIMEOUT_SECONDS),
    MODEL_WORKER_TIMEOUT_SECONDS=(float, DEFAULT_MODEL_WORKER_TIMEOUT_SECONDS),
    IDEMPOTENCY_LOCK_SECONDS=(int, DEFAULT_IDEMPOTENCY_LOCK_SECONDS),
    SANDBOX_KEYS_PER_MINUTE=(int, DEFAULT_SANDBOX_KEYS_PER_MINUTE),
)
env.read_env(BASE_DIR.parent / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY", default="dev-only-change-me")
DEBUG = env("DJANGO_DEBUG")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["*"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "scoring.apps.ScoringConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": env.db(
        "DATABASE_URL",
        default="postgres://vantrace:vantrace@127.0.0.1:5435/vantrace",
    )
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
STATIC_URL = "static/"

REDIS_URL = env("REDIS_URL", default="")
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": REDIS_URL,
            "OPTIONS": {"CLIENT_CLASS": "django_redis.client.DefaultClient"},
        }
    }
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "common.authentication.ApiKeyAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "common.authentication.HasApiKey",
    ],
    "DEFAULT_PAGINATION_CLASS": "common.pagination.StandardPagination",
    "PAGE_SIZE": PAGE_SIZE,
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "common.exceptions.api_exception_handler",
    "UNAUTHENTICATED_USER": None,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Vantrace scoring API",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

SCORING_MODEL_URL = env("SCORING_MODEL_URL", default="http://scoring-model:8001")
MODEL_SYNC_TIMEOUT_SECONDS = env("MODEL_SYNC_TIMEOUT_SECONDS")
MODEL_WORKER_TIMEOUT_SECONDS = env("MODEL_WORKER_TIMEOUT_SECONDS")
IDEMPOTENCY_LOCK_SECONDS = env("IDEMPOTENCY_LOCK_SECONDS")
SANDBOX_KEYS_PER_MINUTE = env("SANDBOX_KEYS_PER_MINUTE")

LOG_DIR = Path(env("LOG_DIR", default=str(BASE_DIR / "logs")))
if not LOG_DIR.is_absolute():
    LOG_DIR = BASE_DIR.parent / LOG_DIR
os.makedirs(LOG_DIR, exist_ok=True)
LOG_FILE = LOG_DIR / "api.log"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
        },
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(LOG_FILE),
            "maxBytes": 1_048_576,
            "backupCount": 5,
            "formatter": "standard",
        },
    },
    "root": {
        "handlers": ["console", "file"],
        "level": "INFO",
    },
}
