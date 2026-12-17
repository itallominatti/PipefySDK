from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

type PipefyID = int | str


class FieldUpdateOperation(StrEnum):
    """Incremental update modes supported by Pipefy's `updateFieldsValues` mutation."""

    ADD = "ADD"
    REMOVE = "REMOVE"
    REPLACE = "REPLACE"


class PipeReportExportState(StrEnum):
    """Lifecycle states of an asynchronous Pipefy report export (`pipeReportExport`)."""

    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class FieldAttribute:
    """Field entry used when creating a card (`createCard`) or table record (`createTableRecord`)."""

    field_id: str
    field_value: Any

    def to_graphql(self) -> dict[str, Any]:
        return {"field_id": self.field_id, "field_value": self.field_value}


@dataclass(frozen=True, slots=True)
class FieldValueUpdate:
    """Field entry used by Pipefy's `updateFieldsValues` mutation."""

    field_id: str
    value: Any
    operation: FieldUpdateOperation | str | None = None

    def to_graphql(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"fieldId": self.field_id, "value": self.value}
        if self.operation is not None:
            payload["operation"] = str(self.operation)
        return payload


@dataclass(frozen=True, slots=True)
class EmailAttachmentInput:
    """Attachment reference passed to Pipefy's `createInboxEmail` mutation."""

    file_url: str
    file_name: str

    def to_graphql(self) -> dict[str, str]:
        return {"fileUrl": self.file_url, "fileName": self.file_name}


@dataclass(frozen=True, slots=True)
class PageInfo:
    """Relay-style cursor pagination metadata returned by Pipefy connections."""

    has_next_page: bool = False
    end_cursor: str | None = None


@dataclass(frozen=True, slots=True)
class User:
    """Pipefy user reference (assignee, author, organization member, report requester)."""

    id: str
    name: str | None = None
    email: str | None = field(default=None, repr=False)
    username: str | None = None


@dataclass(frozen=True, slots=True)
class Label:
    """Pipe label attached to a pipe or card."""

    id: str
    name: str | None = None
    color: str | None = None


@dataclass(frozen=True, slots=True)
class FieldDefinition:
    """Metadata of a pipe start-form field or phase field."""

    id: str | None = None
    index_name: str | None = None
    field_type: str | None = None
    label: str | None = None
    required: bool | None = None
    options: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CardField:
    """A filled field on a Pipefy card or database table record."""

    name: str
    value: str | None = None
    field_id: str | None = None
    index_name: str | None = None
    field_type: str | None = None
    native_value: Any = None
    array_value: tuple[str, ...] = ()
    date_value: str | None = None
    datetime_value: str | None = None
    float_value: float | None = None
    report_value: str | None = None
    filled_at: str | None = None
    updated_at: str | None = None
    options: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Attachment:
    """File attachment linked to a Pipefy card."""

    path: str | None = None
    url: str | None = None
    field_id: str | None = None
    field_index_name: str | None = None
    field_type: str | None = None
    created_at: str | None = None
    created_by: User | None = None


@dataclass(frozen=True, slots=True)
class Comment:
    """Comment posted on a Pipefy card."""

    id: str
    text: str | None = None
    created_at: str | None = None
    author: User | None = None


@dataclass(frozen=True, slots=True)
class RelatedCard:
    """Summary of a connected card inside a parent/child relation."""

    id: str
    title: str | None = None
    fields: tuple[CardField, ...] = ()

    def field_by_name(self, name: str) -> CardField | None:
        return _find_field_by_name(self.fields, name)


@dataclass(frozen=True, slots=True)
class CardRelation:
    """Parent or child relation group attached to a Pipefy card."""

    id: str | None = None
    name: str | None = None
    cards: tuple[RelatedCard, ...] = ()


@dataclass(frozen=True, slots=True)
class PhaseSummary:
    """Compact representation of a Pipefy phase."""

    id: str
    name: str | None = None
    description: str | None = None
    done: bool | None = None
    cards_count: int | None = None


@dataclass(frozen=True, slots=True)
class Phase:
    """Detailed representation of a Pipefy phase and its fields."""

    id: str
    name: str | None = None
    description: str | None = None
    done: bool | None = None
    cards_count: int | None = None
    fields: tuple[FieldDefinition, ...] = ()


@dataclass(frozen=True, slots=True)
class PhaseHistory:
    """Historical record of a card's passage through a phase."""

    phase: PhaseSummary | None = None
    became_late: bool | None = None
    created_at: str | None = None
    draft: bool | None = None
    duration: int | None = None
    first_time_in: str | None = None
    last_time_in: str | None = None
    last_time_out: str | None = None


