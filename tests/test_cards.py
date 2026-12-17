import json

import httpx
import pytest

from pipefysdk import (
    FieldAttribute,
    FieldUpdateOperation,
    FieldValueUpdate,
    PipefyClient,
    PipefyConfig,
    PipefyError,
    PipefyNotFoundError,
    PipefyUserErrorsError,
)
from tests.conftest import FakeServer, noop_sleep


def _sample_card_payload(card_id: str = "1001") -> dict[str, object]:
    return {
        "id": card_id,
        "suid": "suid-1",
        "title": "Cliente Acme",
        "url": f"https://app.pipefy.com/pipes/10#cards/{card_id}",
        "path": f"/pipes/10#cards/{card_id}",
        "done": False,
        "expired": False,
        "late": True,
        "age": 3600,
        "current_phase_age": 1200,
        "due_date": "2026-12-01T10:00:00Z",
        "createdAt": "2026-11-30T10:00:00Z",
        "updated_at": "2026-11-30T11:00:00Z",
        "finished_at": None,
        "started_current_phase_at": "2026-11-30T10:30:00Z",
        "creatorEmail": "owner@example.com",
        "emailMessagingAddress": "card1001@mail.pipefy.com",
        "attachments_count": 1,
        "comments_count": 1,
        "checklist_items_count": 2,
        "checklist_items_checked_count": 1,
        "createdBy": {"id": "7", "name": "Creator", "email": "creator@example.com"},
        "current_phase": {"id": "200", "name": "Análise", "description": "Em análise"},
        "pipe": {"id": "10", "name": "Credenciamento", "description": "Pipe principal"},
        "assignees": [{"id": "8", "name": "Analista", "email": "analista@example.com"}],
        "labels": [{"id": "9", "name": "Urgente", "color": "#ff0000"}],
        "fields": [
            {
                "field": {"id": "cnpj", "index_name": "cnpj_idx", "type": "short_text"},
                "phase_field": {"id": "cnpj", "index_name": "cnpj_idx", "options": ["A", "B"]},
                "name": "CNPJ",
                "value": "12.345.678/0001-99",
                "native_value": "12.345.678/0001-99",
                "array_value": ["12.345.678/0001-99"],
                "float_value": 12.5,
                "report_value": "12345678000199",
                "filled_at": "2026-11-30T10:01:00Z",
                "updated_at": "2026-11-30T10:02:00Z",
            },
            {
                "field": {"id": "flag", "type": "checkbox"},
                "name": "Ativo",
                "value": "Sim",
                "float_value": True,
            },
        ],
        "attachments": [
            {
                "path": "orgs/1/contrato.pdf",
                "url": "https://storage.pipefy.com/contrato.pdf",
                "createdAt": "2026-11-30T10:05:00Z",
                "createdBy": {"id": "7", "name": "Creator"},
                "field": {"id": "anexo_contrato", "index_name": "contrato", "type": "attachment"},
            }
        ],
        "comments": [
            {
                "id": "c1",
                "text": "Tudo certo",
                "created_at": "2026-11-30T10:10:00Z",
                "author": {"id": "8", "name": "Analista"},
            }
        ],
        "child_relations": [
            {
                "id": "rel-1",
                "name": "Distribuidor",
                "cards": [
                    {
                        "id": "2001",
                        "title": "Dist A",
                        "fields": [{"name": "CNPJ Distribuidor", "value": "99.888.777/0001-00"}],
                    },
                    "invalid-card-entry",
                ],
            }
        ],
        "parent_relations": [{"id": "rel-0", "name": "Pai", "cards": []}],
        "phases_history": [
            {
                "phase": {"id": "199", "name": "Triagem"},
                "became_late": False,
                "created_at": "2026-11-30T09:00:00Z",
                "draft": False,
                "duration": 600,
                "firstTimeIn": "2026-11-30T09:00:00Z",
                "lastTimeIn": "2026-11-30T09:00:00Z",
                "lastTimeOut": "2026-11-30T09:10:00Z",
            }
        ],
    }


