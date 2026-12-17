import pytest

from pipefysdk import (
    EmailAttachmentInput,
    FieldAttribute,
    FieldUpdateOperation,
    FieldValueUpdate,
    PipefyAuthError,
    PipefyClient,
    PipefyConfig,
    PipefyError,
    PipefyGraphQLError,
    PipefyNotFoundError,
    PipefyTimeoutError,
    PipefyUnavailableError,
    WebhookAction,
    parse_webhook_event,
)
from pipefysdk.testing import (
    FakePipefyClient,
    FakePipefyHTTPClient,
    make_attachment,
    make_card,
    make_field,
    make_phase,
    make_pipe,
    make_table_record,
    make_user,
    make_webhook_payload,
    noop_sleep,
)


def test_factories_and_webhook_payload_builders() -> None:
    user = make_user("7", name="Ana")
    assert user.id == "7" and user.name == "Ana"

    field = make_field("cnpj", "12.345.678/0001-99", name="CNPJ")
    assert field.field_id == "cnpj" and field.name == "CNPJ"

    att = make_attachment(path="a/b.pdf", url="https://storage.pipefy.test/b.pdf")
    assert att.path == "a/b.pdf"

    phase = make_phase("201", name="Triagem")
    pipe = make_pipe("301", name="Credenciamento")
    card = make_card("1001", fields=[field], attachments=[att])
    rec = make_table_record("rec-1", fields=[field])
    assert phase.id == "201" and pipe.id == "301"
    assert card.field_value("cnpj") == "12.345.678/0001-99"
    assert rec.field_by_id("cnpj") is not None

    move_event = parse_webhook_event(
        make_webhook_payload(WebhookAction.CARD_MOVE, card_id="1001", to_phase_id="202")
    )
    assert move_event.action == WebhookAction.CARD_MOVE
    assert move_event.to_phase is not None and move_event.to_phase.id == "202"

    create_event = parse_webhook_event(
        make_webhook_payload(WebhookAction.CARD_CREATE, on_phase_id="201", on_phase_name="Início")
    )
    assert create_event.action == WebhookAction.CARD_CREATE
    assert create_event.on_phase is not None and create_event.on_phase.id == "201"

    field_event = parse_webhook_event(
        make_webhook_payload(
            WebhookAction.CARD_FIELD_UPDATE, field_id="status", new_value="APROVADO"
        )
    )
    assert field_event.field_id == "status" and field_event.new_value == "APROVADO"

    done_event = parse_webhook_event(make_webhook_payload(WebhookAction.CARD_DONE))
    assert done_event.action == WebhookAction.CARD_DONE


