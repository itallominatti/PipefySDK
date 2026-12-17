import json

import httpx
import pytest

from pipefysdk import (
    PipefyClient,
    PipefyConfig,
    PipefyError,
    WebhookAction,
    parse_webhook_event,
)
from tests.conftest import FakeServer, noop_sleep


async def test_list_create_and_delete_webhooks(server: FakeServer, config: PipefyConfig) -> None:
    server.reply(
        httpx.Response(
            200,
            json={
                "data": {
                    "pipe": {
                        "id": "301",
                        "webhooks": [
                            {
                                "id": "w1",
                                "name": "Hook",
                                "url": "https://example.com/webhook",
                                "actions": ["card.move"],
                            }
                        ],
                    }
                }
            },
        ),
        httpx.Response(200, json={"data": {"pipe": {"id": "301", "webhooks": None}}}),
        httpx.Response(
            200,
            json={
                "data": {
                    "createWebhook": {
                        "webhook": {
                            "id": "w2",
                            "name": "Created",
                            "url": "https://example.com/new",
                            "actions": ["card.create", "card.move"],
                            "email": "alerts@example.com",
                            "headers": {"X-Secret": "abc"},
                        }
                    }
                }
            },
        ),
        httpx.Response(200, json={"data": {"deleteWebhook": {"success": True}}}),
        httpx.Response(200, json={"data": {"createWebhook": {"webhook": {"url": "missing-id"}}}}),
    )

    async with PipefyClient(config, sleep=noop_sleep) as client:
        hooks = await client.list_webhooks(301)
        empty = await client.list_webhooks(301)
        created = await client.create_webhook(
            301,
            name="Created",
            url="https://example.com/new",
            actions=[WebhookAction.CARD_CREATE, WebhookAction.CARD_MOVE],
            email="alerts@example.com",
            headers={"X-Secret": "abc"},
        )
        deleted = await client.delete_webhook("w2")

        with pytest.raises(PipefyError, match="createWebhook"):
            await client.create_webhook(
                301,
                name="Bad",
                url="https://example.com/bad",
                actions=[WebhookAction.CARD_MOVE],
            )
        with pytest.raises(TypeError, match="not a string"):
            await client.create_webhook(
                301,
                name="Bad",
                url="https://example.com/bad",
                actions="card.move",
            )
        with pytest.raises(ValueError, match="at least one webhook action"):
            await client.create_webhook(
                301,
                name="Bad",
                url="https://example.com/bad",
                actions=[],
            )

    assert len(hooks) == 1 and hooks[0].id == "w1"
    assert empty == ()
    assert created.id == "w2"
    assert deleted is True
    sent = json.loads(server.requests[2].content)["variables"]["input"]
    assert sent["actions"] == ["card.create", "card.move"]
    assert sent["headers"] == {"X-Secret": "abc"}


def test_parse_webhook_event_card_move_create_and_field_update() -> None:
    move_event = parse_webhook_event(
        {
            "data": {
                "action": "card.move",
                "from": {"id": 10, "name": "Triagem"},
                "to": {"id": 20, "name": "Aprovado"},
                "moved_by": {
                    "id": 7,
                    "name": "Ana",
                    "username": "ana",
                    "email": "ana@example.com",
                    "avatar_url": "https://img/ana.png",
                },
                "card": {"id": 999, "title": "Pedido 1", "pipe_id": "301"},
            }
        }
    )
    assert move_event.action == WebhookAction.CARD_MOVE
    assert move_event.card is not None and move_event.card.id == "999"
    assert move_event.from_phase is not None and move_event.from_phase.id == "10"
    assert move_event.to_phase is not None and move_event.to_phase.name == "Aprovado"
    assert move_event.moved_by is not None and move_event.moved_by.username == "ana"
    assert "ana@example.com" not in repr(move_event.moved_by)

    create_event = parse_webhook_event(
        {
            "action": "card.field_update",
            "on_phase": {"id": 1, "name": "Início"},
            "created_by": {"id": 2, "name": "Bot"},
            "field": {"id": "status_cliente"},
            "new_value": "ATIVO",
            "card": {"title": "missing-id"},
        }
    )
    assert create_event.action == WebhookAction.CARD_FIELD_UPDATE
    assert create_event.on_phase is not None and create_event.on_phase.id == "1"
    assert create_event.created_by is not None and create_event.created_by.id == "2"
    assert create_event.field_id == "status_cliente"
    assert create_event.new_value == "ATIVO"
    assert create_event.card is None


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"data": {}},
        {"data": {"action": "   "}},
        {"data": {"action": 123}},
    ],
)
def test_parse_webhook_event_invalid_payloads(payload: object) -> None:
    with pytest.raises(ValueError):
        parse_webhook_event(payload)


def test_parse_webhook_event_non_mapping_raises_type_error() -> None:
    with pytest.raises(TypeError):
        parse_webhook_event("not-a-dict")
