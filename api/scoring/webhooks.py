"""HMAC-SHA256 of `{timestamp}.{raw_body}`."""

import hashlib
import hmac
import time

import httpx


def sign(secret, timestamp, body):
    message = f"{timestamp}.".encode() + body
    digest = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return f"v1={digest}"


def post_webhook(url, content, headers, timeout):
    return httpx.post(url, content=content, headers=headers, timeout=timeout)


def deliver(url, secret, event, *, timeout):
    import json

    content = json.dumps(event, separators=(",", ":"), sort_keys=True).encode()
    timestamp = str(int(time.time()))
    headers = {
        "Content-Type": "application/json",
        "X-Vantrace-Timestamp": timestamp,
        "X-Vantrace-Signature": sign(secret, timestamp, content),
    }
    try:
        response = post_webhook(url, content, headers, timeout)
    except httpx.HTTPError as exc:
        return False, str(exc)
    if 200 <= response.status_code < 300:
        return True, ""
    if response.status_code == 429 or response.status_code >= 500:
        return False, f"http_{response.status_code}"
    return None, f"http_{response.status_code}"
