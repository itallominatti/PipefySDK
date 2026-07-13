import logging
import time
import httpx
from pipefysdk.errors.http_request_pipefy_error import HttpRequestPipefyError


class HttpClient:
    def __init__(self, url: str, headers: dict, timeout_connection: int = 10, max_attempts: int = 5, retry_delay: int = 2) -> None:
        self.url = url
        self.headers = headers
        self.timeout_connection = timeout_connection
        self.max_attempts = max_attempts
        self.retry_delay = retry_delay
        self.logger = logging.getLogger(__name__)
        # Reuse a single client so connections are pooled/kept alive across
        # requests instead of opening a new socket on every call.
        self._client = httpx.Client(timeout=timeout_connection)

    def post(self, query: str) -> dict:
        attempt = 0
        while attempt < self.max_attempts:
            try:
                response = self._client.post(
                    self.url,
                    headers=self.headers,
                    json={"query": query},
                )
                response.raise_for_status()
                return response.json()
            except httpx.HTTPStatusError as e:
                self.logger.error(f"HTTP error occurred: {e}")
                if e.response.status_code == 401:
                    raise HttpRequestPipefyError(
                        message="Unauthorized. For more information, visit: https://developers.pipefy.com/reference/status-and-error-handling")
                elif e.response.status_code == 429:
                    self.logger.info(f"Throttling detected. Retrying in {self.retry_delay} seconds...")
                    time.sleep(self.retry_delay)
                    attempt += 1
                else:
                    raise
            except httpx.RequestError as e:
                self.logger.error(f"Request error occurred: {e}")
                time.sleep(self.retry_delay)
                attempt += 1
        raise HttpRequestPipefyError(
            message="Max attempts reached. For more information, visit: https://developers.pipefy.com/reference/status-and-error-handling")

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "HttpClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


class AsyncHttpClient:
    """Async counterpart of HttpClient, backed by httpx.AsyncClient."""

    def __init__(self, url: str, headers: dict, timeout_connection: int = 10, max_attempts: int = 5, retry_delay: int = 2) -> None:
        self.url = url
        self.headers = headers
        self.timeout_connection = timeout_connection
        self.max_attempts = max_attempts
        self.retry_delay = retry_delay
        self.logger = logging.getLogger(__name__)
        self._client = httpx.AsyncClient(timeout=timeout_connection)

    async def post(self, query: str) -> dict:
        import asyncio

        attempt = 0
        while attempt < self.max_attempts:
            try:
                response = await self._client.post(
                    self.url,
                    headers=self.headers,
                    json={"query": query},
                )
                response.raise_for_status()
                return response.json()
            except httpx.HTTPStatusError as e:
                self.logger.error(f"HTTP error occurred: {e}")
                if e.response.status_code == 401:
                    raise HttpRequestPipefyError(
                        message="Unauthorized. For more information, visit: https://developers.pipefy.com/reference/status-and-error-handling")
                elif e.response.status_code == 429:
                    self.logger.info(f"Throttling detected. Retrying in {self.retry_delay} seconds...")
                    await asyncio.sleep(self.retry_delay)
                    attempt += 1
                else:
                    raise
            except httpx.RequestError as e:
                self.logger.error(f"Request error occurred: {e}")
                await asyncio.sleep(self.retry_delay)
                attempt += 1
        raise HttpRequestPipefyError(
            message="Max attempts reached. For more information, visit: https://developers.pipefy.com/reference/status-and-error-handling")

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> "AsyncHttpClient":
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()
