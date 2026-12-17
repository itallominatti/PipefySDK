import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping
from types import TracebackType
from typing import Any, Self

from pipefysdk import _graphql as gql
from pipefysdk._config import PipefyConfig, normalize_token
from pipefysdk._errors import (
    FieldUserError,
    GraphQLErrorItem,
    PipefyAuthError,
    PipefyError,
    PipefyGraphQLError,
    PipefyNotFoundError,
    PipefyRateLimitError,
    PipefyRejectedError,
    PipefyTimeoutError,
    PipefyUnavailableError,
    PipefyUserErrorsError,
)
from pipefysdk._http import (
    AsyncHTTPClient,
    HTTPClientConfig,
    HTTPRequest,
    HTTPResponse,
    body_excerpt,
    send,
    validate_http_url,
)
from pipefysdk._models import (
    Attachment,
    Card,
    CardField,
    CardPage,
    Comment,
    EmailAttachmentInput,
    FieldAttribute,
    FieldUpdateOperation,
    FieldValueUpdate,
    InboxEmail,
    Phase,
    Pipe,
    PipefyID,
    PipeReportExport,
    PipeReportExportState,
    TableRecord,
    TableRecordPage,
    User,
    Webhook,
    parse_attachment,
    parse_card,
    parse_card_connection,
    parse_card_field,
    parse_comment_mapping,
    parse_inbox_email,
    parse_phase,
    parse_pipe,
    parse_pipe_report_export,
    parse_table_record,
    parse_table_record_connection,
    parse_user,
    parse_webhook,
    parse_webhook_mapping,
)
from pipefysdk._webhooks import WebhookAction

_AUTH_STATUSES = frozenset({401, 403})
_TOO_MANY_REQUESTS = 429
_MAX_BACKOFF = 4.0
_MAX_PAGE_SIZE = 50

logger = logging.getLogger("pipefysdk")


