import hashlib
import hmac

from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import BasePermission

from scoring.constants import API_KEY_PREFIX_LENGTH
from scoring.models import ApiKey


class ApiKeyAuthentication(BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request):
        header = request.headers.get("Authorization", "")
        if not header:
            raise AuthenticationFailed("API key is required.")
        scheme, _, raw = header.partition(" ")
        if scheme != self.keyword or not raw:
            raise AuthenticationFailed("API key is required.")

        prefix = raw[:API_KEY_PREFIX_LENGTH]
        try:
            record = ApiKey.is_active.get(prefix=prefix)
        except ApiKey.DoesNotExist as exc:
            raise AuthenticationFailed("API key is invalid.") from exc

        digest = hashlib.sha256(raw.encode()).hexdigest()
        if not hmac.compare_digest(digest, record.key_hash):
            raise AuthenticationFailed("API key is invalid.")
        return (record, record)

    def authenticate_header(self, request):
        return self.keyword


class HasApiKey(BasePermission):
    def has_permission(self, request, view):
        return isinstance(request.auth, ApiKey)
