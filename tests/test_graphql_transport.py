import json

import httpx
import pytest

from pipefysdk import (
    PipefyAuthError,
    PipefyClient,
    PipefyConfig,
    PipefyError,
    PipefyGraphQLError,
    PipefyNotFoundError,
    PipefyRateLimitError,
    PipefyRejectedError,
    PipefyTimeoutError,
    PipefyUnavailableError,
)
from pipefysdk._http import (
    AsyncHTTPClient,
    HTTPClientConfig,
    HTTPError,
    HTTPRequest,
    HTTPResponse,
)
from tests.conftest import FakeServer, noop_sleep


async def test_execute_sends_query_variables_and_bearer_token(
    server: FakeServer, config: PipefyConfig
) -> None:
    server.reply(httpx.Response(200, json={"data": {"me": {"id": "1"}}}))

    async with PipefyClient(config, sleep=noop_sleep) as client:
        data = await client.execute("query($x: ID!) { me(id: $x) { id } }", {"x": "1"})

    assert data == {"me": {"id": "1"}}
    req = server.last
    assert req.headers["authorization"] == "Bearer test-pipefy-token"
    assert json.loads(req.content) == {
        "query": "query($x: ID!) { me(id: $x) { id } }",
        "variables": {"x": "1"},
    }


async def test_execute_token_override_and_validation(
    server: FakeServer, config: PipefyConfig
) -> None:
    server.reply(httpx.Response(200, json={"data": {"ok": True}}))

    async with PipefyClient(config, sleep=noop_sleep) as client:
        await client.execute("{ ok }", token="Bearer custom-tok")
        assert server.last.headers["authorization"] == "Bearer custom-tok"

        with pytest.raises(ValueError, match="token override"):
            await client.execute("{ ok }", token="   ")

        with pytest.raises(ValueError, match="token override"):
            await client.execute("{ ok }", token="Bearer  ")


async def test_injected_http_client_is_not_closed_by_pipefy_client(
    server: FakeServer, config: PipefyConfig
) -> None:
    server.reply(
        httpx.Response(200, json={"data": {"a": 1}}),
        httpx.Response(200, json={"data": {"b": 2}}),
    )
    injected = AsyncHTTPClient(HTTPClientConfig(base_url=config.base_url))
    try:
        async with PipefyClient(config, http_client=injected, sleep=noop_sleep) as client:
            assert await client.execute("{ a }") == {"a": 1}
        resp = await injected.send(HTTPRequest.post(config.base_url, json={"query": "{ b }"}))
        assert resp.json() == {"data": {"b": 2}}
    finally:
        await injected.close()


async def test_http_auth_errors_never_retry(server: FakeServer, config: PipefyConfig) -> None:
    server.reply(httpx.Response(401, text="Unauthorized"))

    async with PipefyClient(config, sleep=noop_sleep) as client:
        with pytest.raises(PipefyAuthError) as exc_info:
            await client.execute("{ ok }", retryable=True)

    assert exc_info.value.status == 401
    assert len(server.requests) == 1


async def test_http_4xx_rejected_never_retries(server: FakeServer, config: PipefyConfig) -> None:
    server.reply(httpx.Response(400, text="Bad request"))

    async with PipefyClient(config, sleep=noop_sleep) as client:
        with pytest.raises(PipefyRejectedError) as exc_info:
            await client.execute("{ ok }", retryable=True)

    assert exc_info.value.status == 400
    assert len(server.requests) == 1


async def test_http_429_retries_with_retry_after_then_succeeds(
    server: FakeServer, config: PipefyConfig
) -> None:
    sleeps: list[float] = []

    async def record_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    server.reply(
        httpx.Response(429, text="slow down", headers={"Retry-After": "1.5"}),
        httpx.Response(429, text="slow down", headers={"Retry-After": "not-a-number"}),
        httpx.Response(200, json={"data": {"ok": True}}),
    )

    async with PipefyClient(config, sleep=record_sleep) as client:
        assert await client.execute("mutation { ok }", retryable=False) == {"ok": True}

    assert sleeps == [1.5, 0.4]


async def test_http_429_exhausted_raises_rate_limit_error(
    server: FakeServer, config: PipefyConfig
) -> None:
    server.reply(
        httpx.Response(429, text="limit", headers={"Retry-After": "2"}),
        httpx.Response(429, text="limit", headers={"Retry-After": "2"}),
        httpx.Response(429, text="limit", headers={"Retry-After": "2"}),
    )

    async with PipefyClient(config, sleep=noop_sleep) as client:
        with pytest.raises(PipefyRateLimitError) as exc_info:
            await client.execute("{ ok }")

    assert exc_info.value.retry_after == 2.0
    assert len(server.requests) == 3


async def test_http_5xx_retries_only_when_retryable(
    server: FakeServer, config: PipefyConfig
) -> None:
    server.reply(
        httpx.Response(503, text="unavailable"),
        httpx.Response(200, json={"data": {"ok": True}}),
    )
    async with PipefyClient(config, sleep=noop_sleep) as client:
        assert await client.execute("{ ok }", retryable=True) == {"ok": True}
    assert len(server.requests) == 2

    server.reply(httpx.Response(502, text="bad gateway"))
    async with PipefyClient(config, sleep=noop_sleep) as client:
        with pytest.raises(PipefyUnavailableError) as exc_info:
            await client.execute("mutation { ok }", retryable=False)
    assert exc_info.value.status == 502
    assert len(server.requests) == 3


