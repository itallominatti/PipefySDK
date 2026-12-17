import json

import httpx
import pytest

from pipefysdk import (
    EmailAttachmentInput,
    FieldAttribute,
    PipefyClient,
    PipefyConfig,
    PipefyError,
    PipefyNotFoundError,
    PipefyRateLimitError,
    PipefyRejectedError,
    PipefyTimeoutError,
    PipefyUnavailableError,
)
from tests.conftest import FakeServer, noop_sleep


async def test_presigned_url_upload_and_download_never_leak_token(
    server: FakeServer, config: PipefyConfig
) -> None:
    presigned = "https://s3.amazonaws.com/pipefy-bucket/doc.pdf?sig=abc"
    server.reply(
        httpx.Response(200, json={"data": {"createPresignedUrl": {"url": presigned}}}),
        httpx.Response(200),
        httpx.Response(200, content=b"%PDF-1.7"),
    )

    async with PipefyClient(config, sleep=noop_sleep) as client:
        url = await client.create_presigned_url(99, "doc.pdf")
        await client.upload_file(url, b"%PDF-1.7", content_type="application/pdf")
        downloaded = await client.download_file("https://storage.pipefy.com/doc.pdf")

    assert url == presigned
    assert downloaded == b"%PDF-1.7"
    upload_req = server.requests[1]
    assert upload_req.method == "PUT"
    assert "authorization" not in upload_req.headers
    assert upload_req.headers["content-type"] == "application/pdf"

    download_req = server.requests[2]
    assert download_req.method == "GET"
    assert "authorization" not in download_req.headers


async def test_presigned_upload_and_download_error_cases(
    server: FakeServer, config: PipefyConfig
) -> None:
    server.reply(
        httpx.Response(200, json={"data": {"createPresignedUrl": {"url": ""}}}),
        httpx.Response(503, text="s3 down"),
        httpx.Response(403, text="expired signature"),
        httpx.ReadTimeout("timeout"),
        httpx.Response(429, text="slow", headers={"Retry-After": "0.1"}),
        httpx.Response(502, text="bad gateway"),
        httpx.Response(429, text="slow"),
        httpx.Response(429, text="slow"),
        httpx.Response(429, text="slow"),
        httpx.Response(500, text="err"),
        httpx.Response(500, text="err"),
        httpx.Response(500, text="err"),
        httpx.ReadTimeout("timeout"),
        httpx.ReadTimeout("timeout"),
        httpx.ReadTimeout("timeout"),
        httpx.Response(404, text="not found"),
    )

    async with PipefyClient(config, sleep=noop_sleep) as client:
        with pytest.raises(ValueError, match="file_name"):
            await client.create_presigned_url(99, "   ")
        with pytest.raises(PipefyError, match="missing url"):
            await client.create_presigned_url(99, "a.pdf")

        with pytest.raises(ValueError, match="http\\(s\\)"):
            await client.upload_file("file:///etc/passwd", b"x")
        with pytest.raises(PipefyUnavailableError):
            await client.upload_file("https://s3.example.com/u", b"x")
        with pytest.raises(PipefyRejectedError):
            await client.upload_file("https://s3.example.com/u", b"x")

        with pytest.raises(PipefyUnavailableError):
            await client.download_file("https://cdn.example.com/a")

        with pytest.raises(PipefyRateLimitError):
            await client.download_file("https://cdn.example.com/b")

        with pytest.raises(PipefyUnavailableError):
            await client.download_file("https://cdn.example.com/c")

        with pytest.raises(PipefyTimeoutError):
            await client.download_file("https://cdn.example.com/d")

        with pytest.raises(PipefyRejectedError) as exc_info:
            await client.download_file("https://cdn.example.com/e")
        assert exc_info.value.status == 404


