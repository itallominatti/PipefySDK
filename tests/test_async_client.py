import asyncio

from pipefysdk.async_client import AsyncPipefySDK


class FakeAsyncHttp:
    """Stands in for AsyncHttpClient; returns queued responses."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    async def post(self, query):
        response = self.responses[self.calls]
        self.calls += 1
        return response

    async def aclose(self):
        pass


def build_sdk(responses):
    sdk = AsyncPipefySDK(token="t", url="http://example.com")
    sdk.http_client = FakeAsyncHttp(responses)
    return sdk


def test_async_search_value_in_field():
    response = {
        "data": {
            "card": {
                "fields": [{"field": {"id": "email"}, "value": "a@b.com"}]
            }
        }
    }
    sdk = build_sdk([response])

    async def run():
        async with sdk:
            return await sdk.search_value_in_field(1, "email")

    assert asyncio.run(run()) == "a@b.com"


def test_async_get_users_paginates():
    def page(users, has_next, cursor=None):
        return {
            "data": {
                "organization": {
                    "members": {
                        "edges": [{"node": {"user": u}} for u in users],
                        "pageInfo": {"hasNextPage": has_next, "endCursor": cursor},
                    }
                }
            }
        }

    sdk = build_sdk([
        page([{"email": "a@x.com"}], True, "C1"),
        page([{"email": "b@x.com"}], False),
    ])

    async def run():
        return await sdk.get_users_from_organization(1)

    users = asyncio.run(run())
    assert [u["email"] for u in users] == ["a@x.com", "b@x.com"]
