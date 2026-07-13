import pytest

from pipefysdk.queries.query_cards import GraphQLQueries
from pipefysdk.mutations.mutation_cards import GraphQLMutations
from pipefysdk.services.card_service import CardService
from pipefysdk.errors.search_field_pipefy_error import SearchFieldPipefyError
from pipefysdk.errors.card_create_pipefy_error import CardCreatePipefyError
from pipefysdk.models.models import FieldAttribute


class FakeRequester:
    """Records the query it receives and returns a canned response."""

    def __init__(self, response):
        self.response = response
        self.last_query = None

    def __call__(self, query):
        self.last_query = query
        return self.response


def make_service(response):
    requester = FakeRequester(response)
    service = CardService(requester, GraphQLQueries(), GraphQLMutations())
    return service, requester


FIELDS_RESPONSE = {
    "data": {
        "card": {
            "fields": [
                {"field": {"id": "email"}, "name": "Email", "value": "a@b.com"},
                {"field": {"id": "age"}, "name": "Age", "value": "30"},
            ]
        }
    }
}


def test_search_value_in_field_found():
    service, _ = make_service(FIELDS_RESPONSE)
    assert service.search_value_in_field(1, "email") == "a@b.com"


def test_search_value_in_field_missing_returns_none():
    service, _ = make_service(FIELDS_RESPONSE)
    assert service.search_value_in_field(1, "nonexistent") is None


def test_search_multiple_values():
    service, _ = make_service(FIELDS_RESPONSE)
    result = service.search_multiple_values_in_fields(1, ["email", "age", "missing"])
    assert result == {"email": "a@b.com", "age": "30", "missing": None}


def test_search_value_raises_on_api_error():
    service, _ = make_service({"errors": [{"message": "boom"}]})
    with pytest.raises(SearchFieldPipefyError):
        service.search_value_in_field(1, "email")


def test_get_card_info_passes_selection_to_query():
    service, requester = make_service({"data": {"card": {"title": "Hi"}}})
    service.get_card_info(5, selection=["id", "title"])
    assert "title" in requester.last_query
    assert "value" not in requester.last_query


def test_get_card_info_raises_on_error():
    service, _ = make_service({"errors": [{"message": "no access"}]})
    with pytest.raises(SearchFieldPipefyError):
        service.get_card_info(5)


def test_create_card_raises_on_error():
    service, _ = make_service({"errors": [{"message": "bad field"}]})
    with pytest.raises(CardCreatePipefyError):
        service.create_card(1, [FieldAttribute(field_id="f", field_value="v")])


def test_set_assignee_returns_card():
    response = {"data": {"updateCard": {"card": {"id": "12345", "title": "Card"}}}}
    service, _ = make_service(response)
    result = service.set_assignee_in_card(12345, [111, 222])
    assert result == {"id": "12345", "title": "Card"}
