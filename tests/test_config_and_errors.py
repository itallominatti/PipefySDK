from typing import Any

import pytest

from pipefysdk import (
    DEFAULT_BASE_URL,
    FieldUserError,
    GraphQLErrorItem,
    PipefyAuthError,
    PipefyConfig,
    PipefyError,
    PipefyGraphQLError,
    PipefyNotFoundError,
    PipefyRateLimitError,
    PipefyRejectedError,
    PipefyTimeoutError,
    PipefyUnavailableError,
    PipefyUserErrorsError,
)


def test_config_defaults_and_token_normalization() -> None:
    cfg = PipefyConfig(token="  Bearer my-secret-token  ")
    assert cfg.token == "my-secret-token"
    assert cfg.base_url == DEFAULT_BASE_URL
    assert cfg.timeout == 30.0
    assert cfg.max_attempts == 3
    assert cfg.verify_ssl is True
    assert "my-secret-token" not in repr(cfg)


def test_config_strips_trailing_slash() -> None:
    cfg = PipefyConfig(token="tok", base_url="https://api.pipefy.com/graphql/")
    assert cfg.base_url == "https://api.pipefy.com/graphql"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"token": ""},
        {"token": "   "},
        {"token": "Bearer   "},
        {"token": "tok", "base_url": "ftp://api.pipefy.com/graphql"},
        {"token": "tok", "base_url": "/relative"},
        {"token": "tok", "timeout": 0},
        {"token": "tok", "timeout": -1.5},
        {"token": "tok", "max_attempts": 0},
    ],
)
def test_config_validation_errors(kwargs: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        PipefyConfig(**kwargs)


def test_error_hierarchy_and_properties() -> None:
    assert issubclass(PipefyAuthError, PipefyRejectedError)
    assert issubclass(PipefyRejectedError, PipefyError)
    assert issubclass(PipefyRateLimitError, PipefyUnavailableError)
    assert issubclass(PipefyTimeoutError, PipefyUnavailableError)
    assert issubclass(PipefyUnavailableError, PipefyError)

    gql_err = PipefyGraphQLError(
        "boom",
        errors=(
            GraphQLErrorItem(message="err1", code="INVALID_INPUT", correlation_id="cid-1"),
            GraphQLErrorItem(message="err2"),
        ),
    )
    assert gql_err.codes == ("INVALID_INPUT",)
    assert gql_err.correlation_ids == ("cid-1",)

    rate_err = PipefyRateLimitError("slow down", status=429, body="limit", retry_after=1.5)
    assert rate_err.status == 429
    assert rate_err.body == "limit"
    assert rate_err.retry_after == 1.5

    not_found = PipefyNotFoundError("missing", resource="card", resource_id="42")
    assert not_found.resource == "card"
    assert not_found.resource_id == "42"

    user_err = PipefyUserErrorsError(
        "bad field",
        user_errors=(FieldUserError(field="cnpj", message="invalid"),),
    )
    assert user_err.user_errors[0].field == "cnpj"
