from typing import Any

import httpx
from pytest import MonkeyPatch, fixture

from tests.conftest import FakeServer


@fixture
def server(monkeypatch: MonkeyPatch) -> FakeServer:
    """Routes every sync `httpx.Client` created during the test to a FakeServer."""
    fake = FakeServer()
    transport = httpx.MockTransport(fake.handle)
    real_client = httpx.Client

    def sync_client(**options: Any) -> httpx.Client:
        return real_client(transport=transport, **options)

    monkeypatch.setattr(httpx, "Client", sync_client)
    return fake
