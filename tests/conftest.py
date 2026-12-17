from collections.abc import Callable
from typing import Any

import httpx
from pytest import MonkeyPatch, fixture

from pipefysdk import PipefyConfig

type Reply = httpx.Response | Exception | Callable[[httpx.Request], httpx.Response]


class FakeServer:
    """Answers the client's requests with queued replies, in order, and records them."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self._replies: list[Reply] = []

    def reply(self, *replies: Reply) -> None:
        self._replies.extend(replies)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if not self._replies:
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")

        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, httpx.Response):
            return reply
        return reply(request)

    @property
    def last(self) -> httpx.Request:
        return self.requests[-1]


async def noop_sleep(_seconds: float) -> None:
    return None


def noop_sleep_sync(_seconds: float) -> None:
    return None


@fixture
def config() -> PipefyConfig:
    return PipefyConfig(token="test-pipefy-token", max_attempts=3)


@fixture
def server(monkeypatch: MonkeyPatch) -> FakeServer:
    """Routes every AsyncClient created during the test to a FakeServer instead of the network."""
    fake = FakeServer()
    transport = httpx.MockTransport(fake.handle)
    real_async_client = httpx.AsyncClient

    def async_client(**options: Any) -> httpx.AsyncClient:
        return real_async_client(transport=transport, **options)

    monkeypatch.setattr(httpx, "AsyncClient", async_client)
    return fake
