from datetime import UTC, datetime

from reinf_service.event_id import generate_event_xml_id


def test_event_id_has_required_format_and_length():
    event_id = generate_event_xml_id(
        1,
        "12345678000199",
        datetime(2026, 8, 7, 12, 30, 45, tzinfo=UTC),
        1,
    )
    assert event_id == "ID1123456780001992026080712304500001"
    assert len(event_id) == 36


def test_cpf_is_padded_to_fourteen_positions():
    event_id = generate_event_xml_id(
        2,
        "12345678901",
        datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        42,
    )
    assert event_id.startswith("ID212345678901000")
    assert event_id.endswith("00042")
