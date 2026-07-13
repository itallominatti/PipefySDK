import pytest

from pipefysdk.queries.query_cards import GraphQLQueries


queries = GraphQLQueries()


def test_get_card_default_selection_returns_fields():
    query = queries.get_card(123)
    assert 'card(id: "123")' in query
    assert "fields" in query
    assert "value" in query


def test_get_card_custom_selection_only_requests_asked_fields():
    query = queries.get_card(123, selection=["id", "title"])
    assert "title" in query
    assert "id" in query
    # The heavy default field list must not be present when a slim
    # selection is requested (this is the "minimum tokens" guarantee).
    assert "value" not in query


def test_get_card_empty_selection_raises():
    with pytest.raises(ValueError):
        queries.get_card(1, selection=[])


def test_get_organization_members_first_page_has_no_cursor():
    query = queries.get_organization_members(99)
    assert "members(first: 50)" in query
    assert "pageInfo" in query
    assert "after" not in query


def test_get_organization_members_next_page_includes_cursor():
    query = queries.get_organization_members(99, after="CURSOR123")
    assert 'after: "CURSOR123"' in query
