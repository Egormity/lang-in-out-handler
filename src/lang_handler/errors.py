"""Safe, user-facing service errors; never show bearer tokens."""

import json
import re

import httpx
from openai import APIConnectionError, APITimeoutError


class ServiceError(RuntimeError):
    """An actionable failure safe to display in the desktop interface."""


class RetryableServiceError(ServiceError):
    """A temporary service failure suitable for a bounded retry by the caller."""


def redact(value: str, secret: str = "") -> str:
    if secret:
        value = value.replace(secret, "[redacted]")
    return re.sub(r"sk-[A-Za-z0-9_-]+", "[redacted]", value)


def service_error(error: Exception, secret: str = "") -> ServiceError:
    if isinstance(error, ServiceError):
        return error
    code = getattr(error, "code", "") or ""
    status = getattr(error, "status_code", None)
    body = getattr(error, "body", {}) or getattr(error, "resp_body", {})
    if isinstance(body, (str, bytes)):
        try:
            body = json.loads(body)
        except (ValueError, UnicodeError):
            body = {}
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        body = body["error"]
    if isinstance(body, dict):
        code = code or body.get("code", "") or body.get("type", "") or ""
    if status == 401:
        return ServiceError("OpenAI rejected this API key. Check or replace it in Preferences.")
    if status == 403:
        if code == "unsupported_country_region_territory":
            return ServiceError(
                "OpenAI does not support this connection’s country/region. "
                "Check your network/proxy connection."
            )
        message = body.get("message", "") if isinstance(body, dict) else ""
        detail = redact(str(message), secret).strip()[:400]
        return ServiceError(
            detail
            or "OpenAI denied this request. Check your account access and network connection."
        )
    if status == 429:
        if code in {"insufficient_quota", "credit_balance_exhausted"}:
            return ServiceError(
                "OpenAI API credits are exhausted or unavailable for this key's organization."
            )
        if "limit" in code and "rate" not in code:
            return ServiceError("OpenAI's organization or project spending limit was reached.")
        error_type = ServiceError if code == "billing_not_active" else RetryableServiceError
        return error_type(
            "OpenAI's request limit was reached. Wait briefly or use longer audio chunks."
        )
    if status is not None and 500 <= status < 600:
        return RetryableServiceError("OpenAI is temporarily unavailable. Please try again shortly.")
    if status in {400, 404, 422}:
        message = body.get("message", "") if isinstance(body, dict) else ""
        detail = redact(str(message), secret).strip()[:400]
        return ServiceError(
            detail or "Check the model and language settings; OpenAI rejected the request."
        )
    transient = isinstance(error, (
        TimeoutError, ConnectionError, APIConnectionError, APITimeoutError,
        httpx.TimeoutException, httpx.NetworkError, httpx.ProxyError, httpx.RemoteProtocolError,
    ))
    # The SDK wraps HTTP failures. A local/config error or malformed response
    # remains permanent even if its SDK wrapper calls it a connection error.
    permanent_cause = isinstance(error.__cause__, (
        httpx.InvalidURL, httpx.LocalProtocolError, httpx.UnsupportedProtocol,
        httpx.DecodingError, httpx.TooManyRedirects, ValueError, TypeError,
    ))
    error_type = RetryableServiceError if transient and not permanent_cause else ServiceError
    name = type(error).__name__
    if "Timeout" in name:
        return error_type("The OpenAI request timed out. Check your connection and try again.")
    if any(word in name for word in ("Connection", "Connect", "Proxy", "Network", "WebSocket")):
        return error_type(
            "Cannot connect to OpenAI. Check your internet connection and proxy settings."
        )
    # Unexpected exception messages may contain authentication headers or request data.
    return error_type(
        f"The OpenAI request failed ({name}). Check the selected model and try again."
    )