async def test_get_card_standard_and_full_with_helpers(
    server: FakeServer, config: PipefyConfig
) -> None:
    server.reply(
        httpx.Response(200, json={"data": {"card": _sample_card_payload("1001")}}),
        httpx.Response(200, json={"data": {"card": _sample_card_payload("1001")}}),
    )

    async with PipefyClient(config, sleep=noop_sleep) as client:
        card = await client.get_card(1001)
        full_card = await client.get_card("1001", full=True)

    assert card.id == "1001"
    assert card.title == "Cliente Acme"
    assert card.current_phase is not None and card.current_phase.id == "200"
    assert card.pipe is not None and card.pipe.name == "Credenciamento"
    assert card.assignees[0].id == "8"
    assert "analista@example.com" not in repr(card.assignees[0])
    assert card.assignees[0].email == "analista@example.com"
    assert "owner@example.com" not in repr(card)

    assert card.field_value("cnpj") == "12.345.678/0001-99"
    assert card.field_value("missing") is None
    assert card.field_by_name("  cnpj ") is not None
    assert card.field_by_name("inexistente") is None
    assert card.fields_by_ids(["cnpj", "missing"]) == {
        "cnpj": "12.345.678/0001-99",
        "missing": None,
    }
    assert card.fields_by_names(["CNPJ", "Outro"]) == {
        "CNPJ": "12.345.678/0001-99",
        "Outro": None,
    }
    assert card.fields[0].float_value == 12.5
    assert card.fields[1].float_value is None

    rel = card.relation_by_name("distribuidor")
    assert rel is not None
    assert rel.cards[0].field_by_name("cnpj distribuidor") is not None
    assert card.relation_by_name("missing") is None

    assert full_card.comments[0].text == "Tudo certo"
    assert full_card.phases_history[0].duration == 600
    assert full_card.parent_relations[0].name == "Pai"


async def test_get_card_not_found_and_malformed(server: FakeServer, config: PipefyConfig) -> None:
    server.reply(
        httpx.Response(200, json={"data": {"card": None}}),
        httpx.Response(200, json={"data": {"card": {"title": "no id"}}}),
    )

    async with PipefyClient(config, sleep=noop_sleep) as client:
        with pytest.raises(PipefyNotFoundError):
            await client.get_card(999)
        with pytest.raises(PipefyError, match="Unexpected card payload"):
            await client.get_card(999)


async def test_get_card_fields_attachments_and_child_relations(
    server: FakeServer, config: PipefyConfig
) -> None:
    server.reply(
        httpx.Response(
            200,
            json={
                "data": {
                    "card": {
                        "id": "10",
                        "fields": [{"field": {"id": "f1"}, "name": "Nome", "value": "Maria"}],
                    }
                }
            },
        ),
        httpx.Response(200, json={"data": {"card": {"id": "10", "fields": None}}}),
        httpx.Response(
            200,
            json={
                "data": {
                    "card": {
                        "id": "10",
                        "attachments": [
                            {"path": "a/doc.pdf", "url": "https://cdn.pipefy.com/doc.pdf"}
                        ],
                    }
                }
            },
        ),
        httpx.Response(200, json={"data": {"card": {"id": "10", "attachments": None}}}),
        httpx.Response(
            200,
            json={
                "data": {
                    "card": {
                        "id": "10",
                        "title": "Card 10",
                        "fields": [],
                        "child_relations": [{"id": "r1", "name": "Filhos", "cards": []}],
                    }
                }
            },
        ),
    )

    async with PipefyClient(config, sleep=noop_sleep) as client:
        fields = await client.get_card_fields(10)
        empty_fields = await client.get_card_fields(10)
        attachments = await client.get_card_attachments(10)
        empty_attachments = await client.get_card_attachments(10)
        with_rel = await client.get_card_with_child_relations(10)

    assert len(fields) == 1 and fields[0].field_id == "f1"
    assert empty_fields == ()
    assert len(attachments) == 1 and attachments[0].path == "a/doc.pdf"
    assert empty_attachments == ()
    assert with_rel.child_relations[0].name == "Filhos"


async def test_find_list_pipe_and_phase_cards_pagination(
    server: FakeServer, config: PipefyConfig
) -> None:
    server.reply(
        httpx.Response(
            200,
            json={
                "data": {
                    "findCards": {
                        "pageInfo": {"hasNextPage": True, "endCursor": "cur-1"},
                        "edges": [
                            {"node": {"id": "1", "title": "A"}},
                            "bad-edge",
                            {"node": {"title": "no-id"}},
                        ],
                    }
                }
            },
        ),
        httpx.Response(
            200,
            json={
                "data": {
                    "findCards": {
                        "pageInfo": {"hasNextPage": False, "endCursor": None},
                        "edges": [{"node": {"id": "2", "title": "B"}}],
                    }
                }
            },
        ),
        httpx.Response(
            200,
            json={
                "data": {
                    "allCards": {
                        "pageInfo": {"hasNextPage": False, "endCursor": None},
                        "edges": [{"node": {"id": "3", "title": "C"}}],
                    }
                }
            },
        ),
        httpx.Response(
            200,
            json={
                "data": {
                    "phase": {
                        "id": "55",
                        "cards": {
                            "pageInfo": {"hasNextPage": True, "endCursor": "cur-p1"},
                            "edges": [{"node": {"id": "4", "title": "D"}}],
                        },
                    }
                }
            },
        ),
        httpx.Response(
            200,
            json={
                "data": {
                    "phase": {
                        "id": "55",
                        "cards": {
                            "pageInfo": {"hasNextPage": True, "endCursor": "cur-p2"},
                            "edges": [{"node": {"id": "5", "title": "E"}}],
                        },
                    }
                }
            },
        ),
        httpx.Response(200, json={"data": {"findCards": None}}),
    )

    async with PipefyClient(config, sleep=noop_sleep) as client:
        found = await client.find_all_cards(10, "cnpj", "123", page_size=20)
        listed = await client.list_all_pipe_cards(10, filter={"field": "updated_at"})
        phase_cards = await client.list_all_phase_cards(55, max_pages=2)
        empty_page = await client.find_cards(10, "cnpj", "none")

        with pytest.raises(ValueError, match="page size"):
            await client.find_cards(10, "cnpj", "123", first=51)
        with pytest.raises(ValueError, match="page size"):
            await client.find_cards(10, "cnpj", "123", first=0)
        with pytest.raises(ValueError, match="max_pages"):
            await client.list_all_phase_cards(55, max_pages=0)

    assert [c.id for c in found] == ["1", "2"]
    assert [c.id for c in listed] == ["3"]
    assert [c.id for c in phase_cards] == ["4", "5"]
    assert empty_page.cards == ()


