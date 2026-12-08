"""HTTP responses.

Every JSON body is message, response_code, and data. The resource itself
lives under data. 204 responses stay empty.
"""

from rest_framework.response import Response

from scoring.constants import RESPONSE_OK


def api_response(data, *, status=200, code=RESPONSE_OK, message=None, headers=None):
    if data is None:
        return Response(None, status=status, headers=headers)
    return Response(
        {
            "message": message or code.message,
            "response_code": code.number,
            "data": data,
        },
        status=status,
        headers=headers,
    )


def api_error(code, message, status, *, details=None, headers=None):
    body = {
        "message": message,
        "response_code": code.number,
        "data": {"details": details} if details else {},
    }
    return Response(body, status=status, headers=headers)
