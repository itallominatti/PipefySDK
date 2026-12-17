import httpx

from pipefysdk import PipefyClient, PipefyConfig
from tests.conftest import FakeServer, noop_sleep


async def test_get_pipe_phase_and_organization_users(
    server: FakeServer, config: PipefyConfig
) -> None:
    server.reply(
        httpx.Response(
            200,
            json={
                "data": {
                    "pipe": {
                        "id": "301",
                        "name": "Credenciamento",
                        "description": "Fluxo de credenciamento",
                        "emailAddress": "pipe301@mail.pipefy.com",
                        "cards_count": 42,
                        "public": False,
                        "phases": [
                            {
                                "id": "10",
                                "name": "Triagem",
                                "description": "Entrada",
                                "done": False,
                                "cards_count": 12,
                            }
                        ],
                        "labels": [{"id": "l1", "name": "VIP", "color": "#00ff00"}],
                        "start_form_fields": [
                            {
                                "id": "cnpj",
                                "index_name": "cnpj",
                                "label": "CNPJ",
                                "type": "short_text",
                                "required": True,
                                "options": [],
                            }
                        ],
                        "webhooks": [
                            {
                                "id": "w1",
                                "name": "Hook",
                                "url": "https://api.example.com/hook",
                                "actions": ["card.move"],
                            }
                        ],
                    }
                }
            },
        ),
        httpx.Response(
            200,
            json={
                "data": {
                    "phase": {
                        "id": "10",
                        "name": "Triagem",
                        "description": "Entrada",
                        "done": False,
                        "cards_count": 12,
                        "fields": [
                            {
                                "id": "status_aprovacao",
                                "index_name": "status_aprovacao",
                                "label": "Status",
                                "type": "select",
                                "required": True,
                                "options": ["Aprovado", "Reprovado"],
                            }
                        ],
                    }
                }
            },
        ),
        httpx.Response(
            200,
            json={
                "data": {
                    "organization": {
                        "id": "99",
                        "name": "Acme",
                        "users": [
                            {
                                "id": "1",
                                "name": "Dev",
                                "email": "dev@example.com",
                                "username": "dev",
                            }
                        ],
                    }
                }
            },
        ),
        httpx.Response(
            200,
            json={"data": {"organization": {"id": "99", "name": "Acme", "users": None}}},
        ),
    )

    async with PipefyClient(config, sleep=noop_sleep) as client:
        pipe = await client.get_pipe(301)
        phase = await client.get_phase(10)
        users = await client.get_organization_users(99)
        empty_users = await client.get_organization_users(99)

    assert pipe.id == "301"
    assert pipe.cards_count == 42
    assert pipe.phases[0].name == "Triagem"
    assert pipe.labels[0].name == "VIP"
    assert pipe.start_form_fields[0].required is True
    assert pipe.webhooks[0].id == "w1"

    assert phase.id == "10"
    assert phase.fields[0].options == ("Aprovado", "Reprovado")

    assert len(users) == 1
    assert users[0].username == "dev"
    assert "dev@example.com" not in repr(users[0])
    assert empty_users == ()
