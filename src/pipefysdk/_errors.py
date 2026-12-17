from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class GraphQLErrorItem:
    """Single entry from Pipefy's GraphQL `errors` array."""

    message: str
    code: str | None = None
    correlation_id: str | None = None
    path: tuple[str | int, ...] = ()
    extensions: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class FieldUserError:
    """Single validation entry from a mutation's `userErrors` array (e.g. `updateFieldsValues`)."""

    field: str | None
    message: str


class PipefyError(Exception):
    """Base for every error raised by this package.

    Raised directly when Pipefy answers with an unexpected payload or non-network HTTP error.
    """


class PipefyRejectedError(PipefyError):
    """Pipefy answered and refused the request, usually with an HTTP 4xx."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        body: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.body = body


class PipefyAuthError(PipefyRejectedError):
    """Pipefy refused the token (HTTP 401/403 or GraphQL `UNAUTHORIZED`)."""


class PipefyUnavailableError(PipefyError):
    """No usable answer: network failure, timeout, rate limit (429) or HTTP 5xx."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        body: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.body = body


class PipefyRateLimitError(PipefyUnavailableError):
    """Pipefy throttled the request (HTTP 429 or GraphQL `USAGE_LIMIT_EXCEEDED`)."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        body: str | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message, status=status, body=body)
        self.retry_after = retry_after


class PipefyTimeoutError(PipefyUnavailableError):
    """Pipefy did not answer in time, or a report export polling operation timed out."""


class PipefyGraphQLError(PipefyError):
    """Pipefy returned one or more GraphQL errors inside the `errors` payload."""

    def __init__(self, message: str, *, errors: tuple[GraphQLErrorItem, ...]) -> None:
        super().__init__(message)
        self.errors = errors

    @property
    def codes(self) -> tuple[str, ...]:
        """Error codes extracted from `extensions.code`."""
        return tuple(item.code for item in self.errors if item.code is not None)

    @property
    def correlation_ids(self) -> tuple[str, ...]:
        """Pipefy correlation IDs extracted from `extensions.correlation_id`."""
        return tuple(item.correlation_id for item in self.errors if item.correlation_id is not None)


class PipefyUserErrorsError(PipefyError):
    """A Pipefy mutation succeeded at the GraphQL layer but reported field validation `userErrors`."""

    def __init__(self, message: str, *, user_errors: tuple[FieldUserError, ...]) -> None:
        super().__init__(message)
        self.user_errors = user_errors


class PipefyNotFoundError(PipefyError):
    """Requested resource does not exist or is not accessible with the given token."""

    def __init__(
        self,
        message: str,
        *,
        resource: str | None = None,
        resource_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.resource = resource
        self.resource_id = resource_id