async def test_pipe_report_export_polling_success_and_failures(
    server: FakeServer, config: PipefyConfig
) -> None:
    sleeps: list[float] = []

    async def record_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    server.reply(
        httpx.Response(
            200,
            json={"data": {"exportPipeReport": {"pipeReportExport": {"id": "exp-1"}}}},
        ),
        httpx.Response(
            200,
            json={
                "data": {
                    "pipeReportExport": {
                        "id": "exp-1",
                        "state": "processing",
                        "fileURL": None,
                        "startedAt": "2026-11-30T10:00:00Z",
                        "requestedBy": {"id": "1", "name": "Ana"},
                    }
                }
            },
        ),
        httpx.Response(
            200,
            json={
                "data": {
                    "pipeReportExport": {
                        "id": "exp-1",
                        "state": "done",
                        "fileURL": "https://cdn.pipefy.com/report.xlsx",
                        "startedAt": "2026-11-30T10:00:00Z",
                        "requestedBy": {"id": "1", "name": "Ana"},
                    }
                }
            },
        ),
    )

    async with PipefyClient(config, sleep=record_sleep) as client:
        result = await client.export_pipe_report(
            301,
            9001,
            initial_delay=2.0,
            poll_interval=3.0,
            max_attempts=5,
            token="caller-token",
        )

    assert result.id == "exp-1"
    assert result.file_url == "https://cdn.pipefy.com/report.xlsx"
    assert result.requested_by is not None and result.requested_by.id == "1"
    assert sleeps == [2.0, 3.0]
    assert server.requests[0].headers["authorization"] == "Bearer caller-token"


async def test_pipe_report_export_edge_cases(server: FakeServer, config: PipefyConfig) -> None:
    server.reply(
        httpx.Response(
            200, json={"data": {"exportPipeReport": {"pipeReportExport": {"id": "e1"}}}}
        ),
        httpx.Response(
            200, json={"data": {"pipeReportExport": {"id": "e1", "state": "done", "fileURL": None}}}
        ),
        httpx.Response(
            200, json={"data": {"exportPipeReport": {"pipeReportExport": {"id": "e2"}}}}
        ),
        httpx.Response(200, json={"data": {"pipeReportExport": {"id": "e2", "state": "failed"}}}),
        httpx.Response(
            200, json={"data": {"exportPipeReport": {"pipeReportExport": {"id": "e3"}}}}
        ),
        httpx.Response(
            200, json={"data": {"pipeReportExport": {"id": "e3", "state": "processing"}}}
        ),
        httpx.Response(
            200, json={"data": {"pipeReportExport": {"id": "e3", "state": "processing"}}}
        ),
        httpx.Response(200, json={"data": {"pipeReportExport": None}}),
    )

    async with PipefyClient(config, sleep=noop_sleep) as client:
        with pytest.raises(ValueError, match="initial_delay"):
            await client.export_pipe_report(1, 2, initial_delay=-1)
        with pytest.raises(ValueError, match="poll_interval"):
            await client.export_pipe_report(1, 2, poll_interval=-1)
        with pytest.raises(ValueError, match="max_attempts"):
            await client.export_pipe_report(1, 2, max_attempts=0)

        with pytest.raises(PipefyError, match="without a fileURL"):
            await client.export_pipe_report(1, 2, initial_delay=0, poll_interval=0, max_attempts=1)

        with pytest.raises(PipefyError, match="failed in Pipefy"):
            await client.export_pipe_report(1, 2, initial_delay=0, poll_interval=0, max_attempts=1)

        with pytest.raises(PipefyTimeoutError, match="did not finish"):
            await client.export_pipe_report(1, 2, initial_delay=0, poll_interval=0, max_attempts=2)

        with pytest.raises(PipefyNotFoundError):
            await client.get_pipe_report_export("missing")