class PipefyClient:
    """Async client for the Pipefy GraphQL API (https://developers.pipefy.com/graphql).

    Create one client per process and reuse it so it keeps a connection pool.
    Close it on shutdown via `aclose()` or `async with PipefyClient(config) as pipefy:`.
    """

    def __init__(
        self,
        config: PipefyConfig,
        *,
        http_client: AsyncHTTPClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        """Initializes the client.

        `http_client` is intended for tests and custom transports: its own retry policy is
        bypassed on every call and it is not closed by `aclose()`. `sleep` waits between
        retries and export polls; tests replace it to run instantly.
        """
        self._config = config
        self._owns_http = http_client is None
        self._http = http_client or AsyncHTTPClient(
            HTTPClientConfig(
                base_url=config.base_url,
                timeout=config.timeout,
                verify_ssl=config.verify_ssl,
            )
        )
        self._sleep = sleep

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.close()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def execute(
        self,
        query: str,
        variables: Mapping[str, Any] | None = None,
        *,
        token: str | None = None,
        retryable: bool = False,
    ) -> dict[str, Any]:
        """Executes any GraphQL query or mutation and returns the unwrapped `data` object.

        Rate-limited calls (HTTP 429 or GraphQL `USAGE_LIMIT_EXCEEDED`) are retried up to
        `config.max_attempts` for both queries and mutations. Transient network, timeout
        and HTTP 5xx failures are retried only when `retryable=True` (used automatically
        by read queries).
        """
        effective_token = self._resolve_token(token)
        payload: dict[str, Any] = {"query": query}
        if variables is not None:
            payload["variables"] = dict(variables)
        headers = {
            "Authorization": f"Bearer {effective_token}",
            "Content-Type": "application/json",
        }
        attempts = self._config.max_attempts

        attempt = 0
        while True:
            attempt += 1
            last = attempt >= attempts
            try:
                response = await send(
                    self._http,
                    HTTPRequest.post(self._config.base_url, json=payload, headers=headers),
                )
            except PipefyUnavailableError as exc:
                if not retryable or last:
                    raise
                logger.warning("Pipefy request failed (attempt %d): %s", attempt, exc)
                await self._backoff(attempt)
                continue

            status = response.status
            if status in _AUTH_STATUSES:
                raise PipefyAuthError(
                    f"Pipefy refused the token (HTTP {status})",
                    status=status,
                    body=body_excerpt(response),
                )
            if status == _TOO_MANY_REQUESTS:
                retry_after = _parse_retry_after(response)
                if last:
                    raise PipefyRateLimitError(
                        "Pipefy rate limit exceeded (HTTP 429)",
                        status=status,
                        body=body_excerpt(response),
                        retry_after=retry_after,
                    )
                logger.warning("Pipefy rate limited request (attempt %d)", attempt)
                await self._backoff(attempt, retry_after=retry_after)
                continue
            if status >= 500:
                if not retryable or last:
                    raise PipefyUnavailableError(
                        f"Pipefy returned HTTP {status}",
                        status=status,
                        body=body_excerpt(response),
                    )
                logger.warning("Pipefy returned HTTP %d (attempt %d)", status, attempt)
                await self._backoff(attempt)
                continue
            if status != 200:
                raise PipefyRejectedError(
                    f"Pipefy rejected the request (HTTP {status})",
                    status=status,
                    body=body_excerpt(response),
                )

            body = _parse_json_object(response)
            raw_errors = body.get("errors")
            if isinstance(raw_errors, list) and raw_errors:
                items = _parse_graphql_errors(raw_errors)
                if _has_code(items, "USAGE_LIMIT_EXCEEDED") and not last:
                    logger.warning("Pipefy GraphQL USAGE_LIMIT_EXCEEDED (attempt %d)", attempt)
                    await self._backoff(attempt)
                    continue
                _raise_for_graphql_errors(items)

            data = body.get("data")
            if not isinstance(data, Mapping):
                raise PipefyError("Unexpected GraphQL response from Pipefy: missing 'data' object")
            return dict(data)

    async def get_card(self, card_id: PipefyID, *, full: bool = False) -> Card:
        """Fetches a card by ID.

        Set `full=True` to also retrieve comments, `parent_relations`, `phases_history`,
        and audit counters (higher GraphQL query complexity).
        """
        query = gql.CARD_FULL_QUERY if full else gql.CARD_QUERY
        data = await self.execute(query, {"id": str(card_id)}, retryable=True)
        raw_card = _require_mapping(data.get("card"), resource="card", resource_id=card_id)
        return parse_card(raw_card)

    async def get_card_fields(self, card_id: PipefyID) -> tuple[CardField, ...]:
        """Fetches only the fields of a card (low query complexity)."""
        data = await self.execute(gql.CARD_FIELDS_QUERY, {"id": str(card_id)}, retryable=True)
        raw_card = _require_mapping(data.get("card"), resource="card", resource_id=card_id)
        raw_fields = raw_card.get("fields")
        if not isinstance(raw_fields, list):
            return ()
        return tuple(
            parsed for item in raw_fields if (parsed := parse_card_field(item)) is not None
        )

    async def get_card_attachments(self, card_id: PipefyID) -> tuple[Attachment, ...]:
        """Fetches only the file attachments of a card."""
        data = await self.execute(gql.CARD_ATTACHMENTS_QUERY, {"id": str(card_id)}, retryable=True)
        raw_card = _require_mapping(data.get("card"), resource="card", resource_id=card_id)
        raw_attachments = raw_card.get("attachments")
        if not isinstance(raw_attachments, list):
            return ()
        return tuple(
            parsed for item in raw_attachments if (parsed := parse_attachment(item)) is not None
        )

    async def get_card_with_child_relations(self, card_id: PipefyID) -> Card:
        """Fetches a card's fields together with its connected `child_relations`."""
        data = await self.execute(
            gql.CARD_CHILD_RELATIONS_QUERY,
            {"id": str(card_id)},
            retryable=True,
        )
        raw_card = _require_mapping(data.get("card"), resource="card", resource_id=card_id)
        return parse_card(raw_card)

    async def find_cards(
        self,
        pipe_id: PipefyID,
        field_id: str,
        field_value: str,
        *,
        first: int = _MAX_PAGE_SIZE,
        after: str | None = None,
    ) -> CardPage:
        """Searches cards in a pipe by exact field match (`findCards`)."""
        _validate_page_size(first)
        variables: dict[str, Any] = {
            "pipeId": str(pipe_id),
            "search": {"fieldId": field_id, "fieldValue": field_value},
            "first": first,
            "after": after,
        }
        data = await self.execute(gql.FIND_CARDS_QUERY, variables, retryable=True)
        return parse_card_connection(data.get("findCards"))

    async def find_all_cards(
        self,
        pipe_id: PipefyID,
        field_id: str,
        field_value: str,
        *,
        page_size: int = _MAX_PAGE_SIZE,
        max_pages: int = 100,
    ) -> tuple[Card, ...]:
        """Paginates through all matching cards returned by `find_cards`."""
        return await _collect_pages(
            lambda cursor: self.find_cards(
                pipe_id, field_id, field_value, first=page_size, after=cursor
            ),
            max_pages=max_pages,
        )

    async def list_pipe_cards(
        self,
        pipe_id: PipefyID,
        *,
        first: int = _MAX_PAGE_SIZE,
        after: str | None = None,
        filter: Mapping[str, Any] | None = None,
    ) -> CardPage:
        """Lists one page of cards from a pipe (`allCards`)."""
        _validate_page_size(first)
        variables: dict[str, Any] = {
            "pipeId": str(pipe_id),
            "first": first,
            "after": after,
            "filter": dict(filter) if filter is not None else None,
        }
        data = await self.execute(gql.ALL_CARDS_QUERY, variables, retryable=True)
        return parse_card_connection(data.get("allCards"))

    async def list_all_pipe_cards(
        self,
        pipe_id: PipefyID,
        *,
        page_size: int = _MAX_PAGE_SIZE,
        max_pages: int = 100,
        filter: Mapping[str, Any] | None = None,
    ) -> tuple[Card, ...]:
        """Paginates through all cards of a pipe using `list_pipe_cards`."""
        return await _collect_pages(
            lambda cursor: self.list_pipe_cards(
                pipe_id, first=page_size, after=cursor, filter=filter
            ),
            max_pages=max_pages,
        )

    async def list_phase_cards(
        self,
        phase_id: PipefyID,
        *,
        first: int = _MAX_PAGE_SIZE,
        after: str | None = None,
    ) -> CardPage:
        """Lists one page of cards currently in a phase (`phase.cards`)."""
        _validate_page_size(first)
        variables: dict[str, Any] = {"id": str(phase_id), "first": first, "after": after}
        data = await self.execute(gql.PHASE_CARDS_QUERY, variables, retryable=True)
        raw_phase = _require_mapping(data.get("phase"), resource="phase", resource_id=phase_id)
        return parse_card_connection(raw_phase.get("cards"))

    async def list_all_phase_cards(
        self,
        phase_id: PipefyID,
        *,
        page_size: int = _MAX_PAGE_SIZE,
        max_pages: int = 100,
    ) -> tuple[Card, ...]:
        """Paginates through all cards in a phase using `list_phase_cards`."""
        return await _collect_pages(
            lambda cursor: self.list_phase_cards(phase_id, first=page_size, after=cursor),
            max_pages=max_pages,
        )

    async def create_card(
        self,
        pipe_id: PipefyID,
        fields: Iterable[FieldAttribute] = (),
        *,
        title: str | None = None,
        phase_id: PipefyID | None = None,
        assignee_ids: Iterable[PipefyID] | None = None,
        label_ids: Iterable[PipefyID] | None = None,
        due_date: str | None = None,
        parent_ids: Iterable[PipefyID] | None = None,
    ) -> Card:
        """Creates a new card in a pipe (`createCard`)."""
        input_payload: dict[str, Any] = {
            "pipe_id": str(pipe_id),
            "fields_attributes": [item.to_graphql() for item in fields],
        }
        if title is not None:
            input_payload["title"] = title
        if phase_id is not None:
            input_payload["phase_id"] = str(phase_id)
        if assignee_ids is not None:
            input_payload["assignee_ids"] = [str(item) for item in assignee_ids]
        if label_ids is not None:
            input_payload["label_ids"] = [str(item) for item in label_ids]
        if due_date is not None:
            input_payload["due_date"] = due_date
        if parent_ids is not None:
            input_payload["parent_ids"] = [str(item) for item in parent_ids]

        data = await self.execute(gql.CREATE_CARD_MUTATION, {"input": input_payload})
        raw_card = _nested_mapping(data, "createCard", "card")
        return parse_card(raw_card)

    async def update_card(
        self,
        card_id: PipefyID,
        *,
        title: str | None = None,
        due_date: str | None = None,
        assignee_ids: Iterable[PipefyID] | None = None,
        label_ids: Iterable[PipefyID] | None = None,
    ) -> Card:
        """Updates card metadata such as title, due date, assignees or labels (`updateCard`)."""
        input_payload: dict[str, Any] = {"id": str(card_id)}
        if title is not None:
            input_payload["title"] = title
        if due_date is not None:
            input_payload["due_date"] = due_date
        if assignee_ids is not None:
            input_payload["assignee_ids"] = [str(item) for item in assignee_ids]
        if label_ids is not None:
            input_payload["label_ids"] = [str(item) for item in label_ids]
        if len(input_payload) == 1:
            raise ValueError("at least one attribute must be provided to update_card")

        data = await self.execute(gql.UPDATE_CARD_MUTATION, {"input": input_payload})
        raw_card = _nested_mapping(data, "updateCard", "card")
        return parse_card(raw_card)

    async def update_fields(
        self,
        node_id: PipefyID,
        values: Iterable[FieldValueUpdate],
    ) -> bool:
        """Batch-updates up to 30 fields on a card or database table record (`updateFieldsValues`).

        Raises `PipefyUserErrorsError` if Pipefy reports field-level validation `userErrors`
        or returns `success=False`.
        """
        payload_values = [item.to_graphql() for item in values]
        if not payload_values:
            raise ValueError("at least one FieldValueUpdate is required")
        input_payload = {"nodeId": str(node_id), "values": payload_values}
        data = await self.execute(gql.UPDATE_FIELDS_VALUES_MUTATION, {"input": input_payload})
        result = _require_payload_mapping(data.get("updateFieldsValues"), "updateFieldsValues")
        user_errors = _parse_user_errors(result.get("userErrors"))
        success = bool(result.get("success", False))
        if user_errors or not success:
            summary = (
                "; ".join(
                    f"{err.field}: {err.message}" if err.field else err.message
                    for err in user_errors
                )
                or "Pipefy updateFieldsValues returned success=False"
            )
            raise PipefyUserErrorsError(summary, user_errors=user_errors)
        return True

    async def update_field(
        self,
        node_id: PipefyID,
        field_id: str,
        value: Any,
        *,
        operation: FieldUpdateOperation | str | None = None,
    ) -> bool:
        """Convenience wrapper around `update_fields` for updating a single field."""
        return await self.update_fields(
            node_id,
            [FieldValueUpdate(field_id=field_id, value=value, operation=operation)],
        )

    async def move_card_to_phase(
        self,
        card_id: PipefyID,
        destination_phase_id: PipefyID,
    ) -> Card:
        """Moves a card to another phase (`moveCardToPhase`)."""
        input_payload = {
            "card_id": str(card_id),
            "destination_phase_id": str(destination_phase_id),
        }
        data = await self.execute(gql.MOVE_CARD_TO_PHASE_MUTATION, {"input": input_payload})
        raw_card = _nested_mapping(data, "moveCardToPhase", "card")
        return parse_card(raw_card)

    async def delete_card(self, card_id: PipefyID) -> bool:
        """Permanently deletes a card (`deleteCard`)."""
        data = await self.execute(gql.DELETE_CARD_MUTATION, {"input": {"id": str(card_id)}})
        result = _require_payload_mapping(data.get("deleteCard"), "deleteCard")
        return bool(result.get("success", False))

    async def create_comment(self, card_id: PipefyID, text: str) -> Comment:
        """Posts a comment on a card (`createComment`)."""
        if not text.strip():
            raise ValueError("comment text must not be empty")
        input_payload = {"card_id": str(card_id), "text": text}
        data = await self.execute(gql.CREATE_COMMENT_MUTATION, {"input": input_payload})
        raw_comment = _nested_mapping(data, "createComment", "comment")
        return parse_comment_mapping(raw_comment)

    async def get_pipe(self, pipe_id: PipefyID) -> Pipe:
        """Fetches pipe metadata, phases, labels, start form fields, and webhooks."""
        data = await self.execute(gql.PIPE_QUERY, {"id": str(pipe_id)}, retryable=True)
        raw_pipe = _require_mapping(data.get("pipe"), resource="pipe", resource_id=pipe_id)
        return parse_pipe(raw_pipe)

    async def get_phase(self, phase_id: PipefyID) -> Phase:
        """Fetches phase metadata and its field definitions."""
        data = await self.execute(gql.PHASE_QUERY, {"id": str(phase_id)}, retryable=True)
        raw_phase = _require_mapping(data.get("phase"), resource="phase", resource_id=phase_id)
        return parse_phase(raw_phase)

    async def get_organization_users(self, organization_id: PipefyID) -> tuple[User, ...]:
        """Lists users belonging to a Pipefy organization."""
        data = await self.execute(
            gql.ORGANIZATION_USERS_QUERY,
            {"id": str(organization_id)},
            retryable=True,
        )
        raw_org = _require_mapping(
            data.get("organization"),
            resource="organization",
            resource_id=organization_id,
        )
        raw_users = raw_org.get("users")
        if not isinstance(raw_users, list):
            return ()
        return tuple(parsed for item in raw_users if (parsed := parse_user(item)) is not None)

    async def list_webhooks(self, pipe_id: PipefyID) -> tuple[Webhook, ...]:
        """Lists webhooks configured on a pipe."""
        data = await self.execute(gql.PIPE_WEBHOOKS_QUERY, {"id": str(pipe_id)}, retryable=True)
        raw_pipe = _require_mapping(data.get("pipe"), resource="pipe", resource_id=pipe_id)
        raw_webhooks = raw_pipe.get("webhooks")
        if not isinstance(raw_webhooks, list):
            return ()
        return tuple(parsed for item in raw_webhooks if (parsed := parse_webhook(item)) is not None)

    async def create_webhook(
        self,
        pipe_id: PipefyID,
        *,
        name: str,
        url: str,
        actions: Iterable[WebhookAction | str],
        email: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Webhook:
        """Registers a webhook on a pipe (`createWebhook`)."""
        if isinstance(actions, str):
            raise TypeError("actions must be an iterable of webhook action names, not a string")
        action_list = [str(action) for action in actions if str(action).strip()]
        if not action_list:
            raise ValueError("at least one webhook action is required")
        cleaned_url = validate_http_url(url)

        input_payload: dict[str, Any] = {
            "pipe_id": str(pipe_id),
            "name": name,
            "url": cleaned_url,
            "actions": action_list,
        }
        if email is not None:
            input_payload["email"] = email
        if headers is not None:
            input_payload["headers"] = dict(headers)

        data = await self.execute(gql.CREATE_WEBHOOK_MUTATION, {"input": input_payload})
        raw_webhook = _nested_mapping(data, "createWebhook", "webhook")
        return parse_webhook_mapping(raw_webhook)

    async def delete_webhook(self, webhook_id: PipefyID) -> bool:
        """Deletes a webhook by ID (`deleteWebhook`)."""
        data = await self.execute(gql.DELETE_WEBHOOK_MUTATION, {"input": {"id": str(webhook_id)}})
        result = _require_payload_mapping(data.get("deleteWebhook"), "deleteWebhook")
        return bool(result.get("success", False))

    async def create_presigned_url(self, organization_id: PipefyID, file_name: str) -> str:
        """Generates a pre-signed S3 upload URL for an organization (`createPresignedUrl`)."""
        if not file_name.strip():
            raise ValueError("file_name must not be empty")
        input_payload = {"organizationId": str(organization_id), "fileName": file_name}
        data = await self.execute(gql.CREATE_PRESIGNED_URL_MUTATION, {"input": input_payload})
        result = _require_payload_mapping(data.get("createPresignedUrl"), "createPresignedUrl")
        url = result.get("url")
        if not isinstance(url, str) or not url.strip():
            raise PipefyError("Unexpected createPresignedUrl response from Pipefy: missing url")
        return url

    async def upload_file(
        self,
        presigned_url: str,
        content: bytes,
        *,
        content_type: str | None = None,
    ) -> None:
        """Uploads raw bytes via HTTP PUT to a pre-signed URL returned by `create_presigned_url`.

        Does NOT send Pipefy's `Authorization` header to external storage.
        """
        cleaned_url = validate_http_url(presigned_url)
        headers = {"Content-Type": content_type} if content_type is not None else None
        response = await send(
            self._http,
            HTTPRequest.put(cleaned_url, content=content, headers=headers),
        )
        if 200 <= response.status < 300:
            return
        if response.status >= 500 or response.status == _TOO_MANY_REQUESTS:
            raise PipefyUnavailableError(
                f"Presigned upload returned HTTP {response.status}",
                status=response.status,
                body=body_excerpt(response),
            )
        raise PipefyRejectedError(
            f"Presigned upload returned HTTP {response.status}",
            status=response.status,
            body=body_excerpt(response),
        )

    async def download_file(self, url: str) -> bytes:
        """Downloads raw file bytes from a Pipefy attachment URL or report export `file_url`.

        Validates that the URL uses `http` or `https` and never sends the Pipefy Bearer
        token to external storage hosts. Retries on 429, 5xx and network failures.
        """
        cleaned_url = validate_http_url(url)
        attempts = self._config.max_attempts

        attempt = 0
        while True:
            attempt += 1
            last = attempt >= attempts
            try:
                response = await send(self._http, HTTPRequest.get(cleaned_url))
            except PipefyUnavailableError as exc:
                if last:
                    raise
                logger.warning("Pipefy file download failed (attempt %d): %s", attempt, exc)
                await self._backoff(attempt)
                continue

            status = response.status
            if status == 200:
                return response.content
            if status == _TOO_MANY_REQUESTS:
                retry_after = _parse_retry_after(response)
                if last:
                    raise PipefyRateLimitError(
                        "File download rate limited (HTTP 429)",
                        status=status,
                        body=body_excerpt(response),
                        retry_after=retry_after,
                    )
                await self._backoff(attempt, retry_after=retry_after)
                continue
            if status >= 500:
                if last:
                    raise PipefyUnavailableError(
                        f"File download returned HTTP {status}",
                        status=status,
                        body=body_excerpt(response),
                    )
                await self._backoff(attempt)
                continue
            raise PipefyRejectedError(
                f"File download returned HTTP {status}",
                status=status,
                body=body_excerpt(response),
            )

    async def start_pipe_report_export(
        self,
        pipe_id: PipefyID,
        report_id: PipefyID,
        *,
        token: str | None = None,
    ) -> PipeReportExport:
        """Starts an asynchronous pipe report export (`exportPipeReport`)."""
        input_payload = {"pipeId": str(pipe_id), "pipeReportId": str(report_id)}
        data = await self.execute(
            gql.EXPORT_PIPE_REPORT_MUTATION,
            {"input": input_payload},
            token=token,
        )
        raw_export = _nested_mapping(data, "exportPipeReport", "pipeReportExport")
        return parse_pipe_report_export(raw_export)

    async def get_pipe_report_export(
        self,
        export_id: PipefyID,
        *,
        token: str | None = None,
    ) -> PipeReportExport:
        """Checks the status and download URL of an export (`pipeReportExport`)."""
        data = await self.execute(
            gql.PIPE_REPORT_EXPORT_QUERY,
            {"id": str(export_id)},
            token=token,
            retryable=True,
        )
        raw_export = _require_mapping(
            data.get("pipeReportExport"),
            resource="pipeReportExport",
            resource_id=export_id,
        )
        return parse_pipe_report_export(raw_export)

    async def export_pipe_report(
        self,
        pipe_id: PipefyID,
        report_id: PipefyID,
        *,
        initial_delay: float = 5.0,
        poll_interval: float = 5.0,
        max_attempts: int = 60,
        token: str | None = None,
    ) -> PipeReportExport:
        """Triggers a pipe report export and polls until `state == "done"`.

        Raises `PipefyError` if Pipefy marks the export as `failed` or finishes without a
        `file_url`, and `PipefyTimeoutError` if `max_attempts` is exhausted.
        """
        if initial_delay < 0:
            raise ValueError("initial_delay cannot be negative")
        if poll_interval < 0:
            raise ValueError("poll_interval cannot be negative")
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")

        started = await self.start_pipe_report_export(pipe_id, report_id, token=token)
        if initial_delay > 0:
            await self._sleep(initial_delay)

        for attempt in range(1, max_attempts + 1):
            current = await self.get_pipe_report_export(started.id, token=token)
            if current.state == PipeReportExportState.DONE:
                if not current.file_url:
                    raise PipefyError(f"Pipe report export {started.id} finished without a fileURL")
                return current
            if current.state == PipeReportExportState.FAILED:
                raise PipefyError(f"Pipe report export {started.id} failed in Pipefy")
            if attempt < max_attempts and poll_interval > 0:
                await self._sleep(poll_interval)

        raise PipefyTimeoutError(
            f"Pipe report export {started.id} did not finish after {max_attempts} attempts"
        )

    async def create_inbox_email(
        self,
        card_id: PipefyID,
        repo_id: PipefyID,
        *,
        from_email: str,
        to: Iterable[str],
        subject: str,
        text: str | None = None,
        html: str | None = None,
        cc: Iterable[str] | None = None,
        bcc: Iterable[str] | None = None,
        from_name: str | None = None,
        attachments: Iterable[EmailAttachmentInput] | None = None,
    ) -> InboxEmail:
        """Creates a draft email linked to a card (`createInboxEmail`).

        Follow up with `send_inbox_email(email.id)` to dispatch it.
        """
        if isinstance(to, str):
            raise TypeError("to must be an iterable of email addresses, not a string")
        recipients = [addr.strip() for addr in to if addr.strip()]
        if not recipients:
            raise ValueError("at least one recipient in 'to' is required")

        input_payload: dict[str, Any] = {
            "card_id": str(card_id),
            "repo_id": str(repo_id),
            "from": from_email,
            "to": recipients,
            "subject": subject,
        }
        if text is not None:
            input_payload["text"] = text
        if html is not None:
            input_payload["html"] = html
        if cc is not None:
            input_payload["cc"] = list(cc)
        if bcc is not None:
            input_payload["bcc"] = list(bcc)
        if from_name is not None:
            input_payload["fromName"] = from_name
        if attachments is not None:
            input_payload["emailAttachments"] = [item.to_graphql() for item in attachments]

        data = await self.execute(gql.CREATE_INBOX_EMAIL_MUTATION, {"input": input_payload})
        raw_email = _nested_mapping(data, "createInboxEmail", "inbox_email")
        return parse_inbox_email(raw_email)

    async def send_inbox_email(self, email_id: PipefyID) -> bool:
        """Dispatches a previously created inbox email (`sendInboxEmail`)."""
        data = await self.execute(
            gql.SEND_INBOX_EMAIL_MUTATION,
            {"input": {"id": str(email_id)}},
        )
        result = _require_payload_mapping(data.get("sendInboxEmail"), "sendInboxEmail")
        return bool(result.get("success", False))

    async def get_table_record(self, record_id: PipefyID) -> TableRecord:
        """Fetches a single Pipefy Database Table record (`table_record`)."""
        data = await self.execute(gql.TABLE_RECORD_QUERY, {"id": str(record_id)}, retryable=True)
        raw_record = _require_mapping(
            data.get("table_record"),
            resource="table_record",
            resource_id=record_id,
        )
        return parse_table_record(raw_record)

    async def list_table_records(
        self,
        table_id: PipefyID,
        *,
        first: int = _MAX_PAGE_SIZE,
        after: str | None = None,
    ) -> TableRecordPage:
        """Lists one page of records from a Pipefy Database Table (`table_records`)."""
        _validate_page_size(first)
        variables: dict[str, Any] = {"tableId": str(table_id), "first": first, "after": after}
        data = await self.execute(gql.TABLE_RECORDS_QUERY, variables, retryable=True)
        return parse_table_record_connection(data.get("table_records"))

    async def list_all_table_records(
        self,
        table_id: PipefyID,
        *,
        page_size: int = _MAX_PAGE_SIZE,
        max_pages: int = 100,
    ) -> tuple[TableRecord, ...]:
        """Paginates through all records of a Pipefy Database Table."""
        _validate_max_pages(max_pages)
        collected: list[TableRecord] = []
        cursor: str | None = None
        for _ in range(max_pages):
            page = await self.list_table_records(table_id, first=page_size, after=cursor)
            collected.extend(page.records)
            if not page.page_info.has_next_page or not page.page_info.end_cursor:
                break
            cursor = page.page_info.end_cursor
        return tuple(collected)

    async def create_table_record(
        self,
        table_id: PipefyID,
        fields: Iterable[FieldAttribute] = (),
        *,
        title: str | None = None,
    ) -> TableRecord:
        """Creates a new record in a Pipefy Database Table (`createTableRecord`)."""
        input_payload: dict[str, Any] = {
            "table_id": str(table_id),
            "fields_attributes": [item.to_graphql() for item in fields],
        }
        if title is not None:
            input_payload["title"] = title
        data = await self.execute(gql.CREATE_TABLE_RECORD_MUTATION, {"input": input_payload})
        raw_record = _nested_mapping(data, "createTableRecord", "table_record")
        return parse_table_record(raw_record)

    async def delete_table_record(self, record_id: PipefyID) -> bool:
        """Deletes a record from a Pipefy Database Table (`deleteTableRecord`)."""
        data = await self.execute(
            gql.DELETE_TABLE_RECORD_MUTATION,
            {"input": {"id": str(record_id)}},
        )
        result = _require_payload_mapping(data.get("deleteTableRecord"), "deleteTableRecord")
        return bool(result.get("success", False))

    def _resolve_token(self, override: str | None) -> str:
        if override is None:
            return self._config.token
        return normalize_token(override, field_name="token override")

    async def _backoff(self, attempt: int, *, retry_after: float | None = None) -> None:
        delay = (
            retry_after if retry_after is not None else min(0.2 * 2 ** (attempt - 1), _MAX_BACKOFF)
        )
        await self._sleep(delay)


async def _collect_pages(
    fetch_page: Callable[[str | None], Awaitable[CardPage]],
    *,
    max_pages: int,
) -> tuple[Card, ...]:
    _validate_max_pages(max_pages)
    collected: list[Card] = []
    cursor: str | None = None
    for _ in range(max_pages):
        page = await fetch_page(cursor)
        collected.extend(page.cards)
        if not page.page_info.has_next_page or not page.page_info.end_cursor:
            break
        cursor = page.page_info.end_cursor
    return tuple(collected)


def _validate_page_size(first: int) -> None:
    if first < 1 or first > _MAX_PAGE_SIZE:
        raise ValueError(f"page size must be between 1 and {_MAX_PAGE_SIZE}, got {first}")


def _validate_max_pages(max_pages: int) -> None:
    if max_pages < 1:
        raise ValueError("max_pages must be at least 1")


def _parse_retry_after(response: HTTPResponse) -> float | None:
    raw = response.headers.get("retry-after")
    if raw is None:
        return None
    try:
        value = float(raw.strip())
    except ValueError:
        return None
    return max(value, 0.0)


def _parse_json_object(response: HTTPResponse) -> Mapping[str, Any]:
    try:
        decoded = response.json()
    except ValueError as exc:
        raise PipefyError("Unexpected response from Pipefy: body is not valid JSON") from exc
    if not isinstance(decoded, Mapping):
        raise PipefyError("Unexpected response from Pipefy: JSON root must be an object")
    return decoded


def _parse_graphql_errors(raw_errors: list[Any]) -> tuple[GraphQLErrorItem, ...]:
    items: list[GraphQLErrorItem] = []
    for entry in raw_errors:
        if not isinstance(entry, Mapping):
            items.append(GraphQLErrorItem(message=str(entry)))
            continue
        extensions_raw = entry.get("extensions")
        extensions: dict[str, Any] = (
            dict(extensions_raw) if isinstance(extensions_raw, Mapping) else {}
        )
        code = extensions.get("code")
        correlation_id = extensions.get("correlation_id")
        raw_path = entry.get("path")
        path = (
            tuple(part for part in raw_path if isinstance(part, (str, int)))
            if isinstance(raw_path, list)
            else ()
        )
        items.append(
            GraphQLErrorItem(
                message=str(entry.get("message", "Unknown Pipefy GraphQL error")),
                code=str(code) if code is not None else None,
                correlation_id=str(correlation_id) if correlation_id is not None else None,
                path=path,
                extensions=extensions,
            )
        )
    return tuple(items)


def _has_code(errors: tuple[GraphQLErrorItem, ...], code: str) -> bool:
    return any(item.code == code for item in errors)


def _raise_for_graphql_errors(errors: tuple[GraphQLErrorItem, ...]) -> None:
    summary = "; ".join(item.message for item in errors)
    if _has_code(errors, "UNAUTHORIZED"):
        raise PipefyAuthError(f"Pipefy GraphQL unauthorized: {summary}")
    if _has_code(errors, "USAGE_LIMIT_EXCEEDED"):
        raise PipefyRateLimitError(f"Pipefy GraphQL rate limit exceeded: {summary}")
    if _has_code(errors, "RESOURCE_NOT_FOUND"):
        raise PipefyNotFoundError(f"Pipefy resource not found: {summary}")
    raise PipefyGraphQLError(summary, errors=errors)


def _parse_user_errors(raw: object) -> tuple[FieldUserError, ...]:
    if not isinstance(raw, list):
        return ()
    errors: list[FieldUserError] = []
    for entry in raw:
        if not isinstance(entry, Mapping):
            continue
        field_name = entry.get("field")
        errors.append(
            FieldUserError(
                field=str(field_name) if field_name is not None else None,
                message=str(entry.get("message", "Validation error")),
            )
        )
    return tuple(errors)


def _require_mapping(
    value: object,
    *,
    resource: str,
    resource_id: PipefyID,
) -> Mapping[str, Any]:
    if value is None:
        raise PipefyNotFoundError(
            f"Pipefy {resource} {resource_id!r} was not found",
            resource=resource,
            resource_id=str(resource_id),
        )
    if not isinstance(value, Mapping) or value.get("id") is None:
        raise PipefyError(f"Unexpected {resource} payload from Pipefy")
    return value


def _require_payload_mapping(value: object, operation: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise PipefyError(f"Unexpected {operation} response from Pipefy")
    return value


def _nested_mapping(data: Mapping[str, Any], outer: str, inner: str) -> Mapping[str, Any]:
    parent = _require_payload_mapping(data.get(outer), outer)
    child = parent.get(inner)
    if not isinstance(child, Mapping) or child.get("id") is None:
        raise PipefyError(f"Unexpected {outer} response from Pipefy: missing '{inner}'")
    return child
