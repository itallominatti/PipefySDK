import json

from pipefysdk.mutations.mutation_cards import GraphQLMutations
from pipefysdk.models.models import FieldAttribute


mutations = GraphQLMutations()


def test_create_card_escapes_special_characters():
    fields = [FieldAttribute(field_id="name", field_value='John "The Boss" O\'Neil')]
    mutation = mutations.mutation_create_card(123, fields)

    # The value is JSON-escaped, so the inner quotes must be backslash-escaped
    # and must NOT appear raw (which would break the GraphQL document).
    assert json.dumps('John "The Boss" O\'Neil') in mutation
    assert 'field_id: "name"' in mutation
    assert "createCard" in mutation


def test_create_card_handles_newlines():
    fields = [FieldAttribute(field_id="desc", field_value="line1\nline2")]
    mutation = mutations.mutation_create_card(1, fields)
    # A raw newline inside the value would break the mutation; it must be escaped.
    assert "\\n" in mutation


def test_create_card_serializes_non_string_values():
    fields = [
        FieldAttribute(field_id="count", field_value=5),
        FieldAttribute(field_id="done", field_value=True),
        FieldAttribute(field_id="tags", field_value=["a", "b"]),
    ]
    mutation = mutations.mutation_create_card(1, fields)
    assert "field_value: 5" in mutation
    assert "field_value: true" in mutation
    assert 'field_value: ["a", "b"]' in mutation


def test_field_attribute_preserves_types():
    assert FieldAttribute(field_id="a", field_value=5).field_value == 5
    assert FieldAttribute(field_id="a", field_value=True).field_value is True
    assert FieldAttribute(field_id="a", field_value=["x"]).field_value == ["x"]


def test_update_card_assignee_escapes_ids():
    mutation = mutations.update_card_assignee(10, [111, 222])
    assert '"111"' in mutation
    assert '"222"' in mutation


def test_update_fields_values_single():
    mutation = mutations.mutation_update_card_field("card1", "field1", "value1")
    assert "updateFieldsValues" in mutation
    assert 'fieldId: "field1"' in mutation
    assert 'value: "value1"' in mutation


def test_update_fields_values_multiple():
    fields = [
        {"field_id": "f1", "new_value": "v1"},
        {"field_id": "f2", "new_value": "v2"},
    ]
    mutation = mutations.mutation_update_card_field("card1", fields=fields)
    assert 'fieldId: "f1"' in mutation
    assert 'fieldId: "f2"' in mutation


def test_delete_card_mutation():
    mutation = mutations.mutation_delete_card(42)
    assert "deleteCard" in mutation
    assert "42" in mutation
