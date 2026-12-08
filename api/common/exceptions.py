from rest_framework.exceptions import Throttled, ValidationError
from rest_framework.views import exception_handler

from common.response import api_error
from scoring.constants import (
    RESPONSE_ERROR,
    RESPONSE_FORBIDDEN,
    RESPONSE_NOT_FOUND,
    RESPONSE_RATE_LIMITED,
    RESPONSE_SERVER_ERROR,
    RESPONSE_UNAUTHORIZED,
    RESPONSE_VALIDATION_ERROR,
)


def api_exception_handler(exc, context):
    if isinstance(exc, ValidationError):
        return api_error(
            RESPONSE_VALIDATION_ERROR,
            "Request body is invalid.",
            422,
            details=exc.detail,
        )

    response = exception_handler(exc, context)
    if response is None:
        return api_error(RESPONSE_SERVER_ERROR, "Something went wrong.", 500)

    headers = {}
    if isinstance(exc, Throttled):
        wait = int(exc.wait or 1)
        headers["Retry-After"] = str(wait)
        return api_error(
            RESPONSE_RATE_LIMITED,
            "Rate limit exceeded.",
            429,
            headers=headers,
        )

    code = RESPONSE_ERROR
    if response.status_code == 401:
        code = RESPONSE_UNAUTHORIZED
    elif response.status_code == 404:
        code = RESPONSE_NOT_FOUND
    elif response.status_code == 403:
        code = RESPONSE_FORBIDDEN

    message = _message(response.data)
    return api_error(code, message, response.status_code, headers=headers or None)


def _message(data):
    if isinstance(data, dict):
        detail = data.get("detail", data)
        return str(detail)
    return str(data)
