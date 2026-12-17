from pipefysdk._models import (
    _as_int,
    _as_str_tuple,
    parse_attachment,
    parse_card,
    parse_card_connection,
    parse_card_field,
    parse_card_relation,
    parse_comment,
    parse_field_definition,
    parse_label,
    parse_page_info,
    parse_phase,
    parse_phase_history,
    parse_phase_summary,
    parse_pipe,
    parse_pipe_summary,
    parse_table_record,
    parse_table_record_connection,
    parse_user,
    parse_webhook,
)


def test_defensive_model_parsers_on_invalid_or_missing_values() -> None:
    assert _as_int(True) is None
    assert _as_int("123") is None
    assert _as_str_tuple("not-a-list") == ()
    assert parse_page_info("bad").has_next_page is False
    assert parse_user("bad") is None
    assert parse_user({"name": "no-id"}) is None
    assert parse_label("bad") is None
    assert parse_field_definition("bad") is None
    assert parse_card_field("bad") is None
    assert parse_attachment("bad") is None
    assert parse_comment("bad") is None
    assert parse_phase_summary("bad") is None
    assert parse_pipe_summary("bad") is None
    assert parse_webhook("bad") is None
    assert parse_card_relation("bad") is None
    assert parse_phase_history("bad") is None

    minimal_phase = parse_phase({"id": "1", "fields": None})
    assert minimal_phase.fields == ()

    minimal_pipe = parse_pipe(
        {"id": "2", "phases": None, "labels": None, "start_form_fields": None, "webhooks": None}
    )
    assert minimal_pipe.phases == ()
    assert minimal_pipe.webhooks == ()

    minimal_rel = parse_card_relation(
        {"id": "r", "name": None, "cards": [{"id": "1", "fields": None}]}
    )
    assert minimal_rel is not None and minimal_rel.cards[0].fields == ()

    minimal_card = parse_card(
        {
            "id": "3",
            "created_at": "2026-11-30T00:00:00Z",
            "child_relations": [{"id": "r1", "name": None, "cards": None}],
        }
    )
    assert minimal_card.created_at == "2026-11-30T00:00:00Z"
    assert minimal_card.relation_by_name("anything") is None

    minimal_record = parse_table_record({"id": "t1", "table": None, "record_fields": None})
    assert minimal_record.table is None
    assert minimal_record.fields == ()
    assert parse_card_connection("bad").cards == ()
    assert parse_table_record_connection("bad").records == ()
    assert parse_card_connection({"edges": None}).cards == ()
    assert parse_table_record_connection({"edges": None}).records == ()
