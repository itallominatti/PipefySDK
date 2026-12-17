"""Typed models and parser for inbound Pipefy webhook payloads.

Pipefy pushes webhook events with a top-level `data` envelope:

    {
        "data": {
            "action": "card.move",
            "from": {"id": 123, "name": "Start"},
            "to": {"id": 456, "name": "Done"},
            "moved_by": {"id": 1, "name": "Ana", "username": "ana", "email": "..."},
            "card": {"id": 999, "title": "Order #1", "pipe_id": "301"}
        }
    }

Reference: https://developers.pipefy.com/docs/webhooks
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class WebhookAction(StrEnum):
    """Official Pipefy webhook event actions."""

    CARD_CREATE = "card.create"
    CARD_MOVE = "card.move"
    CARD_DONE = "card.done"
    CARD_DELETE = "card.delete"
    CARD_EXPIRED = "card.expired"
    CARD_LATE = "card.late"
    CARD_OVERDUE = "card.overdue"
    CARD_FIELD_UPDATE = "card.field_update"
    CARD_COMMENT_CREATE = "card.comment_create"
    CARD_EMAIL_RECEIVED = "card.email_received"


@dataclass(frozen=True, slots=True)
class WebhookUser:
    """User actor included in a Pipefy webhook event (`moved_by`, `created_by`, etc.)."""

    id: str | None = None
    name: str | None = None
    username: str | None = None
    email: str | None = field(default=None, repr=False)
    avatar_url: str | None = None


@dataclass(frozen=True, slots=True)
class WebhookPhase:
    """Phase reference included in `card.move` (`from`/`to`) or `card.create` (`on_phase`)."""

    id: str | None = None
    name: str | None = None


@dataclass(frozen=True, slots=True)
class WebhookCard:
    """Card summary included in Pipefy card webhook payloads."""

    id: str
    title: str | None = None
    pipe_id: str | None = None


@dataclass(frozen=True, slots=True)
class WebhookEvent:
    """Parsed inbound Pipefy webhook event.

    Common fields are strongly typed while `raw_data` retains the full `data` dict
    so services can inspect any event-specific attribute not modeled here.
    """

    action: str
    card: WebhookCard | None = None
    from_phase: WebhookPhase | None = None
    to_phase: WebhookPhase | None = None
    on_phase: WebhookPhase | None = None
    moved_by: WebhookUser | None = None
    created_by: WebhookUser | None = None
    field_id: str | None = None
    new_value: Any = None
    raw_data: Mapping[str, Any] = field(default_factory=dict, repr=False)


def parse_webhook_event(payload: object) -> WebhookEvent:
    """Parses a raw Pipefy webhook JSON payload into a typed `WebhookEvent`.

    Accepts either the full Pipefy envelope (`{"data": {"action": ...}}`) or the
    unwrapped `data` mapping directly. Raises `ValueError` if `action` is missing
    or `TypeError` if the payload is not a mapping.
    """
    if not isinstance(payload, Mapping):
        raise TypeError("Webhook payload must be a JSON object")

    inner = payload.get("data")
    data = inner if isinstance(inner, Mapping) else payload

    action = data.get("action")
    if not isinstance(action, str) or not action.strip():
        raise ValueError("Webhook payload is missing a non-empty 'action' field")

    raw_field = data.get("field")
    field_id = _str_or_none(raw_field.get("id")) if isinstance(raw_field, Mapping) else None

    return WebhookEvent(
        action=action.strip(),
        card=_parse_webhook_card(data.get("card")),
        from_phase=_parse_webhook_phase(data.get("from")),
        to_phase=_parse_webhook_phase(data.get("to")),
        on_phase=_parse_webhook_phase(data.get("on_phase")),
        moved_by=_parse_webhook_user(data.get("moved_by")),
        created_by=_parse_webhook_user(data.get("created_by")),
        field_id=field_id,
        new_value=data.get("new_value"),
        raw_data=dict(data),
    )


def _str_or_none(value: object) -> str | None:
    return None if value is None else str(value)


def _parse_webhook_user(data: object) -> WebhookUser | None:
    if not isinstance(data, Mapping):
        return None
    return WebhookUser(
        id=_str_or_none(data.get("id")),
        name=_str_or_none(data.get("name")),
        username=_str_or_none(data.get("username")),
        email=_str_or_none(data.get("email")),
        avatar_url=_str_or_none(data.get("avatar_url")),
    )


def _parse_webhook_phase(data: object) -> WebhookPhase | None:
    if not isinstance(data, Mapping):
        return None
    return WebhookPhase(
        id=_str_or_none(data.get("id")),
        name=_str_or_none(data.get("name")),
    )


def _parse_webhook_card(data: object) -> WebhookCard | None:
    if not isinstance(data, Mapping) or data.get("id") is None:
        return None
    return WebhookCard(
        id=str(data["id"]),
        title=_str_or_none(data.get("title")),
        pipe_id=_str_or_none(data.get("pipe_id")),
    )