@dataclass(frozen=True, slots=True)
class PipeSummary:
    """Compact representation of a Pipefy pipe."""

    id: str
    name: str | None = None
    description: str | None = None
    email_address: str | None = None


@dataclass(frozen=True, slots=True)
class Webhook:
    """Webhook subscription configured on a Pipefy pipe."""

    id: str
    url: str | None = None
    name: str | None = None
    actions: tuple[str, ...] = ()
    email: str | None = field(default=None, repr=False)
    headers: Mapping[str, Any] | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class Pipe:
    """Pipefy pipe metadata, phases, labels, start form fields, and webhooks."""

    id: str
    name: str | None = None
    description: str | None = None
    email_address: str | None = None
    cards_count: int | None = None
    public: bool | None = None
    phases: tuple[PhaseSummary, ...] = ()
    labels: tuple[Label, ...] = ()
    start_form_fields: tuple[FieldDefinition, ...] = ()
    webhooks: tuple[Webhook, ...] = ()


@dataclass(frozen=True, slots=True)
class Card:
    """Pipefy card representation with ergonomic helpers for field and relation lookup."""

    id: str
    title: str | None = None
    suid: str | None = None
    url: str | None = None
    path: str | None = None
    done: bool | None = None
    expired: bool | None = None
    late: bool | None = None
    age: int | None = None
    current_phase_age: int | None = None
    due_date: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    finished_at: str | None = None
    started_current_phase_at: str | None = None
    creator_email: str | None = field(default=None, repr=False)
    email_messaging_address: str | None = None
    attachments_count: int | None = None
    comments_count: int | None = None
    checklist_items_count: int | None = None
    checklist_items_checked_count: int | None = None
    created_by: User | None = None
    current_phase: PhaseSummary | None = None
    pipe: PipeSummary | None = None
    assignees: tuple[User, ...] = ()
    labels: tuple[Label, ...] = ()
    fields: tuple[CardField, ...] = ()
    attachments: tuple[Attachment, ...] = ()
    comments: tuple[Comment, ...] = ()
    child_relations: tuple[CardRelation, ...] = ()
    parent_relations: tuple[CardRelation, ...] = ()
    phases_history: tuple[PhaseHistory, ...] = ()

    def field_by_id(self, field_id: str) -> CardField | None:
        """Returns the first field matching `field_id`, or `None`."""
        return _find_field_by_id(self.fields, field_id)

    def field_by_name(self, name: str) -> CardField | None:
        """Returns the first field matching `name` (case-insensitive, trimmed), or `None`."""
        return _find_field_by_name(self.fields, name)

    def field_value(self, field_id: str) -> str | None:
        """Returns the `value` of the field matching `field_id`, or `None`."""
        found = self.field_by_id(field_id)
        return found.value if found is not None else None

    def fields_by_ids(self, field_ids: Iterable[str]) -> dict[str, str | None]:
        """Returns a `{field_id: value}` map for all requested IDs (`None` when absent)."""
        by_id = {f.field_id: f.value for f in self.fields if f.field_id is not None}
        return {field_id: by_id.get(field_id) for field_id in field_ids}

    def fields_by_names(self, names: Iterable[str]) -> dict[str, str | None]:
        """Returns a `{name: value}` map matched case-insensitively (`None` when absent)."""
        by_name = {f.name.strip().casefold(): f.value for f in self.fields}
        return {name: by_name.get(name.strip().casefold()) for name in names}

    def relation_by_name(self, name: str) -> CardRelation | None:
        """Returns the first child relation matching `name` (case-insensitive), or `None`."""
        target = name.strip().casefold()
        for relation in self.child_relations:
            if relation.name is not None and relation.name.strip().casefold() == target:
                return relation
        return None


@dataclass(frozen=True, slots=True)
class CardPage:
    """One page of cards returned by a cursor-paginated query."""

    cards: tuple[Card, ...]
    page_info: PageInfo


@dataclass(frozen=True, slots=True)
class PipeReportExport:
    """Status and download link of a Pipefy pipe report export."""

    id: str
    state: str | None = None
    file_url: str | None = None
    started_at: str | None = None
    requested_by: User | None = None


@dataclass(frozen=True, slots=True)
class InboxEmail:
    """Shared inbox email created via Pipefy's `createInboxEmail` mutation."""

    id: str
    state: str | None = None


@dataclass(frozen=True, slots=True)
class TableSummary:
    """Compact representation of a Pipefy Database Table."""

    id: str
    name: str | None = None


