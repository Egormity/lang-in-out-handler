"""Retry decisions use sanitized exception types, never user-facing text."""

import httpx
import pytest
from openai import APIConnectionError, APIStatusError, APITimeoutError

from lang_handler.errors import RetryableServiceError, ServiceError, service_error
from lang_handler.google_api import GoogleService


@pytest.mark.parametrize("status,retryable", [
    (401, False), (403, False), (407, False), (400, False), (422, False),
    (302, False), (429, True), (500, True), (502, True), (503, True), (504, True),
])
def test_google_http_failures_are_typed_without_retrying_inside_service(status, retryable):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(status, text="private source and proxy credentials")

    service = GoogleService(client=httpx.Client(transport=httpx.MockTransport(handler)))
    try:
        with pytest.raises(ServiceError) as caught:
            service.translate("Synthetic text", "Japanese")
        assert isinstance(caught.value, RetryableServiceError) is retryable
        assert len(requests) == 1
        assert "private" not in str(caught.value)
    finally:
        service.close()


@pytest.mark.parametrize("error_class,retryable", [
    (httpx.ConnectTimeout, True), (httpx.ReadTimeout, True), (httpx.WriteTimeout, True),
    (httpx.PoolTimeout, True), (httpx.ConnectError, True), (httpx.ReadError, True),
    (httpx.WriteError, True), (httpx.RemoteProtocolError, True), (httpx.ProxyError, True),
    (httpx.LocalProtocolError, False), (httpx.UnsupportedProtocol, False),
    (httpx.DecodingError, False), (httpx.TooManyRedirects, False), (ValueError, False),
])
def test_google_transport_classification_keeps_validation_failures_permanent(error_class, retryable):
    attempts = []

    def handler(request):
        attempts.append(request)
        raise error_class("private request URL and authentication data")

    service = GoogleService(client=httpx.Client(transport=httpx.MockTransport(handler)))
    try:
        with pytest.raises(ServiceError) as caught:
            service.translate("Synthetic text", "English")
        assert isinstance(caught.value, RetryableServiceError) is retryable
        assert len(attempts) == 1
        assert "private" not in str(caught.value)
    finally:
        service.close()


@pytest.mark.parametrize("response", [
    httpx.Response(200, text="not JSON"),
    httpx.Response(200, json={"sentences": [{"trans": 42}]}),
    httpx.Response(200, json={"sentences": []}),
])
def test_google_malformed_responses_are_not_retried(response):
    service = GoogleService(client=httpx.Client(transport=httpx.MockTransport(lambda _: response)))
    try:
        with pytest.raises(ServiceError) as caught:
            service.translate("Synthetic text", "English")
        assert not isinstance(caught.value, RetryableServiceError)
    finally:
        service.close()


@pytest.mark.parametrize("status,code,retryable", [
    (401, "invalid_api_key", False), (403, "unsupported_country_region_territory", False),
    (400, "invalid_request_error", False), (429, "rate_limit_exceeded", True),
    (429, "", True), (429, "insufficient_quota", False),
    (429, "credit_balance_exhausted", False), (429, "billing_hard_limit_reached", False),
    (429, "billing_not_active", False), (503, "server_error", True),
])
def test_openai_rate_and_server_failures_retry_but_account_failures_do_not(status, code, retryable):
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    error = APIStatusError("private SDK details", response=httpx.Response(status, request=request),
                           body={"error": {"code": code}})
    result = service_error(error)
    assert isinstance(result, RetryableServiceError) is retryable
    assert "private" not in str(result)


def test_openai_quota_type_without_code_is_permanent():
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    error = APIStatusError("quota", response=httpx.Response(429, request=request),
                           body={"error": {"type": "insufficient_quota"}})
    result = service_error(error)
    assert type(result) is ServiceError
    assert "credits" in str(result)


def test_openai_connection_wrappers_preserve_temporary_or_invalid_cause():
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    assert isinstance(service_error(APITimeoutError(request=request)), RetryableServiceError)
    assert isinstance(service_error(APIConnectionError(request=request)), RetryableServiceError)
    for cause, retryable in [(httpx.ConnectError("reset"), True),
                             (httpx.ProxyError("connection refused"), True),
                             (httpx.UnsupportedProtocol("bad URL"), False),
                             (httpx.DecodingError("bad response"), False),
                             (httpx.LocalProtocolError("bad header"), False)]:
        error = APIConnectionError(request=request)
        error.__cause__ = cause
        assert isinstance(service_error(error), RetryableServiceError) is retryable


def test_existing_service_failure_preserves_retry_classification_and_message():
    error = RetryableServiceError("Temporary disconnect")
    assert service_error(error) is error
    assert str(error) == "Temporary disconnect"
    assert type(service_error(ServiceError("Invalid language"))) is ServiceError