async def test_card_mutations_create_update_move_delete_comment(
    server: FakeServer, config: PipefyConfig
) -> None:
    server.reply(
        httpx.Response(
            200, json={"data": {"createCard": {"card": {"id": "700", "title": "Novo"}}}}
        ),
        httpx.Response(
            200, json={"data": {"updateCard": {"card": {"id": "700", "title": "Edit"}}}}
        ),
        httpx.Response(
            200,
            json={"data": {"updateFieldsValues": {"success": True, "userErrors": []}}},
        ),
        httpx.Response(
            200,
            json={
                "data": {
                    "moveCardToPhase": {
                        "card": {"id": "700", "current_phase": {"id": "88", "name": "Concluído"}}
                    }
                }
            },
        ),
        httpx.Response(200, json={"data": {"deleteCard": {"success": True}}}),
        httpx.Response(
            200,
            json={"data": {"createComment": {"comment": {"id": "cm-1", "text": "Aprovado"}}}},
        ),
    )

    async with PipefyClient(config, sleep=noop_sleep) as client:
        created = await client.create_card(
            10,
            [FieldAttribute("cnpj", "123")],
            title="Novo",
            phase_id=20,
            assignee_ids=[1],
            label_ids=[2],
            due_date="2026-12-10T00:00:00Z",
            parent_ids=[99],
        )
        updated = await client.update_card(
            700,
            title="Edit",
            due_date="2026-12-12T00:00:00Z",
            assignee_ids=[1, 2],
            label_ids=[3],
        )
        ok_field = await client.update_field(
            700,
            "responsaveis",
            ["1"],
            operation=FieldUpdateOperation.ADD,
        )
        moved = await client.move_card_to_phase(700, 88)
        deleted = await client.delete_card(700)
        comment = await client.create_comment(700, "Aprovado")

    assert created.id == "700"
    assert updated.title == "Edit"
    assert ok_field is True
    assert moved.current_phase is not None and moved.current_phase.id == "88"
    assert deleted is True
    assert comment.id == "cm-1" and comment.text == "Aprovado"

    delete_payload = json.loads(server.requests[4].content)
    assert delete_payload["variables"] == {"input": {"id": "700"}}


async def test_card_mutation_validations_and_errors(
    server: FakeServer, config: PipefyConfig
) -> None:
    server.reply(
        httpx.Response(
            200,
            json={
                "data": {
                    "updateFieldsValues": {
                        "success": False,
                        "userErrors": [
                            {"field": "cnpj", "message": "Invalid format"},
                            {"field": None, "message": "General failure"},
                            "ignored-non-dict",
                        ],
                    }
                }
            },
        ),
        httpx.Response(
            200,
            json={"data": {"updateFieldsValues": {"success": False, "userErrors": None}}},
        ),
        httpx.Response(200, json={"data": {"createComment": {"comment": {"text": "no id"}}}}),
        httpx.Response(200, json={"data": {"deleteCard": None}}),
        httpx.Response(200, json={"data": {"createCard": {"card": None}}}),
    )

    async with PipefyClient(config, sleep=noop_sleep) as client:
        with pytest.raises(ValueError, match="at least one attribute"):
            await client.update_card(700)
        with pytest.raises(ValueError, match="at least one FieldValueUpdate"):
            await client.update_fields(700, [])
        with pytest.raises(ValueError, match="comment text"):
            await client.create_comment(700, "   ")

        with pytest.raises(PipefyUserErrorsError) as exc_info:
            await client.update_fields(700, [FieldValueUpdate("cnpj", "bad")])
        assert len(exc_info.value.user_errors) == 2

        with pytest.raises(PipefyUserErrorsError, match="success=False"):
            await client.update_field(700, "cnpj", "bad")

        with pytest.raises(PipefyError, match="createComment"):
            await client.create_comment(700, "ok")

        with pytest.raises(PipefyError, match="deleteCard"):
            await client.delete_card(700)

        with pytest.raises(PipefyError, match="createCard"):
            await client.create_card(10)
