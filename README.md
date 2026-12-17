# PipefySDK

Modern, fully typed **async and sync** Python SDK for the official [Pipefy GraphQL API](https://developers.pipefy.com/graphql), powered by `httpx` and accompanied by an offline testing toolkit (`pipefysdk.testing` and `pipefysdk.testing_sync`).

## Features

- **Async & Sync clients** (`PipefyClient` and `SyncPipefyClient`) with identical APIs, connection pooling, and context manager support
- **Typed immutable models** (`Card`, `CardField`, `Pipe`, `Phase`, `User`, `Webhook`, `TableRecord`, `PipeReportExport`, `InboxEmail`, `Attachment`, `Comment`, `Label`, ...)
- **GraphQL variables everywhere** — eliminates string interpolation and GraphQL injection bugs
- **Smart retries & rate-limit handling** — respects `Retry-After` on HTTP `429` / GraphQL `USAGE_LIMIT_EXCEEDED`, retries transient 5xx/network errors only on read queries
- **Complete Pipefy coverage**:
  - Cards (lightweight field/attachment queries, full card details, create, update metadata, batch update fields via `updateFieldsValues`, move phase, delete, comments, child relations)
  - Cursor pagination (`find_cards`/`find_all_cards`, `list_pipe_cards`/`list_all_pipe_cards`, `list_phase_cards`/`list_all_phase_cards`)
  - Pipes, Phases & Organization users
  - Webhooks (list, create, delete, and inbound `parse_webhook_event`)
  - Pre-signed S3 file uploads (`create_presigned_url` + `upload_file`) and safe file downloads (`download_file`, never leaking the `Authorization` header)
  - Asynchronous Pipe report exports (`start_pipe_report_export`, `get_pipe_report_export`, `export_pipe_report`)
  - Shared Inbox emails (`create_inbox_email`, `send_inbox_email`)
  - Database Tables (`get_table_record`, `list_table_records`, `list_all_table_records`, `create_table_record`, `delete_table_record`)
  - Escape hatch `execute(...)` for custom GraphQL queries and mutations
- **Offline testing kit** (`pipefysdk.testing` / `pipefysdk.testing_sync`) with `FakePipefyClient`, `FakePipefyHTTPClient`, and model factories (`make_card`, `make_field`, `make_webhook_payload`, ...)
- **Zero private dependencies** — only `httpx`, Python 3.12+, PEP 561 typed (`py.typed`), 100% branch coverage

## Installation

```bash
pip install pipefysdk
```

or with `uv`:

```bash
uv add pipefysdk
```

## Quick Start

### Async Client

```python
import asyncio
from pipefysdk import FieldAttribute, FieldValueUpdate, PipefyClient, PipefyConfig


async def main() -> None:
    config = PipefyConfig(token="<your-pipefy-token>")

    async with PipefyClient(config) as pipefy:
        card = await pipefy.get_card(123456789)
        print(card.title, card.field_value("status"))

        await pipefy.update_fields(
            card.id,
            [FieldValueUpdate(field_id="status", value="Approved")],
        )
        await pipefy.move_card_to_phase(card.id, destination_phase_id=987654321)

        created = await pipefy.create_card(
            pipe_id=301000111,
            title="New Request",
            fields=[FieldAttribute(field_id="customer_name", field_value="Acme Corp")],
        )
        print("Created:", created.id, created.url)


asyncio.run(main())
```

### Sync Client

```python
from pipefysdk import PipefyConfig, SyncPipefyClient

config = PipefyConfig(token="<your-pipefy-token>")

with SyncPipefyClient(config) as pipefy:
    card = pipefy.get_card(123456789)
    print(card.title, card.current_phase)
```

### Configuration (`PipefyConfig`)

| Field | Default | Description |
| --- | --- | --- |
| `token` | required | Pipefy Personal Access Token or Service Account token (`Bearer ` prefix is stripped automatically; hidden from `repr`). |
| `base_url` | `https://api.pipefy.com/graphql` | Pipefy GraphQL API endpoint URL. |
| `timeout` | `30.0` | Timeout in seconds (Pipefy enforces a 33 s server execution limit). |
| `max_attempts` | `3` | Total attempts on rate limits (`429` / `USAGE_LIMIT_EXCEEDED`) and transient read errors. |
| `verify_ssl` | `True` | Verify TLS certificates. |

## Webhooks

```python
from pipefysdk import WebhookAction, parse_webhook_event


def handle_webhook(payload: dict) -> None:
    event = parse_webhook_event(payload)
    if event.action == WebhookAction.CARD_MOVE and event.card and event.to_phase:
        print(f"Card {event.card.id} moved to {event.to_phase.name}")
```

## Testing Without Calling Pipefy

Use `pipefysdk.testing` (or `pipefysdk.testing_sync` for synchronous code):

```python
from pipefysdk.testing import FakePipefyClient, make_card, make_field


async def test_workflow() -> None:
    pipefy = FakePipefyClient(
        cards=[
            make_card(
                id="1001",
                phase_id="201",
                fields=[make_field("status", "Pending", name="Status")],
            )
        ],
        allowed_phase_transitions={"201": ["202"]},
    )

    await pipefy.update_field("1001", "status", "Approved")
    moved = await pipefy.move_card_to_phase("1001", "202")
    assert moved.current_phase is not None and moved.current_phase.id == "202"
```

## Error Hierarchy

```text
PipefyError
├── PipefyRejectedError (HTTP 4xx)
│   └── PipefyAuthError (HTTP 401/403 or GraphQL UNAUTHORIZED)
├── PipefyUnavailableError (network, timeout, HTTP 429, HTTP 5xx)
│   ├── PipefyRateLimitError (HTTP 429 or GraphQL USAGE_LIMIT_EXCEEDED)
│   └── PipefyTimeoutError (request timeout or report export polling timeout)
├── PipefyGraphQLError (GraphQL errors[])
├── PipefyUserErrorsError (mutation userErrors[])
└── PipefyNotFoundError (missing resource or GraphQL RESOURCE_NOT_FOUND)
```

## Migrating from 0.x to 1.0.0

`pipefysdk` `1.0.0` is a ground-up redesign:
- Replace `PipefySDK(token=..., url=...)` with `SyncPipefyClient(PipefyConfig(token=...))`
- Replace `AsyncPipefySDK(token=..., url=...)` with `PipefyClient(PipefyConfig(token=...))`
- Methods now return strongly typed frozen dataclasses instead of raw `dict`s and raise typed `PipefyError` subclasses.

## Development

```bash
uv sync --dev
uv run python scripts/unasync.py --check
uv run ruff check src tests scripts
uv run pyright
uv run pytest --cov
uv build
```

## License

MIT License — see [LICENSE](LICENSE).