async def test_http_5xx_exhausted_on_retryable_raises_unavailable(
    server: FakeServer, config: PipefyConfig
) -> None:
    server.reply(
        httpx.Response(500, text="err"),
        httpx.Response(500, text="err"),
        httpx.Response(500, text="err"),
    )
    async with PipefyClient(config, sleep=noop_sleep) as client:
        with pytest.raises(PipefyUnavailableError):
            await client.execute("{ ok }", retryable=True)
    assert len(server.requests) == 3


async def test_network_and_timeout_errors_retry_only_when_retryable(
    server: FakeServer, config: PipefyConfig
) -> None:
    server.reply(
        httpx.ReadTimeout("timed out"),
        httpx.ConnectError("connection reset"),
        httpx.Response(200, json={"data": {"ok": True}}),
    )
    async with PipefyClient(config, sleep=noop_sleep) as client:
        assert await client.execute("{ ok }", retryable=True) == {"ok": True}
    assert len(server.requests) == 3

    server.reply(httpx.ReadTimeout("timed out"))
    async with PipefyClient(config, sleep=noop_sleep) as client:
        with pytest.raises(PipefyTimeoutError):
            await client.execute("mutation { ok }", retryable=False)


async def test_generic_http_error_translates_to_pipefy_error(config: PipefyConfig) -> None:
    class BrokenHTTPClient(AsyncHTTPClient):
        async def send(self, request: HTTPRequest) -> HTTPResponse:
            raise HTTPError("unexpected client error", request=request)

    injected = BrokenHTTPClient(HTTPClientConfig(base_url=config.base_url))
    try:
        async with PipefyClient(config, http_client=injected, sleep=noop_sleep) as client:
            with pytest.raises(PipefyError, match="Could not complete"):
                await client.execute("{ ok }")
    finally:
        await injected.close()


async def test_malformed_json_and_missing_data(server: FakeServer, config: PipefyConfig) -> None:
    server.reply(
        httpx.Response(200, text="not-json"),
        httpx.Response(200, json=["not", "an", "object"]),
        httpx.Response(200, json={"data": None}),
    )

    async with PipefyClient(config, sleep=noop_sleep) as client:
        with pytest.raises(PipefyError, match="not valid JSON"):
            await client.execute("{ ok }")
        with pytest.raises(PipefyError, match="JSON root must be an object"):
            await client.execute("{ ok }")
        with pytest.raises(PipefyError, match="missing 'data'"):
            await client.execute("{ ok }")


async def test_graphql_error_codes_mapping_and_retry(
    server: FakeServer, config: PipefyConfig
) -> None:
    server.reply(
        httpx.Response(
            200,
            json={
                "data": None,
                "errors": [
                    {
                        "message": "Rate limit reached",
                        "extensions": {"code": "USAGE_LIMIT_EXCEEDED", "correlation_id": "c1"},
                        "path": ["card", 0],
                    }
                ],
            },
        ),
        httpx.Response(200, json={"data": {"ok": True}}),
    )
    async with PipefyClient(config, sleep=noop_sleep) as client:
        assert await client.execute("{ ok }") == {"ok": True}

    single_cfg = PipefyConfig(token="tok", max_attempts=1)
    server.reply(
        httpx.Response(
            200,
            json={
                "errors": [
                    {"message": "Limit exceeded", "extensions": {"code": "USAGE_LIMIT_EXCEEDED"}}
                ]
            },
        )
    )
    async with PipefyClient(single_cfg, sleep=noop_sleep) as client:
        with pytest.raises(PipefyRateLimitError):
            await client.execute("{ ok }")

    server.reply(
        httpx.Response(
            200,
            json={"errors": [{"message": "Invalid token", "extensions": {"code": "UNAUTHORIZED"}}]},
        )
    )
    async with PipefyClient(single_cfg, sleep=noop_sleep) as client:
        with pytest.raises(PipefyAuthError):
            await client.execute("{ ok }")

    server.reply(
        httpx.Response(
            200,
            json={
                "errors": [
                    {"message": "Card not found", "extensions": {"code": "RESOURCE_NOT_FOUND"}}
                ]
            },
        )
    )
    async with PipefyClient(single_cfg, sleep=noop_sleep) as client:
        with pytest.raises(PipefyNotFoundError):
            await client.execute("{ ok }")

    server.reply(
        httpx.Response(
            200,
            json={
                "errors": [
                    {
                        "message": "Invalid input",
                        "extensions": {"code": "INVALID_INPUT", "correlation_id": "corr-99"},
                        "path": ["createCard"],
                    },
                    "raw error string",
                ]
            },
        )
    )
    async with PipefyClient(single_cfg, sleep=noop_sleep) as client:
        with pytest.raises(PipefyGraphQLError) as exc_info:
            await client.execute("mutation { createCard }")
    assert exc_info.value.codes == ("INVALID_INPUT",)
    assert exc_info.value.correlation_ids == ("corr-99",)
    assert exc_info.value.errors[0].path == ("createCard",)
    assert exc_info.value.errors[1].message == "raw error string"
