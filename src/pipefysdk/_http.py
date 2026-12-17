import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

from pipefysdk._errors import PipefyError, PipefyTimeoutError, PipefyUnavailableError

BODY_EXCERPT_LIMIT = 500
_ALLOWED_SCHEMES = frozenset({"http", "https"})


class Headers(Mapping[str, str]):
    """Case-insensitive read-only HTTP header map."""

    def __init__(self, raw: Mapping[str, str] | httpx.Headers | None = None) -> None:
        self._items: dict[str, str] = {}
        if raw is not None:
            for key, value in raw.items():
                self._items[key.lower()] = value

    def __getitem__(self, key: str) -> str:
        return self._items[key.lower()]

    def __iter__(self):
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)


@dataclass(frozen=True, slots=True)
class HTTPClientConfig:
    """Configuration for the internal httpx-backed HTTP client."""

    base_url: str
    timeout: float = 30.0
    verify_ssl: bool = True


@dataclass(frozen=True, slots=True)
class HTTPRequest:
    """Immutable HTTP request descriptor."""

    method: str
    path: str
    json: Any = None
    content: bytes | None = None
    headers: Mapping[str, str] | None = None

    @classmethod
    def get(
        cls,
        path: str,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> "HTTPRequest":
        """Creates a GET request descriptor."""
        return cls(method="GET", path=path, headers=headers)

    @classmethod
    def post(
        cls,
        path: str,
        *,
        json: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> "HTTPRequest":
        """Creates a POST request descriptor."""
        return cls(method="POST", path=path, json=json, headers=headers)

    @classmethod
    def put(
        cls,
        path: str,
        *,
        content: bytes | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> "HTTPRequest":
        """Creates a PUT request descriptor."""
        return cls(method="PUT", path=path, content=content, headers=headers)


@dataclass(frozen=True, slots=True)
class HTTPResponse:
    """Immutable HTTP response wrapper."""

    request: HTTPRequest
    status: int
    headers: Headers
    content: bytes

    def text(self, *, limit: int | None = None) -> str:
        """Decodes the response body as UTF-8 text, optionally truncated to `limit` chars."""
        decoded = self.content.decode("utf-8", errors="replace")
        if limit is not None:
            return decoded[:limit]
        return decoded

    def json(self) -> Any:
        """Decodes the response body as JSON."""
        return json.loads(self.content)


class HTTPError(Exception):
    """Base error raised by the internal HTTP transport layer."""

    def __init__(self, message: str, *, request: HTTPRequest | None = None) -> None:
        super().__init__(message)
        self.request = request


class HTTPTransportError(HTTPError):
    """Network or transport failure while sending an HTTP request."""

    def __init__(self, request: HTTPRequest, *, attempts: int = 1, reason: str = "") -> None:
        super().__init__(
            reason or f"Transport error for {request.method} {request.path}", request=request
        )
        self.attempts = attempts
        self.reason = reason


class HTTPTimeoutError(HTTPTransportError):
    """Timeout waiting for an HTTP response."""


class AsyncHTTPClient:
    """Thin async wrapper around `httpx.AsyncClient`."""

    def __init__(self, config: HTTPClientConfig) -> None:
        self._config = config
        self._client = httpx.AsyncClient(
            timeout=config.timeout,
            verify=config.verify_ssl,
        )

    async def send(self, request: HTTPRequest) -> HTTPResponse:
        """Sends an HTTP request once and returns an `HTTPResponse`."""
        try:
            response = await self._client.request(
                method=request.method,
                url=request.path,
                json=request.json,
                content=request.content,
                headers=dict(request.headers) if request.headers is not None else None,
            )
        except httpx.TimeoutException as exc:
            raise HTTPTimeoutError(request, attempts=1, reason=str(exc)) from exc
        except httpx.TransportError as exc:
            raise HTTPTransportError(request, attempts=1, reason=str(exc)) from exc
        except httpx.HTTPError as exc:
            raise HTTPError(str(exc), request=request) from exc

        return HTTPResponse(
            request=request,
            status=response.status_code,
            headers=Headers(response.headers),
            content=response.content,
        )

    async def close(self) -> None:
        """Closes the underlying `httpx.AsyncClient` connection pool."""
        await self._client.aclose()


class HTTPClient:
    """Thin synchronous wrapper around `httpx.Client`."""

    def __init__(self, config: HTTPClientConfig) -> None:
        self._config = config
        self._client = httpx.Client(
            timeout=config.timeout,
            verify=config.verify_ssl,
        )

    def send(self, request: HTTPRequest) -> HTTPResponse:
        """Sends an HTTP request once and returns an `HTTPResponse`."""
        try:
            response = self._client.request(
                method=request.method,
                url=request.path,
                json=request.json,
                content=request.content,
                headers=dict(request.headers) if request.headers is not None else None,
            )
        except httpx.TimeoutException as exc:
            raise HTTPTimeoutError(request, attempts=1, reason=str(exc)) from exc
        except httpx.TransportError as exc:
            raise HTTPTransportError(request, attempts=1, reason=str(exc)) from exc
        except httpx.HTTPError as exc:
            raise HTTPError(str(exc), request=request) from exc

        return HTTPResponse(
            request=request,
            status=response.status_code,
            headers=Headers(response.headers),
            content=response.content,
        )

    def close(self) -> None:
        """Closes the underlying `httpx.Client` connection pool."""
        self._client.close()


def body_excerpt(response: HTTPResponse) -> str:
    """Returns a bounded text snippet of the response body for diagnostics."""
    return response.text(limit=BODY_EXCERPT_LIMIT)


def validate_http_url(url: str) -> str:
    """Ensures `url` is a valid absolute HTTP(S) URL, preventing unsafe schemes."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in _ALLOWED_SCHEMES or not parsed.netloc:
        raise ValueError(f"Expected an http(s) URL, got {url!r}")
    return cleaned


async def send(client: AsyncHTTPClient, request: HTTPRequest) -> HTTPResponse:
    """Sends a request once, translating transport errors into `pipefysdk` errors."""
    where = f"({request.method} {request.path})"
    try:
        return await client.send(request)
    except HTTPTimeoutError as exc:
        raise PipefyTimeoutError(f"Pipefy did not answer in time {where}") from exc
    except HTTPTransportError as exc:
        cause_name = (
            type(exc.__cause__).__name__ if exc.__cause__ is not None else type(exc).__name__
        )
        raise PipefyUnavailableError(f"Could not reach Pipefy {where}: {cause_name}") from exc
    except HTTPError as exc:
        raise PipefyError(f"Could not complete the request to Pipefy {where}") from exc


def send_sync(client: HTTPClient, request: HTTPRequest) -> HTTPResponse:
    """Synchronous twin of `send` with identical error translation."""
    where = f"({request.method} {request.path})"
    try:
        return client.send(request)
    except HTTPTimeoutError as exc:
        raise PipefyTimeoutError(f"Pipefy did not answer in time {where}") from exc
    except HTTPTransportError as exc:
        cause_name = (
            type(exc.__cause__).__name__ if exc.__cause__ is not None else type(exc).__name__
        )
        raise PipefyUnavailableError(f"Could not reach Pipefy {where}: {cause_name}") from exc
    except HTTPError as exc:
        raise PipefyError(f"Could not complete the request to Pipefy {where}") from exc
