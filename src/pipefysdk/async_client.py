import base64
import binascii
from typing import Iterable, List, Optional

import httpx

from pipefysdk.http_client import AsyncHttpClient
from pipefysdk.queries.query_cards import GraphQLQueries
from pipefysdk.mutations.mutation_cards import GraphQLMutations
from pipefysdk.models.models import FieldAttribute
from pipefysdk.utils.constraints import DEFAULT_BASE64, DEFAULT_NAME
from pipefysdk.errors.card_create_pipefy_error import CardCreatePipefyError
from pipefysdk.errors.card_move_pipefy_error import CardMovePipefyError
from pipefysdk.errors.search_field_pipefy_error import SearchFieldPipefyError


class AsyncPipefySDK:
    """
    Async client for the Pipefy API covering the core card/phase/organization
    operations. Shares the same GraphQL builders as the sync ``PipefySDK``.

    Use as an async context manager to reuse the underlying connection pool::

        async with AsyncPipefySDK(token, url) as pipefy:
            card = await pipefy.get_card_info(123)
    """

    def __init__(self, token: str, url: str) -> None:
        headers = {
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json',
        }
        self.http_client = AsyncHttpClient(url, headers)
        self.queries = GraphQLQueries()
        self.mutations = GraphQLMutations()

    async def request(self, query: str) -> dict:
        return await self.http_client.post(query)

    async def aclose(self) -> None:
        await self.http_client.aclose()

    async def __aenter__(self) -> "AsyncPipefySDK":
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()

    @staticmethod
    def _fields_as_dict(fields: list) -> dict:
        return {
            field.get("field", {}).get("id"): field.get("value")
            for field in fields
        }

    async def get_card_info(self, card_id: int, selection: Optional[Iterable[str]] = None) -> dict:
        query = self.queries.get_card(card_id=card_id, selection=selection)
        response = await self.request(query)
        if 'errors' in response:
            raise SearchFieldPipefyError(f"Failed to get card info: {response['errors']}")
        return response.get("data", {}).get("card")

    async def search_value_in_field(self, card_id: int, field_id: str) -> Optional[str]:
        query = self.queries.search_fields_in_card(card_id)
        response = await self.request(query)
        if 'errors' in response:
            raise SearchFieldPipefyError(f"Field not found: {response['errors']}")
        fields = response.get("data", {}).get("card", {}).get("fields", [])
        return self._fields_as_dict(fields).get(field_id)

    async def search_multiple_values_in_fields(self, card_id: int, field_ids: list) -> dict:
        query = self.queries.search_fields_in_card(card_id)
        response = await self.request(query)
        if 'errors' in response:
            raise SearchFieldPipefyError(f"Field not found: {response['errors']}")
        fields = response.get("data", {}).get("card", {}).get("fields", [])
        fields_map = self._fields_as_dict(fields)
        return {field_id: fields_map.get(field_id) for field_id in field_ids}

    async def update_single_card_field(self, card_id: str, field_id: str, new_value: str) -> dict:
        mutation = self.mutations.mutation_update_card_field(card_id, field_id, new_value)
        response = await self.request(mutation)
        return response.get("data", {}).get("updateFieldsValues", {})

    async def update_multiple_card_fields(self, card_id: str, fields: list) -> dict:
        mutation = self.mutations.mutation_update_card_field(card_id, fields=fields)
        response = await self.request(mutation)
        return response.get("data", {}).get("updateFieldsValues", {})

    async def create_card(self, pipe_id: int, fields: List[FieldAttribute]) -> dict:
        mutation = self.mutations.mutation_create_card(pipe_id, fields)
        response = await self.request(mutation)
        if 'errors' in response:
            raise CardCreatePipefyError(f"Failed to create card: {response['errors']}")
        return response

    async def delete_card(self, card_id: int) -> dict:
        mutation = self.mutations.mutation_delete_card(card_id)
        return await self.request(mutation)

    async def move_card_to_phase(self, new_phase_id: int, card_id: int) -> dict:
        mutation = self.mutations.mutation_move_card_to_phase(card_id=card_id, phase_id=new_phase_id)
        response = await self.request(mutation)
        if 'errors' in response:
            raise CardMovePipefyError(
                f"{response['errors']}. Probably, you have required fields empty in your card.")
        return response

    async def get_users_from_organization(self, organization_id: int) -> list:
        users = []
        after: Optional[str] = None
        while True:
            query = self.queries.get_organization_members(organization_id, after=after)
            response = await self.request(query)
            if 'errors' in response:
                raise PermissionError("Permission denied. you dont have access to this organization")
            members = response.get("data", {}).get("organization", {}).get("members", {})
            for edge in members.get("edges", []):
                user = edge.get("node", {}).get("user")
                if user:
                    users.append(user)
            page_info = members.get("pageInfo", {})
            if not page_info.get("hasNextPage"):
                break
            after = page_info.get("endCursor")
        return users

    async def _upload_to_presigned(self, organization_id: int, file_base64: str, file_name: str) -> str:
        """Decode a base64 file, upload it to a Pipefy presigned URL and return
        the storage path to attach. Shared by upload/attach and email flows."""
        try:
            file_bytes = base64.b64decode(file_base64)
        except binascii.Error:
            raise ValueError("Invalid base64 file content")

        mutation = self.mutations.mutation_create_pre_assigned_url(organization_id, file_name)
        response = await self.request(mutation)
        if 'errors' in response:
            raise PermissionError("You need to be on the enterprise plan to use this feature")

        presigned_url = response['data']['createPresignedUrl']['url']
        async with httpx.AsyncClient() as client:
            upload_response = await client.put(
                presigned_url, content=file_bytes, headers={'Content-Type': 'application/pdf'})
            upload_response.raise_for_status()
        return presigned_url.split('.com/')[1].split('?')[0]

    async def upload_and_attach_file(self, card_id: int, organization_id: int, field_id: str,
        file_base64: str = DEFAULT_BASE64, file_name: str = DEFAULT_NAME) -> dict:
        path_to_send = await self._upload_to_presigned(organization_id, file_base64, file_name)
        mutation = self.mutations.mutation_update_card_field(card_id, field_id, path_to_send)
        return await self.request(mutation)

    async def send_email(self, card_id: int, repo_id: int, from_email: str,
        subject: str, text: str, to_email: str) -> dict:
        mutation_create_email = self.mutations.mutation_create_inbox_email(
            card_id, repo_id, from_email, subject, text, to_email)
        response_create_email = await self.request(mutation_create_email)
        if 'errors' in response_create_email:
            raise RuntimeError(f"Failed to create inbox email: {response_create_email['errors']}")

        email_id = response_create_email['data']['createInboxEmail']['inbox_email']['id']
        mutation_send_email = self.mutations.mutation_send_inbox_email(email_id)
        return await self.request(mutation_send_email)

    async def send_email_with_attachment(self, card_id: int, repo_id: int, from_email: str,
        subject: str, text: str, organization_id: int, to_email: str,
        file_base64: str = DEFAULT_BASE64, file_name: str = DEFAULT_NAME) -> dict:
        path_to_send = await self._upload_to_presigned(organization_id, file_base64, file_name)

        mutation_create_email = self.mutations.mutation_create_inbox_email_with_attachment(
            card_id, repo_id, from_email, subject, text, to_email, path_to_send, file_name)
        response_create_email = await self.request(mutation_create_email)
        if 'errors' in response_create_email:
            raise RuntimeError(f"Failed to create inbox email: {response_create_email['errors']}")

        email_id = response_create_email['data']['createInboxEmail']['inbox_email']['id']
        mutation_send_email = self.mutations.mutation_send_inbox_email(email_id)
        return await self.request(mutation_send_email)