@dataclass(frozen=True, slots=True)
class TableRecord:
    """Record stored in a Pipefy Database Table."""

    id: str
    title: str | None = None
    done: bool | None = None
    created_at: str | None = None
    updated_at: str | None = None
    table: TableSummary | None = None
    fields: tuple[CardField, ...] = ()

    def field_by_id(self, field_id: str) -> CardField | None:
        return _find_field_by_id(self.fields, field_id)

    def field_by_name(self, name: str) -> CardField | None:
        return _find_field_by_name(self.fields, name)

    def field_value(self, field_id: str) -> str | None:
        found = self.field_by_id(field_id)
        return found.value if found is not None else None


@dataclass(frozen=True, slots=True)
class TableRecordPage:
    """One page of table records returned by `list_table_records`."""

    records: tuple[TableRecord, ...]
    page_info: PageInfo


def _find_field_by_id(fields: tuple[CardField, ...], field_id: str) -> CardField | None:
    for item in fields:
        if item.field_id == field_id:
            return item
    return None


def _find_field_by_name(fields: tuple[CardField, ...], name: str) -> CardField | None:
    target = name.strip().casefold()
    for item in fields:
        if item.name.strip().casefold() == target:
            return item
    return None


def _as_str(value: object) -> str | None:
    if value is None:
        return None
    return str(value)