async def test_inbox_emails_create_and_send(server: FakeServer, config: PipefyConfig) -> None:
    server.reply(
        httpx.Response(
            200,
            json={"data": {"createInboxEmail": {"inbox_email": {"id": "em-1", "state": "0"}}}},
        ),
        httpx.Response(200, json={"data": {"sendInboxEmail": {"success": True}}}),
        httpx.Response(
            200,
            json={"data": {"createInboxEmail": {"inbox_email": {"id": "em-2", "state": "0"}}}},
        ),
    )

    async with PipefyClient(config, sleep=noop_sleep) as client:
        email = await client.create_inbox_email(
            card_id=100,
            repo_id=301,
            from_email="noreply@example.com",
            to=["cliente@acme.com"],
            subject="Fatura",
            text="Texto",
            html="<p>Texto</p>",
            cc=["cc@acme.com"],
            bcc=["bcc@acme.com"],
            from_name="Acme",
            attachments=[
                EmailAttachmentInput(file_url="https://s3/file.pdf", file_name="file.pdf")
            ],
        )
        sent = await client.send_inbox_email(email.id)
        minimal = await client.create_inbox_email(
            card_id=100,
            repo_id=301,
            from_email="noreply@example.com",
            to=["cliente@acme.com"],
            subject="Simples",
        )

        with pytest.raises(TypeError, match="not a string"):
            await client.create_inbox_email(
                100,
                301,
                from_email="a@b.com",
                to="c@d.com",
                subject="Err",
            )
        with pytest.raises(ValueError, match="at least one recipient"):
            await client.create_inbox_email(
                100,
                301,
                from_email="a@b.com",
                to=["  "],
                subject="Err",
            )

    assert email.id == "em-1" and email.state == "0"
    assert sent is True
    assert minimal.id == "em-2"
    sent_input = json.loads(server.requests[0].content)["variables"]["input"]
    assert sent_input["emailAttachments"] == [
        {"fileUrl": "https://s3/file.pdf", "fileName": "file.pdf"}
    ]


async def test_table_records_crud_and_pagination(server: FakeServer, config: PipefyConfig) -> None:
    server.reply(
        httpx.Response(
            200,
            json={
                "data": {
                    "table_record": {
                        "id": "rec-1",
                        "title": "Banco 341",
                        "done": False,
                        "created_at": "2026-11-30T10:00:00Z",
                        "updated_at": "2026-11-30T10:00:00Z",
                        "table": {"id": "tbl-1", "name": "Bancos"},
                        "record_fields": [
                            {"field": {"id": "codigo"}, "name": "Código", "value": "341"}
                        ],
                    }
                }
            },
        ),
        httpx.Response(
            200,
            json={
                "data": {
                    "table_records": {
                        "pageInfo": {"hasNextPage": True, "endCursor": "c1"},
                        "edges": [
                            {"node": {"id": "rec-1", "title": "A"}},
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
                    "table_records": {
                        "pageInfo": {"hasNextPage": False, "endCursor": None},
                        "edges": [{"node": {"id": "rec-2", "title": "B"}}],
                    }
                }
            },
        ),
        httpx.Response(
            200,
            json={
                "data": {
                    "table_records": {
                        "pageInfo": {"hasNextPage": True, "endCursor": "c2"},
                        "edges": [{"node": {"id": "rec-3", "title": "C"}}],
                    }
                }
            },
        ),
        httpx.Response(200, json={"data": {"table_records": None}}),
        httpx.Response(
            200,
            json={"data": {"createTableRecord": {"table_record": {"id": "rec-9", "title": "New"}}}},
        ),
        httpx.Response(
            200,
            json={"data": {"createTableRecord": {"table_record": {"id": "rec-10"}}}},
        ),
        httpx.Response(200, json={"data": {"deleteTableRecord": {"success": True}}}),
    )

    async with PipefyClient(config, sleep=noop_sleep) as client:
        rec = await client.get_table_record("rec-1")
        all_recs = await client.list_all_table_records("tbl-1", page_size=10)
        capped = await client.list_all_table_records("tbl-1", max_pages=1)
        empty_page = await client.list_table_records("tbl-1")
        created = await client.create_table_record(
            "tbl-1",
            fields=[FieldAttribute("codigo", "001")],
            title="New",
        )
        created_no_title = await client.create_table_record("tbl-1")
        deleted = await client.delete_table_record("rec-9")

    assert rec.table is not None and rec.table.name == "Bancos"
    assert rec.field_by_id("codigo") is not None
    assert rec.field_by_name("código") is not None
    assert [r.id for r in all_recs] == ["rec-1", "rec-2"]
    assert [r.id for r in capped] == ["rec-3"]
    assert empty_page.records == ()
    assert created.id == "rec-9"
    assert created_no_title.id == "rec-10"
    assert deleted is True
