"""Modern async and sync Python SDK for the Pipefy GraphQL API.

    from pipefysdk import PipefyClient, PipefyConfig

    config = PipefyConfig(token="<personal-access-token>")
    async with PipefyClient(config) as pipefy:
        card = await pipefy.get_card(123456789)

Nothing here reads environment variables: the application builds `PipefyConfig`.
Logs go to the `pipefysdk` logger.
"""

import logging

from pipefysdk._client import PipefyClient
from pipefysdk._config import (
    DEFAULT_BASE_URL,
    DEFAULT_MAX_ATTEMPTS,
    DEFAULT_TIMEOUT,
    PipefyConfig,
)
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
    Label,
    PageInfo,
    Phase,
    PhaseHistory,
    PhaseSummary,
    Pipe,
    PipefyID,
    PipeReportExport,
    PipeReportExportState,
    PipeSummary,
    RelatedCard,
    TableRecord,
    TableRecordPage,
    TableSummary,
    User,
    Webhook,
)
from pipefysdk._sync_client import SyncPipefyClient
from pipefysdk._webhooks import (
    WebhookAction,
    WebhookCard,
    WebhookEvent,
    WebhookPhase,
    WebhookUser,
    parse_webhook_event,
)

logging.getLogger("pipefysdk").addHandler(logging.NullHandler())

__all__ = [
    "DEFAULT_BASE_URL",
    "DEFAULT_MAX_ATTEMPTS",
    "DEFAULT_TIMEOUT",
    "Attachment",
    "Card",
    "CardField",
    "CardPage",
    "CardRelation",
    "Comment",
    "EmailAttachmentInput",
    "FieldAttribute",
    "FieldDefinition",
    "FieldUpdateOperation",
    "FieldUserError",
    "FieldValueUpdate",
    "GraphQLErrorItem",
    "InboxEmail",
    "Label",
    "PageInfo",
    "Phase",
    "PhaseHistory",
    "PhaseSummary",
    "Pipe",
    "PipeReportExport",
    "PipeReportExportState",
    "PipeSummary",
    "PipefyAuthError",
    "PipefyClient",
    "PipefyConfig",
    "PipefyError",
    "PipefyGraphQLError",
    "PipefyID",
    "PipefyNotFoundError",
    "PipefyRateLimitError",
    "PipefyRejectedError",
    "PipefyTimeoutError",
    "PipefyUnavailableError",
    "PipefyUserErrorsError",
    "RelatedCard",
    "SyncPipefyClient",
    "TableRecord",
    "TableRecordPage",
    "TableSummary",
    "User",
    "Webhook",
    "WebhookAction",
    "WebhookCard",
    "WebhookEvent",
    "WebhookPhase",
    "WebhookUser",
    "parse_webhook_event",
]
