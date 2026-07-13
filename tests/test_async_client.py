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


def test_async_send_email():
    create = {"data": {"createInboxEmail": {"inbox_email": {"id": "e1", "state": "draft"}}}}
    sent = {"data": {"sendInboxEmail": {"success": True}}}
    sdk = build_sdk([create, sent])

    async def run():
        return await sdk.send_email(1, 2, "a@x.com", "sub", "txt", "b@x.com")

    assert asyncio.run(run()) == sent


def test_async_upload_and_attach_uses_presigned_path():
    attach_resp = {"data": {"updateFieldsValues": {"success": True}}}
    sdk = build_sdk([attach_resp])

    async def fake_upload(organization_id, file_base64, file_name):
        return "path/to/file"

    sdk._upload_to_presigned = fake_upload

    async def run():
        return await sdk.upload_and_attach_file(1, 2, "field", "b64", "f.png")

    assert asyncio.run(run()) == attach_resp
