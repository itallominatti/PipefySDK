from dataclasses import dataclass, field

from pipefysdk._http import validate_http_url

DEFAULT_BASE_URL = "https://api.pipefy.com/graphql"
DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_ATTEMPTS = 3


def normalize_token(raw: str, *, field_name: str = "token") -> str:
    """Strips whitespace and an optional leading `Bearer ` prefix from a Pipefy token."""
    cleaned = raw.strip()
    lower = cleaned.lower()
    if lower == "bearer" or lower.startswith("bearer "):
        cleaned = cleaned[6:].strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty")
    return cleaned


@dataclass(frozen=True, slots=True, kw_only=True)
class PipefyConfig:
    """Settings for the Pipefy GraphQL API client.

    This package never reads environment variables: the consuming application builds
    `PipefyConfig` from its own settings.
    """

    token: str = field(repr=False)
    base_url: str = DEFAULT_BASE_URL
    timeout: float = DEFAULT_TIMEOUT
    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    verify_ssl: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "token", normalize_token(self.token))

        cleaned_url = validate_http_url(self.base_url).rstrip("/")
        object.__setattr__(self, "base_url", cleaned_url)

        if self.timeout <= 0:
            raise ValueError("timeout must be positive")
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