def _as_bool(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def _as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    return value if isinstance(value, int) else None


def _as_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _as_str_tuple(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(str(item) for item in value if item is not None)


def _parse_list[T](raw: object, parser: Callable[[object], T | None]) -> tuple[T, ...]:
    if not isinstance(raw, list):
        return ()
    return tuple(parsed for item in raw if (parsed := parser(item)) is not None)


def parse_page_info(data: object) -> PageInfo:
    if not isinstance(data, Mapping):
        return PageInfo()
    return PageInfo(
        has_next_page=bool(data.get("hasNextPage", False)),
        end_cursor=_as_str(data.get("endCursor")),
    )


def parse_user(data: object) -> User | None:
    if not isinstance(data, Mapping) or data.get("id") is None:
        return None
    return User(
        id=str(data["id"]),
        name=_as_str(data.get("name")),
        email=_as_str(data.get("email")),
        username=_as_str(data.get("username")),
    )


def parse_label(data: object) -> Label | None:
    if not isinstance(data, Mapping) or data.get("id") is None:
        return None
    return Label(
        id=str(data["id"]),
        name=_as_str(data.get("name")),
        color=_as_str(data.get("color")),
    )


def parse_field_definition(data: object) -> FieldDefinition | None:
    if not isinstance(data, Mapping):
        return None
    return FieldDefinition(
        id=_as_str(data.get("id")),
        index_name=_as_str(data.get("index_name")),
        field_type=_as_str(data.get("type")),
        label=_as_str(data.get("label")),
        required=_as_bool(data.get("required")),
        options=_as_str_tuple(data.get("options")),
    )


def parse_card_field(data: object) -> CardField | None:
    if not isinstance(data, Mapping):
        return None
    field_meta = data.get("field")
    phase_field_meta = data.get("phase_field")

    field_id: str | None = None
    index_name = _as_str(data.get("indexName"))
    field_type: str | None = None
    options: tuple[str, ...] = ()

    if isinstance(field_meta, Mapping):
        field_id = _as_str(field_meta.get("id"))
        index_name = index_name or _as_str(field_meta.get("index_name"))
        field_type = _as_str(field_meta.get("type"))
    if isinstance(phase_field_meta, Mapping):
        field_id = field_id or _as_str(phase_field_meta.get("id"))
        index_name = index_name or _as_str(phase_field_meta.get("index_name"))
        options = _as_str_tuple(phase_field_meta.get("options"))

    return CardField(
        name=_as_str(data.get("name")) or "",
        value=_as_str(data.get("value")),
        field_id=field_id,
        index_name=index_name,
        field_type=field_type,
        native_value=data.get("native_value"),
        array_value=_as_str_tuple(data.get("array_value")),
        date_value=_as_str(data.get("date_value")),
        datetime_value=_as_str(data.get("datetime_value")),
        float_value=_as_float(data.get("float_value")),
        report_value=_as_str(data.get("report_value")),
        filled_at=_as_str(data.get("filled_at")),
        updated_at=_as_str(data.get("updated_at")),
        options=options,
    )


def parse_attachment(data: object) -> Attachment | None:
    if not isinstance(data, Mapping):
        return None
    field_meta = data.get("field")
    field_id: str | None = None
    field_index_name: str | None = None
    field_type: str | None = None
    if isinstance(field_meta, Mapping):
        field_id = _as_str(field_meta.get("id"))
        field_index_name = _as_str(field_meta.get("index_name"))
        field_type = _as_str(field_meta.get("type"))

    return Attachment(
        path=_as_str(data.get("path")),
        url=_as_str(data.get("url")),
        field_id=field_id,
        field_index_name=field_index_name,
        field_type=field_type,
        created_at=_as_str(data.get("createdAt")),
        created_by=parse_user(data.get("createdBy")),
    )


def parse_comment_mapping(data: Mapping[str, Any]) -> Comment:
    return Comment(
        id=str(data["id"]),
        text=_as_str(data.get("text")),
        created_at=_as_str(data.get("created_at")),
        author=parse_user(data.get("author")),
    )


def parse_comment(data: object) -> Comment | None:
    if not isinstance(data, Mapping) or data.get("id") is None:
        return None
    return parse_comment_mapping(data)


def parse_phase_summary(data: object) -> PhaseSummary | None:
    if not isinstance(data, Mapping) or data.get("id") is None:
        return None
    return PhaseSummary(
        id=str(data["id"]),
        name=_as_str(data.get("name")),
        description=_as_str(data.get("description")),
        done=_as_bool(data.get("done")),
        cards_count=_as_int(data.get("cards_count")),
    )


def parse_phase(data: Mapping[str, Any]) -> Phase:
    return Phase(
        id=str(data["id"]),
        name=_as_str(data.get("name")),
        description=_as_str(data.get("description")),
        done=_as_bool(data.get("done")),
        cards_count=_as_int(data.get("cards_count")),
        fields=_parse_list(data.get("fields"), parse_field_definition),
    )


def parse_pipe_summary(data: object) -> PipeSummary | None:
    if not isinstance(data, Mapping) or data.get("id") is None:
        return None
    return PipeSummary(
        id=str(data["id"]),
        name=_as_str(data.get("name")),
        description=_as_str(data.get("description")),
        email_address=_as_str(data.get("emailAddress")),
    )


def parse_webhook_mapping(data: Mapping[str, Any]) -> Webhook:
    raw_headers = data.get("headers")
    headers = dict(raw_headers) if isinstance(raw_headers, Mapping) else None
    return Webhook(
        id=str(data["id"]),
        url=_as_str(data.get("url")),
        name=_as_str(data.get("name")),
        actions=_as_str_tuple(data.get("actions")),
        email=_as_str(data.get("email")),
        headers=headers,
    )


def parse_webhook(data: object) -> Webhook | None:
    if not isinstance(data, Mapping) or data.get("id") is None:
        return None
    return parse_webhook_mapping(data)


def parse_pipe(data: Mapping[str, Any]) -> Pipe:
    return Pipe(
        id=str(data["id"]),
        name=_as_str(data.get("name")),
        description=_as_str(data.get("description")),
        email_address=_as_str(data.get("emailAddress")),
        cards_count=_as_int(data.get("cards_count")),
        public=_as_bool(data.get("public")),
        phases=_parse_list(data.get("phases"), parse_phase_summary),
        labels=_parse_list(data.get("labels"), parse_label),
        start_form_fields=_parse_list(data.get("start_form_fields"), parse_field_definition),
        webhooks=_parse_list(data.get("webhooks"), parse_webhook),
    )


def parse_card_relation(data: object) -> CardRelation | None:
    if not isinstance(data, Mapping):
        return None
    raw_cards = data.get("cards")
    cards: list[RelatedCard] = []
    if isinstance(raw_cards, list):
        for item in raw_cards:
            if not isinstance(item, Mapping) or item.get("id") is None:
                continue
            cards.append(
                RelatedCard(
                    id=str(item["id"]),
                    title=_as_str(item.get("title")),
                    fields=_parse_list(item.get("fields"), parse_card_field),
                )
            )
    return CardRelation(
        id=_as_str(data.get("id")),
        name=_as_str(data.get("name")),
        cards=tuple(cards),
    )


def parse_phase_history(data: object) -> PhaseHistory | None:
    if not isinstance(data, Mapping):
        return None
    return PhaseHistory(
        phase=parse_phase_summary(data.get("phase")),
        became_late=_as_bool(data.get("became_late")),
        created_at=_as_str(data.get("created_at")),
        draft=_as_bool(data.get("draft")),
        duration=_as_int(data.get("duration")),
        first_time_in=_as_str(data.get("firstTimeIn")),
        last_time_in=_as_str(data.get("lastTimeIn")),
        last_time_out=_as_str(data.get("lastTimeOut")),
    )


def parse_card(data: Mapping[str, Any]) -> Card:
    created_at = _as_str(data.get("createdAt")) or _as_str(data.get("created_at"))
    return Card(
        id=str(data["id"]),
        title=_as_str(data.get("title")),
        suid=_as_str(data.get("suid")),
        url=_as_str(data.get("url")),
        path=_as_str(data.get("path")),
        done=_as_bool(data.get("done")),
        expired=_as_bool(data.get("expired")),
        late=_as_bool(data.get("late")),
        age=_as_int(data.get("age")),
        current_phase_age=_as_int(data.get("current_phase_age")),
        due_date=_as_str(data.get("due_date")),
        created_at=created_at,
        updated_at=_as_str(data.get("updated_at")),
        finished_at=_as_str(data.get("finished_at")),
        started_current_phase_at=_as_str(data.get("started_current_phase_at")),
        creator_email=_as_str(data.get("creatorEmail")),
        email_messaging_address=_as_str(data.get("emailMessagingAddress")),
        attachments_count=_as_int(data.get("attachments_count")),
        comments_count=_as_int(data.get("comments_count")),
        checklist_items_count=_as_int(data.get("checklist_items_count")),
        checklist_items_checked_count=_as_int(data.get("checklist_items_checked_count")),
        created_by=parse_user(data.get("createdBy")),
        current_phase=parse_phase_summary(data.get("current_phase")),
        pipe=parse_pipe_summary(data.get("pipe")),
        assignees=_parse_list(data.get("assignees"), parse_user),
        labels=_parse_list(data.get("labels"), parse_label),
        fields=_parse_list(data.get("fields"), parse_card_field),
        attachments=_parse_list(data.get("attachments"), parse_attachment),
        comments=_parse_list(data.get("comments"), parse_comment),
        child_relations=_parse_list(data.get("child_relations"), parse_card_relation),
        parent_relations=_parse_list(data.get("parent_relations"), parse_card_relation),
        phases_history=_parse_list(data.get("phases_history"), parse_phase_history),
    )


def parse_card_connection(data: object) -> CardPage:
    if not isinstance(data, Mapping):
        return CardPage(cards=(), page_info=PageInfo())
    raw_edges = data.get("edges")
    cards: list[Card] = []
    if isinstance(raw_edges, list):
        for edge in raw_edges:
            if not isinstance(edge, Mapping):
                continue
            node = edge.get("node")
            if isinstance(node, Mapping) and node.get("id") is not None:
                cards.append(parse_card(node))
    return CardPage(cards=tuple(cards), page_info=parse_page_info(data.get("pageInfo")))


def parse_pipe_report_export(data: Mapping[str, Any]) -> PipeReportExport:
    return PipeReportExport(
        id=str(data["id"]),
        state=_as_str(data.get("state")),
        file_url=_as_str(data.get("fileURL")),
        started_at=_as_str(data.get("startedAt")),
        requested_by=parse_user(data.get("requestedBy")),
    )


def parse_inbox_email(data: Mapping[str, Any]) -> InboxEmail:
    return InboxEmail(
        id=str(data["id"]),
        state=_as_str(data.get("state")),
    )


def parse_table_record(data: Mapping[str, Any]) -> TableRecord:
    raw_table = data.get("table")
    table = (
        TableSummary(id=str(raw_table["id"]), name=_as_str(raw_table.get("name")))
        if isinstance(raw_table, Mapping) and raw_table.get("id") is not None
        else None
    )
    raw_fields = data.get("record_fields")
    fields = (
        tuple(parsed for item in raw_fields if (parsed := parse_card_field(item)) is not None)
        if isinstance(raw_fields, list)
        else ()
    )
    return TableRecord(
        id=str(data["id"]),
        title=_as_str(data.get("title")),
        done=_as_bool(data.get("done")),
        created_at=_as_str(data.get("created_at")),
        updated_at=_as_str(data.get("updated_at")),
        table=table,
        fields=fields,
    )


def parse_table_record_connection(data: object) -> TableRecordPage:
    if not isinstance(data, Mapping):
        return TableRecordPage(records=(), page_info=PageInfo())
    raw_edges = data.get("edges")
    records: list[TableRecord] = []
    if isinstance(raw_edges, list):
        for edge in raw_edges:
            if not isinstance(edge, Mapping):
                continue
            node = edge.get("node")
            if isinstance(node, Mapping) and node.get("id") is not None:
                records.append(parse_table_record(node))
    return TableRecordPage(records=tuple(records), page_info=parse_page_info(data.get("pageInfo")))
