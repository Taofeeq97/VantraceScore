"""Fixed one-minute windows.

The plan limit counts POST /v1/transactions, including idempotent replays.
Sandbox key creation is a separate, smaller limit keyed by client IP.
"""

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from rest_framework.throttling import BaseThrottle

from scoring.constants import RATE_LIMIT_KEY_TTL_SECONDS, RATE_LIMIT_WINDOW_SECONDS
from scoring.models import ApiKey


def _increment(cache_key, ttl_seconds):
    try:
        return cache.incr(cache_key)
    except ValueError:
        cache.set(cache_key, 1, timeout=ttl_seconds)
        return 1


class ApiKeyRateThrottle(BaseThrottle):
    def allow_request(self, request, view):
        if request.method != "POST":
            return True
        api_key = request.auth
        if not isinstance(api_key, ApiKey):
            return True

        now = timezone.now()
        bucket = now.strftime("%Y%m%d%H%M")
        count = _increment(f"rl:{api_key.id}:{bucket}", RATE_LIMIT_KEY_TTL_SECONDS)
        if count > api_key.rate_limit_per_minute:
            self._wait = max(RATE_LIMIT_WINDOW_SECONDS - now.second, 1)
            return False
        return True

    def wait(self):
        return getattr(self, "_wait", None)


class SandboxCreationThrottle(BaseThrottle):
    def allow_request(self, request, view):
        now = timezone.now()
        bucket = now.strftime("%Y%m%d%H%M")
        address = request.META.get("REMOTE_ADDR", "unknown")
        count = _increment(f"rl:sandbox:{address}:{bucket}", RATE_LIMIT_KEY_TTL_SECONDS)
        if count > settings.SANDBOX_KEYS_PER_MINUTE:
            self._wait = max(RATE_LIMIT_WINDOW_SECONDS - now.second, 1)
            return False
        return True

    def wait(self):
        return getattr(self, "_wait", None)
