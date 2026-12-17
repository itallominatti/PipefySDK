"""Test doubles, factories, and offline HTTP stubs for services using `pipefysdk`.

Designed to support every layer of the test pyramid **without ever touching Pipefy
production**:

- **Unit tests:** realistic factories (`make_card`, `make_field`, `make_webhook_payload`,
  ...) plus `FakePipefyClient` with optional fault injection (`fail_with`, `fail_next`).
- **Behavioral / end-to-end flow tests (offline):** `FakePipefyClient` keeps real in-memory
  state across operations (create card -> update fields -> move phase -> add comment ->
  upload/download attachment -> export report -> delete card) and records every call in
  `calls`.
- **Integration / contract tests with the real `PipefyClient`:** `FakePipefyHTTPClient`
  replaces network I/O underneath the real `PipefyClient`, letting tests exercise real
  GraphQL serialization, cursor pagination, retry backoff, and error mapping offline.

Example:

    from pipefysdk.testing import FakePipefyClient, make_card, make_field

    pipefy = FakePipefyClient(
        cards=[
            make_card(
                id="1001",
                phase_id="201",
                fields=[make_field("cnpj", "12.345.678/0001-99", name="CNPJ")],
            )
        ]
    )
    await pipefy.update_field("1001", "status", "Aprovado")
    await pipefy.move_card_to_phase("1001", "202")
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from types import TracebackType
from typing import Any, Self

from pipefysdk._config import DEFAULT_BASE_URL
from pipefysdk._errors import (
    GraphQLErrorItem,
    PipefyError,
    PipefyGraphQLError,
    PipefyNotFoundError,
)
from pipefysdk._http import (
    AsyncHTTPClient,
    Headers,
    HTTPClientConfig,
    HTTPRequest,
    HTTPResponse,
    HTTPTimeoutError,
    HTTPTransportError,
    validate_http_url,
)
from pipefysdk._models import (
    Attachment,
    Card,
    CardField,
    CardPage,
    CardRelation,
    Comment,
    EmailAttachmentInput,
    FieldAttribute,
    FieldDefinition,
    FieldUpdateOperation,
    FieldValueUpdate,
    InboxEmail,
    PageInfo,
    Phase,
    PhaseSummary,
    Pipe,
    PipefyID,
    PipeReportExport,
    PipeReportExportState,
    PipeSummary,
    TableRecord,
    TableRecordPage,
    TableSummary,
    User,
    Webhook,
)
from pipefysdk._webhooks import WebhookAction

__all__ = [
    "FakePipefyClient",
    "FakePipefyHTTPClient",
    "RecordedCall",
    "make_attachment",
    "make_card",
    "make_field",
    "make_phase",
    "make_pipe",
    "make_table_record",
    "make_user",
    "make_webhook_payload",
    "noop_sleep",
]


async def noop_sleep(_seconds: float) -> None:
    """Zero-delay sleep coroutine for `PipefyClient(..., sleep=noop_sleep)` in tests."""
    return


def make_user(
    id: PipefyID = "1",
    *,
    name: str = "Usuário Teste",
    email: str = "usuario.teste@example.com",
    username: str = "usuario.teste",
) -> User:
    """Builds a `User` with sensible defaults for tests."""
    return User(id=str(id), name=name, email=email, username=username)


def make_field(
    field_id: str = "campo_teste",
    value: str | None = "valor",
    *,
    name: str | None = None,
    index_name: str | None = None,
    field_type: str | None = "short_text",
    native_value: Any = None,
    array_value: tuple[str, ...] = (),
    date_value: str | None = None,
    datetime_value: str | None = None,
    float_value: float | None = None,
    report_value: str | None = None,
) -> CardField:
    """Builds a `CardField` with sensible defaults for tests."""
    return CardField(
        name=name if name is not None else field_id,
        value=value,
        field_id=field_id,
        index_name=index_name or field_id,
        field_type=field_type,
        native_value=value if native_value is None else native_value,
        array_value=array_value,
        date_value=date_value,
        datetime_value=datetime_value,
        float_value=float_value,
        report_value=report_value if report_value is not None else value,
    )


def make_attachment(
    path: str = "orgs/1/documento.pdf",
    url: str = "https://storage.pipefy.test/documento.pdf",
    *,
    field_id: str | None = "anexo",
    field_index_name: str | None = "anexo",
    field_type: str | None = "attachment",
) -> Attachment:
    """Builds an `Attachment` with sensible defaults for tests."""
    return Attachment(
        path=path,
        url=url,
        field_id=field_id,
        field_index_name=field_index_name,
        field_type=field_type,
    )


def make_phase(
    id: PipefyID = "201",
    *,
    name: str = "Triagem",
    description: str | None = None,
    done: bool = False,
    cards_count: int = 0,
    fields: Iterable[FieldDefinition] = (),
) -> Phase:
    """Builds a `Phase` with sensible defaults for tests."""
    return Phase(
        id=str(id),
        name=name,
        description=description,
        done=done,
        cards_count=cards_count,
        fields=tuple(fields),
    )


def make_pipe(
    id: PipefyID = "301",
    *,
    name: str = "Pipe de Teste",
    description: str | None = None,
    phases: Iterable[PhaseSummary] = (),
    webhooks: Iterable[Webhook] = (),
) -> Pipe:
    """Builds a `Pipe` with sensible defaults for tests."""
    return Pipe(
        id=str(id),
        name=name,
        description=description,
        phases=tuple(phases),
        webhooks=tuple(webhooks),
    )


def make_card(
    id: PipefyID = "1001",
    *,
    title: str = "Card de Teste",
    pipe_id: PipefyID = "301",
    pipe_name: str = "Pipe de Teste",
    phase_id: PipefyID = "201",
    phase_name: str = "Triagem",
    done: bool = False,
    fields: Iterable[CardField] = (),
    attachments: Iterable[Attachment] = (),
    comments: Iterable[Comment] = (),
    assignees: Iterable[User] = (),
    child_relations: Iterable[CardRelation] = (),
    due_date: str | None = None,
) -> Card:
    """Builds a `Card` with sensible defaults for tests."""
    card_id = str(id)
    pipe_str = str(pipe_id)
    return Card(
        id=card_id,
        title=title,
        url=f"https://app.pipefy.test/pipes/{pipe_str}#cards/{card_id}",
        done=done,
        due_date=due_date,
        pipe=PipeSummary(id=pipe_str, name=pipe_name),
        current_phase=PhaseSummary(id=str(phase_id), name=phase_name),
        fields=tuple(fields),
        attachments=tuple(attachments),
        comments=tuple(comments),
        assignees=tuple(assignees),
        child_relations=tuple(child_relations),
    )


def make_table_record(
    id: PipefyID = "rec-1",
    *,
    title: str = "Registro de Teste",
    table_id: PipefyID = "tbl-1",
    table_name: str = "Tabela de Teste",
    done: bool = False,
    fields: Iterable[CardField] = (),
) -> TableRecord:
    """Builds a `TableRecord` with sensible defaults for tests."""
    return TableRecord(
        id=str(id),
        title=title,
        done=done,
        table=TableSummary(id=str(table_id), name=table_name),
        fields=tuple(fields),
    )


def make_webhook_payload(
    action: WebhookAction | str = WebhookAction.CARD_MOVE,
    *,
    card_id: PipefyID = "1001",
    card_title: str = "Card de Teste",
    pipe_id: PipefyID = "301",
    from_phase_id: PipefyID = "201",
    from_phase_name: str = "Triagem",
    to_phase_id: PipefyID = "202",
    to_phase_name: str = "Aprovado",
    on_phase_id: PipefyID | None = None,
    on_phase_name: str | None = None,
    actor_id: PipefyID = "1",
    actor_name: str = "Usuário Teste",
    field_id: str | None = None,
    new_value: Any = None,
) -> dict[str, Any]:
    """Builds an official Pipefy-shaped webhook envelope (`{"data": {...}}`) for tests."""
    action_str = str(action)
    actor = {
        "id": str(actor_id),
        "name": actor_name,
        "username": "usuario.teste",
        "email": "usuario.teste@example.com",
        "avatar_url": "https://storage.pipefy.test/avatar.png",
    }
    data: dict[str, Any] = {
        "action": action_str,
        "card": {"id": str(card_id), "title": card_title, "pipe_id": str(pipe_id)},
    }
    if action_str == WebhookAction.CARD_MOVE:
        data["from"] = {"id": str(from_phase_id), "name": from_phase_name}
        data["to"] = {"id": str(to_phase_id), "name": to_phase_name}
        data["moved_by"] = actor
    elif action_str == WebhookAction.CARD_CREATE:
        data["on_phase"] = {
            "id": str(on_phase_id if on_phase_id is not None else from_phase_id),
            "name": on_phase_name if on_phase_name is not None else from_phase_name,
        }
        data["created_by"] = actor
    elif action_str == WebhookAction.CARD_FIELD_UPDATE:
        data["field"] = {"id": field_id or "campo_teste"}
        data["new_value"] = new_value
    return {"data": data}


@dataclass(frozen=True, slots=True)
class RecordedCall:
    """Audit record of one method invocation on `FakePipefyClient`."""

    method: str
    args: Mapping[str, Any] = field(default_factory=dict)


class FakePipefyClient:
    """In-memory stand-in for `PipefyClient` with real state transitions and fault injection.

    Supports all `PipefyClient` operations without making network calls:
    - Seed cards, pipes, phases, organization users, webhooks, files, reports, and table
      records in `__init__`.
    - Inspect state mutations directly (`cards`, `files`, `sent_emails`, `calls`).
    - Enforce phase transition rules via `allowed_phase_transitions` (`{from_id: {to_ids}}`).
    - Simulate failures globally (`fail_with=PipefyTimeoutError("...")`) or once via
      `fail_next(method, exc)`.
    """

    def __init__(
        self,
        *,
        cards: Iterable[Card] = (),
        pipes: Iterable[Pipe] = (),
        phases: Iterable[Phase] = (),
        organization_users: Mapping[PipefyID, Iterable[User]] | None = None,
        webhooks: Mapping[PipefyID, Iterable[Webhook]] | None = None,
        files: Mapping[str, bytes] | None = None,
        report_files: Mapping[tuple[str, str], bytes] | None = None,
        table_records: Iterable[TableRecord] = (),
        allowed_phase_transitions: Mapping[PipefyID, Iterable[PipefyID]] | None = None,
        fail_with: Exception | None = None,
    ) -> None:
        self.cards: dict[str, Card] = {card.id: card for card in cards}
        self.pipes: dict[str, Pipe] = {pipe.id: pipe for pipe in pipes}
        self.phases: dict[str, Phase] = {phase.id: phase for phase in phases}
        self.organization_users: dict[str, list[User]] = {
            str(org_id): list(users) for org_id, users in (organization_users or {}).items()
        }
        self.webhooks: dict[str, list[Webhook]] = {
            str(pipe_id): list(items) for pipe_id, items in (webhooks or {}).items()
        }
        self.files: dict[str, bytes] = dict(files or {})
        self.report_files: dict[tuple[str, str], bytes] = dict(report_files or {})
        self.report_exports: dict[str, PipeReportExport] = {}
        self.inbox_emails: dict[str, InboxEmail] = {}
        self.sent_emails: list[str] = []
        self.table_records: dict[str, TableRecord] = {rec.id: rec for rec in table_records}
        self.allowed_phase_transitions: dict[str, set[str]] | None = (
            {
                str(src): {str(dst) for dst in dsts}
                for src, dsts in allowed_phase_transitions.items()
            }
            if allowed_phase_transitions is not None
            else None
        )
        self.fail_with = fail_with
        self.calls: list[RecordedCall] = []
        self.closed = False
        self._next_id = 10_000
        self._queued_failures: dict[str, list[Exception]] = {}
        self._custom_execute_replies: list[dict[str, Any]] = []

    def fail_next(self, method: str, error: Exception) -> None:
        """Queues `error` to be raised the next time `method` is invoked."""
        self._queued_failures.setdefault(method, []).append(error)

    def queue_execute_reply(self, data: Mapping[str, Any]) -> None:
        """Queues a `data` mapping returned by the next `execute(...)` call."""
        self._custom_execute_replies.append(dict(data))

    async def aclose(self) -> None:
        self.closed = True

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
        self._record(
            "execute",
            query=query,
            variables=dict(variables) if variables is not None else None,
            token_overridden=token is not None,
            retryable=retryable,
        )
        if not self._custom_execute_replies:
            raise PipefyError("No queued reply for FakePipefyClient.execute()")
        return self._custom_execute_replies.pop(0)

    async def get_card(self, card_id: PipefyID, *, full: bool = False) -> Card:
        self._record("get_card", card_id=str(card_id), full=full)
        return self._get_card_or_raise(card_id)

    async def get_card_fields(self, card_id: PipefyID) -> tuple[CardField, ...]:
        self._record("get_card_fields", card_id=str(card_id))
        return self._get_card_or_raise(card_id).fields

    async def get_card_attachments(self, card_id: PipefyID) -> tuple[Attachment, ...]:
        self._record("get_card_attachments", card_id=str(card_id))
        return self._get_card_or_raise(card_id).attachments

    async def get_card_with_child_relations(self, card_id: PipefyID) -> Card:
        self._record("get_card_with_child_relations", card_id=str(card_id))
        return self._get_card_or_raise(card_id)

    async def find_cards(
        self,
        pipe_id: PipefyID,
        field_id: str,
        field_value: str,
        *,
        first: int = 50,
        after: str | None = None,
    ) -> CardPage:
        self._record(
            "find_cards",
            pipe_id=str(pipe_id),
            field_id=field_id,
            field_value=field_value,
            first=first,
            after=after,
        )
        pipe_str = str(pipe_id)
        matching = [
            card
            for card in self.cards.values()
            if (card.pipe is not None and card.pipe.id == pipe_str)
            and card.field_value(field_id) == field_value
        ]
        return _paginate_cards(matching, first=first, after=after)

    async def find_all_cards(
        self,
        pipe_id: PipefyID,
        field_id: str,
        field_value: str,
        *,
        page_size: int = 50,
        max_pages: int = 100,
    ) -> tuple[Card, ...]:
        return await _collect_fake_cards(
            lambda cursor: self.find_cards(
                pipe_id, field_id, field_value, first=page_size, after=cursor
            ),
            max_pages=max_pages,
        )

    async def list_pipe_cards(
        self,
        pipe_id: PipefyID,
        *,
        first: int = 50,
        after: str | None = None,
        filter: Mapping[str, Any] | None = None,
    ) -> CardPage:
        self._record(
            "list_pipe_cards",
            pipe_id=str(pipe_id),
            first=first,
            after=after,
            filter=dict(filter) if filter is not None else None,
        )
        pipe_str = str(pipe_id)
        matching = [
            card
            for card in self.cards.values()
            if card.pipe is not None and card.pipe.id == pipe_str
        ]
        return _paginate_cards(matching, first=first, after=after)

    async def list_all_pipe_cards(
        self,
        pipe_id: PipefyID,
        *,
        page_size: int = 50,
        max_pages: int = 100,
        filter: Mapping[str, Any] | None = None,
    ) -> tuple[Card, ...]:
        return await _collect_fake_cards(
            lambda cursor: self.list_pipe_cards(
                pipe_id, first=page_size, after=cursor, filter=filter
            ),
            max_pages=max_pages,
        )

    async def list_phase_cards(
        self,
        phase_id: PipefyID,
        *,
        first: int = 50,
        after: str | None = None,
    ) -> CardPage:
        self._record("list_phase_cards", phase_id=str(phase_id), first=first, after=after)
        phase_str = str(phase_id)
        matching = [
            card
            for card in self.cards.values()
            if card.current_phase is not None and card.current_phase.id == phase_str
        ]
        return _paginate_cards(matching, first=first, after=after)

    async def list_all_phase_cards(
        self,
        phase_id: PipefyID,
        *,
        page_size: int = 50,
        max_pages: int = 100,
    ) -> tuple[Card, ...]:
        return await _collect_fake_cards(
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
        field_list = list(fields)
        self._record(
            "create_card",
            pipe_id=str(pipe_id),
            title=title,
            phase_id=str(phase_id) if phase_id is not None else None,
            fields=[item.to_graphql() for item in field_list],
        )
        new_id = self._gen_id()
        card_fields = tuple(
            make_field(
                item.field_id,
                str(item.field_value) if item.field_value is not None else None,
                native_value=item.field_value,
            )
            for item in field_list
        )
        assignees = tuple(make_user(uid) for uid in (assignee_ids or ()))
        resolved_phase_id = str(phase_id) if phase_id is not None else "start"
        phase_name = (
            self.phases[resolved_phase_id].name
            if resolved_phase_id in self.phases
            else f"Phase {resolved_phase_id}"
        )
        card = make_card(
            id=new_id,
            title=title or f"Card {new_id}",
            pipe_id=pipe_id,
            phase_id=resolved_phase_id,
            phase_name=phase_name or resolved_phase_id,
            fields=card_fields,
            assignees=assignees,
            due_date=due_date,
        )
        self.cards[new_id] = card
        return card

    async def update_card(
        self,
        card_id: PipefyID,
        *,
        title: str | None = None,
        due_date: str | None = None,
        assignee_ids: Iterable[PipefyID] | None = None,
        label_ids: Iterable[PipefyID] | None = None,
    ) -> Card:
        self._record(
            "update_card",
            card_id=str(card_id),
            title=title,
            due_date=due_date,
            assignee_ids=[str(item) for item in assignee_ids] if assignee_ids is not None else None,
            label_ids=[str(item) for item in label_ids] if label_ids is not None else None,
        )
        if title is None and due_date is None and assignee_ids is None and label_ids is None:
            raise ValueError("at least one attribute must be provided to update_card")
        card = self._get_card_or_raise(card_id)
        updated = replace(
            card,
            title=title if title is not None else card.title,
            due_date=due_date if due_date is not None else card.due_date,
            assignees=(
                tuple(make_user(uid) for uid in assignee_ids)
                if assignee_ids is not None
                else card.assignees
            ),
        )
        self.cards[updated.id] = updated
        return updated

    async def update_fields(
        self,
        node_id: PipefyID,
        values: Iterable[FieldValueUpdate],
    ) -> bool:
        updates = list(values)
        self._record(
            "update_fields",
            node_id=str(node_id),
            values=[item.to_graphql() for item in updates],
        )
        if not updates:
            raise ValueError("at least one FieldValueUpdate is required")
        node_str = str(node_id)
        if node_str in self.cards:
            card = self.cards[node_str]
            self.cards[node_str] = replace(card, fields=_apply_field_updates(card.fields, updates))
            return True
        if node_str in self.table_records:
            record = self.table_records[node_str]
            self.table_records[node_str] = replace(
                record, fields=_apply_field_updates(record.fields, updates)
            )
            return True
        raise PipefyNotFoundError(
            f"Pipefy node {node_id!r} was not found",
            resource="node",
            resource_id=node_str,
        )

    async def update_field(
        self,
        node_id: PipefyID,
        field_id: str,
        value: Any,
        *,
        operation: FieldUpdateOperation | str | None = None,
    ) -> bool:
        return await self.update_fields(
            node_id,
            [FieldValueUpdate(field_id=field_id, value=value, operation=operation)],
        )

    async def move_card_to_phase(
        self,
        card_id: PipefyID,
        destination_phase_id: PipefyID,
    ) -> Card:
        dest_str = str(destination_phase_id)
        self._record(
            "move_card_to_phase",
            card_id=str(card_id),
            destination_phase_id=dest_str,
        )
        card = self._get_card_or_raise(card_id)
        if self.allowed_phase_transitions is not None and card.current_phase is not None:
            allowed = self.allowed_phase_transitions.get(card.current_phase.id, set())
            if dest_str not in allowed:
                raise PipefyGraphQLError(
                    f"Transition from phase {card.current_phase.id} to {dest_str} is not allowed",
                    errors=(
                        GraphQLErrorItem(
                            message=f"Phase transition {card.current_phase.id} -> {dest_str} denied",
                            code="INVALID_INPUT",
                        ),
                    ),
                )
        dest_name = self.phases[dest_str].name if dest_str in self.phases else f"Phase {dest_str}"
        moved = replace(card, current_phase=PhaseSummary(id=dest_str, name=dest_name))
        self.cards[moved.id] = moved
        return moved

    async def delete_card(self, card_id: PipefyID) -> bool:
        self._record("delete_card", card_id=str(card_id))
        card = self._get_card_or_raise(card_id)
        del self.cards[card.id]
        return True

    async def create_comment(self, card_id: PipefyID, text: str) -> Comment:
        self._record("create_comment", card_id=str(card_id), text=text)
        if not text.strip():
            raise ValueError("comment text must not be empty")
        card = self._get_card_or_raise(card_id)
        comment = Comment(id=f"cm-{self._gen_id()}", text=text, author=make_user())
        self.cards[card.id] = replace(card, comments=(*card.comments, comment))
        return comment

    async def get_pipe(self, pipe_id: PipefyID) -> Pipe:
        self._record("get_pipe", pipe_id=str(pipe_id))
        pipe_str = str(pipe_id)
        if pipe_str not in self.pipes:
            raise PipefyNotFoundError(
                f"Pipefy pipe {pipe_id!r} was not found",
                resource="pipe",
                resource_id=pipe_str,
            )
        return self.pipes[pipe_str]

    async def get_phase(self, phase_id: PipefyID) -> Phase:
        self._record("get_phase", phase_id=str(phase_id))
        phase_str = str(phase_id)
        if phase_str not in self.phases:
            raise PipefyNotFoundError(
                f"Pipefy phase {phase_id!r} was not found",
                resource="phase",
                resource_id=phase_str,
            )
        return self.phases[phase_str]

    async def get_organization_users(self, organization_id: PipefyID) -> tuple[User, ...]:
        self._record("get_organization_users", organization_id=str(organization_id))
        org_str = str(organization_id)
        if org_str not in self.organization_users:
            raise PipefyNotFoundError(
                f"Pipefy organization {organization_id!r} was not found",
                resource="organization",
                resource_id=org_str,
            )
        return tuple(self.organization_users[org_str])

    async def list_webhooks(self, pipe_id: PipefyID) -> tuple[Webhook, ...]:
        self._record("list_webhooks", pipe_id=str(pipe_id))
        return tuple(self.webhooks.get(str(pipe_id), ()))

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
        if isinstance(actions, str):
            raise TypeError("actions must be an iterable of webhook action names, not a string")
        action_list = tuple(str(action) for action in actions if str(action).strip())
        if not action_list:
            raise ValueError("at least one webhook action is required")
        cleaned_url = validate_http_url(url)
        self._record(
            "create_webhook",
            pipe_id=str(pipe_id),
            name=name,
            url=cleaned_url,
            actions=list(action_list),
        )
        hook = Webhook(
            id=f"wh-{self._gen_id()}",
            name=name,
            url=cleaned_url,
            actions=action_list,
            email=email,
            headers=dict(headers) if headers is not None else None,
        )
        self.webhooks.setdefault(str(pipe_id), []).append(hook)
        return hook

    async def delete_webhook(self, webhook_id: PipefyID) -> bool:
        target = str(webhook_id)
        self._record("delete_webhook", webhook_id=target)
        for hooks in self.webhooks.values():
            for idx, hook in enumerate(hooks):
                if hook.id == target:
                    hooks.pop(idx)
                    return True
        return False

    async def create_presigned_url(self, organization_id: PipefyID, file_name: str) -> str:
        self._record(
            "create_presigned_url",
            organization_id=str(organization_id),
            file_name=file_name,
        )
        if not file_name.strip():
            raise ValueError("file_name must not be empty")
        return f"https://storage.pipefy.test/orgs/{organization_id}/{file_name}?sig=fake"

    async def upload_file(
        self,
        presigned_url: str,
        content: bytes,
        *,
        content_type: str | None = None,
    ) -> None:
        cleaned = validate_http_url(presigned_url)
        self._record(
            "upload_file", presigned_url=cleaned, size=len(content), content_type=content_type
        )
        self.files[cleaned] = content

    async def download_file(self, url: str) -> bytes:
        cleaned = validate_http_url(url)
        self._record("download_file", url=cleaned)
        if cleaned not in self.files:
            raise PipefyNotFoundError(
                f"File {cleaned!r} not found in FakePipefyClient",
                resource="file",
                resource_id=cleaned,
            )
        return self.files[cleaned]

    async def start_pipe_report_export(
        self,
        pipe_id: PipefyID,
        report_id: PipefyID,
        *,
        token: str | None = None,
    ) -> PipeReportExport:
        pipe_str, report_str = str(pipe_id), str(report_id)
        self._record(
            "start_pipe_report_export",
            pipe_id=pipe_str,
            report_id=report_str,
            token_overridden=token is not None,
        )
        export_id = f"exp-{self._gen_id()}"
        file_url = f"https://storage.pipefy.test/reports/{pipe_str}/{report_str}/{export_id}.xlsx"
        content = self.report_files.get((pipe_str, report_str), b"fake-xlsx-content")
        self.files[file_url] = content
        export = PipeReportExport(
            id=export_id,
            state=PipeReportExportState.DONE,
            file_url=file_url,
        )
        self.report_exports[export_id] = export
        return export

    async def get_pipe_report_export(
        self,
        export_id: PipefyID,
        *,
        token: str | None = None,
    ) -> PipeReportExport:
        export_str = str(export_id)
        self._record(
            "get_pipe_report_export",
            export_id=export_str,
            token_overridden=token is not None,
        )
        if export_str not in self.report_exports:
            raise PipefyNotFoundError(
                f"Pipefy pipeReportExport {export_id!r} was not found",
                resource="pipeReportExport",
                resource_id=export_str,
            )
        return self.report_exports[export_str]

    async def export_pipe_report(
        self,
        pipe_id: PipefyID,
        report_id: PipefyID,
        *,
        initial_delay: float = 0.0,
        poll_interval: float = 0.0,
        max_attempts: int = 1,
        token: str | None = None,
    ) -> PipeReportExport:
        started = await self.start_pipe_report_export(pipe_id, report_id, token=token)
        return await self.get_pipe_report_export(started.id, token=token)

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
        if isinstance(to, str):
            raise TypeError("to must be an iterable of email addresses, not a string")
        recipients = [addr.strip() for addr in to if addr.strip()]
        if not recipients:
            raise ValueError("at least one recipient in 'to' is required")
        self._record(
            "create_inbox_email",
            card_id=str(card_id),
            repo_id=str(repo_id),
            to=recipients,
            subject=subject,
            attachments=[item.to_graphql() for item in attachments] if attachments else [],
        )
        email = InboxEmail(id=f"em-{self._gen_id()}", state="0")
        self.inbox_emails[email.id] = email
        return email

    async def send_inbox_email(self, email_id: PipefyID) -> bool:
        email_str = str(email_id)
        self._record("send_inbox_email", email_id=email_str)
        if email_str not in self.inbox_emails:
            raise PipefyNotFoundError(
                f"Pipefy inbox email {email_id!r} was not found",
                resource="inbox_email",
                resource_id=email_str,
            )
        self.inbox_emails[email_str] = InboxEmail(id=email_str, state="2")
        self.sent_emails.append(email_str)
        return True

    async def get_table_record(self, record_id: PipefyID) -> TableRecord:
        self._record("get_table_record", record_id=str(record_id))
        rec_str = str(record_id)
        if rec_str not in self.table_records:
            raise PipefyNotFoundError(
                f"Pipefy table_record {record_id!r} was not found",
                resource="table_record",
                resource_id=rec_str,
            )
        return self.table_records[rec_str]

    async def list_table_records(
        self,
        table_id: PipefyID,
        *,
        first: int = 50,
        after: str | None = None,
    ) -> TableRecordPage:
        self._record("list_table_records", table_id=str(table_id), first=first, after=after)
        table_str = str(table_id)
        matching = [
            rec
            for rec in self.table_records.values()
            if rec.table is not None and rec.table.id == table_str
        ]
        offset = int(after) if after is not None else 0
        chunk = matching[offset : offset + first]
        next_offset = offset + len(chunk)
        has_next = next_offset < len(matching)
        return TableRecordPage(
            records=tuple(chunk),
            page_info=PageInfo(
                has_next_page=has_next,
                end_cursor=str(next_offset) if has_next else None,
            ),
        )

    async def list_all_table_records(
        self,
        table_id: PipefyID,
        *,
        page_size: int = 50,
        max_pages: int = 100,
    ) -> tuple[TableRecord, ...]:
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
        field_list = list(fields)
        self._record(
            "create_table_record",
            table_id=str(table_id),
            title=title,
            fields=[item.to_graphql() for item in field_list],
        )
        new_id = f"rec-{self._gen_id()}"
        rec_fields = tuple(
            make_field(
                item.field_id,
                str(item.field_value) if item.field_value is not None else None,
                native_value=item.field_value,
            )
            for item in field_list
        )
        record = make_table_record(
            id=new_id,
            title=title or f"Registro {new_id}",
            table_id=table_id,
            fields=rec_fields,
        )
        self.table_records[new_id] = record
        return record

    async def delete_table_record(self, record_id: PipefyID) -> bool:
        self._record("delete_table_record", record_id=str(record_id))
        rec_str = str(record_id)
        if rec_str not in self.table_records:
            raise PipefyNotFoundError(
                f"Pipefy table_record {record_id!r} was not found",
                resource="table_record",
                resource_id=rec_str,
            )
        del self.table_records[rec_str]
        return True

    def _gen_id(self) -> str:
        self._next_id += 1
        return str(self._next_id)

    def _record(self, method: str, **args: Any) -> None:
        self.calls.append(RecordedCall(method=method, args=args))
        if self.fail_with is not None:
            raise self.fail_with
        queued = self._queued_failures.get(method)
        if queued:
            raise queued.pop(0)

    def _get_card_or_raise(self, card_id: PipefyID) -> Card:
        card_str = str(card_id)
        if card_str not in self.cards:
            raise PipefyNotFoundError(
                f"Pipefy card {card_id!r} was not found",
                resource="card",
                resource_id=card_str,
            )
        return self.cards[card_str]


def _paginate_cards(cards: list[Card], *, first: int, after: str | None) -> CardPage:
    offset = int(after) if after is not None else 0
    chunk = cards[offset : offset + first]
    next_offset = offset + len(chunk)
    has_next = next_offset < len(cards)
    return CardPage(
        cards=tuple(chunk),
        page_info=PageInfo(
            has_next_page=has_next,
            end_cursor=str(next_offset) if has_next else None,
        ),
    )


async def _collect_fake_cards(
    fetch_page: Callable[[str | None], Any],
    *,
    max_pages: int,
) -> tuple[Card, ...]:
    collected: list[Card] = []
    cursor: str | None = None
    for _ in range(max_pages):
        page: CardPage = await fetch_page(cursor)
        collected.extend(page.cards)
        if not page.page_info.has_next_page or not page.page_info.end_cursor:
            break
        cursor = page.page_info.end_cursor
    return tuple(collected)


def _apply_field_updates(
    existing: tuple[CardField, ...],
    updates: list[FieldValueUpdate],
) -> tuple[CardField, ...]:
    by_id: dict[str, CardField] = {
        item.field_id: item for item in existing if item.field_id is not None
    }
    ordered_keys = [item.field_id for item in existing if item.field_id is not None]
    for update in updates:
        current = by_id.get(update.field_id)
        op = str(update.operation) if update.operation is not None else FieldUpdateOperation.REPLACE
        if op == FieldUpdateOperation.ADD and isinstance(update.value, list):
            merged = list(current.array_value) if current is not None else []
            for entry in update.value:
                entry_str = str(entry)
                if entry_str not in merged:
                    merged.append(entry_str)
            new_field = make_field(
                update.field_id,
                ", ".join(merged),
                name=current.name if current is not None else update.field_id,
                native_value=merged,
                array_value=tuple(merged),
            )
        elif op == FieldUpdateOperation.REMOVE and isinstance(update.value, list):
            to_remove = {str(entry) for entry in update.value}
            remaining = [
                entry
                for entry in (current.array_value if current is not None else ())
                if entry not in to_remove
            ]
            new_field = make_field(
                update.field_id,
                ", ".join(remaining),
                name=current.name if current is not None else update.field_id,
                native_value=remaining,
                array_value=tuple(remaining),
            )
        else:
            val_str = None if update.value is None else str(update.value)
            arr = (
                tuple(str(entry) for entry in update.value)
                if isinstance(update.value, list)
                else ()
            )
            new_field = make_field(
                update.field_id,
                val_str,
                name=current.name if current is not None else update.field_id,
                native_value=update.value,
                array_value=arr,
            )
        if update.field_id not in by_id:
            ordered_keys.append(update.field_id)
        by_id[update.field_id] = new_field
    return tuple(by_id[key] for key in ordered_keys)


type _QueuedReply = Callable[[HTTPRequest], HTTPResponse] | Exception


class FakePipefyHTTPClient(AsyncHTTPClient):
    """Offline `AsyncHTTPClient` drop-in for testing the **real** `PipefyClient` without network.

    Pass an instance as `PipefyClient(config, http_client=fake_http, sleep=noop_sleep)` to
    verify GraphQL query variables, headers, retries, pagination, and error translation
    end-to-end without ever contacting Pipefy production.
    """

    def __init__(self, *, base_url: str = DEFAULT_BASE_URL) -> None:
        super().__init__(HTTPClientConfig(base_url=base_url))
        self.requests: list[HTTPRequest] = []
        self._replies: list[_QueuedReply] = []

    def reply_graphql_data(self, data: Mapping[str, Any]) -> Self:
        """Queues a `200 OK` Pipefy GraphQL response with `{"data": data}`."""
        return self.reply_json({"data": dict(data)})

    def reply_graphql_error(
        self,
        message: str,
        *,
        code: str | None = None,
        correlation_id: str | None = None,
    ) -> Self:
        """Queues a `200 OK` Pipefy GraphQL error response with an `errors` entry."""
        extensions: dict[str, Any] = {}
        if code is not None:
            extensions["code"] = code
        if correlation_id is not None:
            extensions["correlation_id"] = correlation_id
        error_obj: dict[str, Any] = {"message": message}
        if extensions:
            error_obj["extensions"] = extensions
        return self.reply_json({"data": None, "errors": [error_obj]})

    def reply_json(
        self,
        body: Any,
        *,
        status: int = 200,
        headers: Mapping[str, str] | None = None,
    ) -> Self:
        """Queues a JSON HTTP response."""
        import json

        raw = json.dumps(body).encode("utf-8")
        merged_headers = {"content-type": "application/json", **dict(headers or {})}
        return self.reply_bytes(raw, status=status, headers=merged_headers)

    def reply_bytes(
        self,
        content: bytes,
        *,
        status: int = 200,
        headers: Mapping[str, str] | None = None,
    ) -> Self:
        """Queues a raw bytes HTTP response (useful for `download_file` / `upload_file`)."""
        header_obj = Headers(dict(headers or {}))

        def _build(request: HTTPRequest) -> HTTPResponse:
            return HTTPResponse(request=request, status=status, headers=header_obj, content=content)

        self._replies.append(_build)
        return self

    def reply_timeout(self) -> Self:
        """Queues a simulated HTTP timeout error (translated to `PipefyTimeoutError`)."""

        def _raise_timeout(request: HTTPRequest) -> HTTPResponse:
            raise HTTPTimeoutError(request, attempts=1, reason="simulated timeout")

        self._replies.append(_raise_timeout)
        return self

    def reply_transport_error(self) -> Self:
        """Queues a simulated network failure (translated to `PipefyUnavailableError`)."""

        def _raise_transport(request: HTTPRequest) -> HTTPResponse:
            raise HTTPTransportError(request, attempts=1, reason="simulated transport error")

        self._replies.append(_raise_transport)
        return self

    def reply_error(self, error: Exception) -> Self:
        """Queues an arbitrary exception to be raised on the next request."""
        self._replies.append(error)
        return self

    async def send(self, request: HTTPRequest) -> HTTPResponse:
        self.requests.append(request)
        if not self._replies:
            raise AssertionError(
                f"FakePipefyHTTPClient received unexpected request: {request.method} {request.path}"
            )
        next_reply = self._replies.pop(0)
        if isinstance(next_reply, Exception):
            raise next_reply
        return next_reply(request)

    async def close(self) -> None:
        await super().close()