async def test_fake_pipefy_client_full_behavioral_card_lifecycle() -> None:
    """Simulates a complete end-to-end service workflow offline without touching production."""
    triagem = make_phase("201", name="Triagem")
    aprovado = make_phase("202", name="Aprovado")
    pipe = make_pipe("301", name="Credenciamento")
    att = make_attachment(url="https://storage.pipefy.test/contrato.pdf")

    async with FakePipefyClient(
        pipes=[pipe],
        phases=[triagem, aprovado],
        organization_users={"99": [make_user("1", name="Analista")]},
        files={"https://storage.pipefy.test/contrato.pdf": b"%PDF-1.7"},
        report_files={("301", "9001"): b"xlsx-bytes"},
        allowed_phase_transitions={"201": ["202"]},
    ) as client:
        created = await client.create_card(
            pipe_id="301",
            phase_id="201",
            title="Acme Ltda",
            fields=[
                FieldAttribute("cnpj", "12.345.678/0001-99"),
                FieldAttribute("tags", ["vip"]),
            ],
            assignee_ids=["1"],
        )
        assert created.current_phase is not None and created.current_phase.name == "Triagem"

        client.cards[created.id] = make_card(
            created.id,
            title=created.title or "",
            pipe_id="301",
            phase_id="201",
            phase_name="Triagem",
            fields=[
                make_field("cnpj", "12.345.678/0001-99", name="CNPJ"),
                make_field("tags", "vip", array_value=("vip",)),
            ],
            attachments=[att],
        )
        assert (await client.get_card(created.id, full=True)).id == created.id
        assert len(await client.get_card_fields(created.id)) == 2
        assert len(await client.get_card_attachments(created.id)) == 1
        assert (await client.get_card_with_child_relations(created.id)).id == created.id

        renamed = await client.update_card(created.id, title="Acme S.A.", assignee_ids=["1", "2"])
        assert renamed.title == "Acme S.A."
        await client.update_card(created.id, due_date="2026-12-31T00:00:00Z")

        await client.update_fields(
            created.id,
            [
                FieldValueUpdate("status", "OK"),
                FieldValueUpdate("tags", ["vip", "urgente"], operation=FieldUpdateOperation.ADD),
            ],
        )
        await client.update_field(
            created.id, "tags", ["vip"], operation=FieldUpdateOperation.REMOVE
        )
        await client.update_field(created.id, "lista", ["a", "b"])
        await client.update_field(created.id, "nova_tag", ["x"], operation=FieldUpdateOperation.ADD)
        await client.update_field(created.id, "vazia", ["y"], operation=FieldUpdateOperation.REMOVE)

        updated_card = await client.get_card(created.id)
        assert updated_card.field_value("status") == "OK"
        tags_field = updated_card.field_by_id("tags")
        assert tags_field is not None and tags_field.array_value == ("urgente",)

        with pytest.raises(PipefyGraphQLError):
            await client.move_card_to_phase(created.id, "999")

        moved = await client.move_card_to_phase(created.id, "202")
        assert moved.current_phase is not None and moved.current_phase.name == "Aprovado"

        comment = await client.create_comment(created.id, "Integrado com sucesso")
        assert comment.text == "Integrado com sucesso"

        second = await client.create_card(
            "301",
            fields=[FieldAttribute("cnpj", "12.345.678/0001-99")],
        )
        found = await client.find_all_cards("301", "cnpj", "12.345.678/0001-99", page_size=1)
        assert len(found) == 2
        assert len(await client.list_all_pipe_cards("301", page_size=1, max_pages=1)) == 1
        assert len(await client.list_all_phase_cards("202", page_size=1)) == 1

        assert (await client.get_pipe("301")).name == "Credenciamento"
        assert (await client.get_phase("202")).name == "Aprovado"
        assert len(await client.get_organization_users("99")) == 1

        hook1 = await client.create_webhook(
            "301",
            name="Hook 1",
            url="https://api.example.test/hook1",
            actions=[WebhookAction.CARD_CREATE],
        )
        hook2 = await client.create_webhook(
            "301",
            name="Hook 2",
            url="https://api.example.test/hook2",
            actions=[WebhookAction.CARD_MOVE],
            headers={"X-Key": "secret"},
        )
        assert len(await client.list_webhooks("301")) == 2
        assert await client.delete_webhook(hook2.id) is True
        assert await client.delete_webhook("missing") is False
        assert await client.delete_webhook(hook1.id) is True

        presigned = await client.create_presigned_url("99", "boleto.pdf")
        await client.upload_file(presigned, b"pdf-bytes", content_type="application/pdf")
        assert await client.download_file(presigned) == b"pdf-bytes"
        assert await client.download_file("https://storage.pipefy.test/contrato.pdf") == b"%PDF-1.7"

        export = await client.export_pipe_report("301", "9001", token="caller-tok")
        assert export.file_url is not None
        assert await client.download_file(export.file_url) == b"xlsx-bytes"

        draft = await client.create_inbox_email(
            created.id,
            "301",
            from_email="noreply@example.com",
            to=["cliente@acme.com"],
            subject="Contrato",
            attachments=[EmailAttachmentInput(presigned, "boleto.pdf")],
        )
        assert await client.send_inbox_email(draft.id) is True
        assert draft.id in client.sent_emails

        rec1 = await client.create_table_record(
            "tbl-1", [FieldAttribute("cod", "341")], title="Itaú"
        )
        rec2 = await client.create_table_record("tbl-1")
        assert (await client.get_table_record(rec1.id)).id == rec1.id
        await client.update_field(rec1.id, "cod", "001")
        assert (await client.get_table_record(rec1.id)).field_value("cod") == "001"
        assert len(await client.list_all_table_records("tbl-1", page_size=1)) == 2
        assert len(await client.list_all_table_records("tbl-1", page_size=1, max_pages=1)) == 1
        assert await client.delete_table_record(rec2.id) is True

        client.queue_execute_reply({"me": {"id": "1"}})
        assert await client.execute("{ me { id } }", {"x": 1}, retryable=True) == {
            "me": {"id": "1"}
        }

        assert await client.delete_card(second.id) is True
        assert second.id not in client.cards

    assert client.closed is True
    assert any(call.method == "move_card_to_phase" for call in client.calls)


