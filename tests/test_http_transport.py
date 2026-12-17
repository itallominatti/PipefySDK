import httpx
import pytest

from pipefysdk._http import (
    AsyncHTTPClient,
    Headers,
    HTTPClient,
    HTTPClientConfig,
    HTTPError,
    HTTPRequest,
    HTTPResponse,
)


def test_headers_and_response_helpers() -> None:
    empty = Headers()
    assert len(empty) == 0
    assert list(empty) == []

    headers = Headers({"Content-Type": "application/json", "X-Custom": "1"})
    assert len(headers) == 2
    assert set(headers) == {"content-type", "x-custom"}
    assert headers["CONTENT-TYPE"] == "application/json"

    req = HTTPRequest.get("https://api.pipefy.com/graphql")
    resp = HTTPResponse(request=req, status=200, headers=headers, content=b"hello world")
    assert resp.text() == "hello world"
    assert resp.text(limit=5) == "hello"


async def test_async_http_client_generic_httpx_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(_request: httpx.Request) -> httpx.Response:
        raise httpx.HTTPError("generic httpx error")

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: real_async_client(transport=httpx.MockTransport(_raise), **kwargs),
    )

    client = AsyncHTTPClient(HTTPClientConfig(base_url="https://api.pipefy.com/graphql"))
    try:
        with pytest.raises(HTTPError, match="generic httpx error"):
            await client.send(HTTPRequest.get("https://api.pipefy.com/graphql"))
    finally:
        await client.close()


def test_sync_http_client_generic_httpx_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(_request: httpx.Request) -> httpx.Response:
        raise httpx.HTTPError("generic sync httpx error")

    real_client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(_raise), **kwargs),
    )

    client = HTTPClient(HTTPClientConfig(base_url="https://api.pipefy.com/graphql"))
    try:
        with pytest.raises(HTTPError, match="generic sync httpx error"):
            client.send(HTTPRequest.get("https://api.pipefy.com/graphql"))
    finally:
        client.close()