async def test_fake_pipefy_client_errors_and_fault_injection() -> None:
    client = FakePipefyClient(cards=[make_card("1", phase_id="201")])

    with pytest.raises(ValueError, match="at least one attribute"):
        await client.update_card("1")
    with pytest.raises(ValueError, match="at least one FieldValueUpdate"):
        await client.update_fields("1", [])
    with pytest.raises(ValueError, match="comment text"):
        await client.create_comment("1", "   ")
    with pytest.raises(TypeError, match="not a string"):
        await client.create_webhook("301", name="h", url="https://a.test", actions="card.move")
    with pytest.raises(ValueError, match="at least one webhook action"):
        await client.create_webhook("301", name="h", url="https://a.test", actions=[])
    with pytest.raises(ValueError, match="file_name"):
        await client.create_presigned_url("99", "  ")
    with pytest.raises(TypeError, match="not a string"):
        await client.create_inbox_email("1", "301", from_email="a@b.com", to="c@d.com", subject="s")
    with pytest.raises(ValueError, match="at least one recipient"):
        await client.create_inbox_email("1", "301", from_email="a@b.com", to=[], subject="s")

    with pytest.raises(PipefyNotFoundError):
        await client.get_card("missing")
    with pytest.raises(PipefyNotFoundError):
        await client.update_field("missing", "f", "v")
    with pytest.raises(PipefyNotFoundError):
        await client.get_pipe("missing")
    with pytest.raises(PipefyNotFoundError):
        await client.get_phase("missing")
    with pytest.raises(PipefyNotFoundError):
        await client.get_organization_users("missing")
    with pytest.raises(PipefyNotFoundError):
        await client.download_file("https://storage.pipefy.test/missing.pdf")
    with pytest.raises(PipefyNotFoundError):
        await client.get_pipe_report_export("missing")
    with pytest.raises(PipefyNotFoundError):
        await client.send_inbox_email("missing")
    with pytest.raises(PipefyNotFoundError):
        await client.get_table_record("missing")
    with pytest.raises(PipefyNotFoundError):
        await client.delete_table_record("missing")
    with pytest.raises(PipefyError, match="No queued reply"):
        await client.execute("{ me { id } }")

    moved = await client.move_card_to_phase("1", "999")
    assert moved.current_phase is not None and moved.current_phase.id == "999"

    client.fail_next("get_card", PipefyTimeoutError("simulated timeout"))
    with pytest.raises(PipefyTimeoutError):
        await client.get_card("1")
    assert (await client.get_card("1")).id == "1"

    client.fail_with = PipefyAuthError("simulated 401", status=401)
    with pytest.raises(PipefyAuthError):
        await client.get_card("1")


async def test_fake_pipefy_http_client_integration_with_real_pipefy_client() -> None:
    """Integration/contract layer: exercises the REAL PipefyClient completely offline."""
    fake_http = FakePipefyHTTPClient()
    fake_http.reply_timeout()
    fake_http.reply_graphql_data(
        {
            "card": {
                "id": "1001",
                "title": "Integração Offline",
                "current_phase": {"id": "201", "name": "Triagem"},
                "fields": [{"field": {"id": "cnpj"}, "name": "CNPJ", "value": "123"}],
            }
        }
    )
    fake_http.reply_graphql_error(
        "Rate limit", code="USAGE_LIMIT_EXCEEDED", correlation_id="corr-1"
    )
    fake_http.reply_graphql_data(
        {"moveCardToPhase": {"card": {"id": "1001", "current_phase": {"id": "202", "name": "Fim"}}}}
    )
    fake_http.reply_graphql_error("Generic error")
    fake_http.reply_transport_error()
    fake_http.reply_transport_error()
    fake_http.reply_error(PipefyError("custom error"))
    fake_http.reply_bytes(b"hello-file")

    config = PipefyConfig(token="offline-token", max_attempts=2)
    try:
        async with PipefyClient(config, http_client=fake_http, sleep=noop_sleep) as pipefy:
            card = await pipefy.get_card("1001")
            assert card.field_value("cnpj") == "123"

            moved = await pipefy.move_card_to_phase("1001", "202")
            assert moved.current_phase is not None and moved.current_phase.id == "202"

            with pytest.raises(PipefyGraphQLError, match="Generic error"):
                await pipefy.execute("{ broken }")

            with pytest.raises(PipefyUnavailableError):
                await pipefy.get_card("1001")

            with pytest.raises(PipefyError, match="custom error"):
                await pipefy.execute("{ custom }")

            content = await pipefy.download_file("https://storage.pipefy.test/a.txt")
            assert content == b"hello-file"

            with pytest.raises(AssertionError, match="unexpected request"):
                await pipefy.execute("{ extra }")
    finally:
        await fake_http.close()

    assert len(fake_http.requests) == 10
