import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from reinf_service.db import Base
from reinf_service.models import Event, EventStatus
from reinf_service.preflight import parse_receipt_query_response, refresh_r1000_preflight
from reinf_service.reinf_client import ReinfHttpResponse
from reinf_service.services import create_batch_record

ACTIVE_R1000_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Reinf xmlns="http://www.reinf.esocial.gov.br/schemas/retornoRecibosChaveEvento/v1_05_01">
  <ideStatus><cdRetorno>1</cdRetorno><descRetorno>Evento encontrado</descRetorno></ideStatus>
  <retornoEventos>
    <evento id="ID1000">
      <nrRecibo>1-22-3333-4444-5555</nrRecibo>
      <situacaoEvento>1</situacaoEvento>
      <iniValid>2025-01</iniValid>
    </evento>
  </retornoEventos>
</Reinf>"""

RESTRICTED_R1000_XML_WITHOUT_STATUS = """<?xml version="1.0" encoding="UTF-8"?>
<Reinf xmlns="http://www.reinf.esocial.gov.br/schemas/retornoRecibosChaveEvento/v1_05_01">
  <ideStatus><cdRetorno>1</cdRetorno><descRetorno>Um ou mais eventos encontrados</descRetorno></ideStatus>
  <retornoEventos><evento><iniValid>2025-01</iniValid></evento></retornoEventos>
</Reinf>"""


class FakeClient:
    def query_receipt(self, endpoint_and_parameters: str) -> ReinfHttpResponse:
        assert endpoint_and_parameters == "R1000/1/12345678"
        return ReinfHttpResponse(200, ACTIVE_R1000_XML, {})


def test_parse_active_r1000_receipt_query():
    parsed = parse_receipt_query_response(ACTIVE_R1000_XML)
    assert parsed.response_code == "1"
    assert parsed.events[0].is_active_for("2026-08")
    assert parsed.events[0].receipt_number == "1-22-3333-4444-5555"


def test_parse_restricted_r1000_query_without_optional_status():
    parsed = parse_receipt_query_response(RESTRICTED_R1000_XML_WITHOUT_STATUS)
    assert parsed.response_code == "1"
    assert parsed.events[0].event_status is None
    assert parsed.events[0].is_active_for("2025-01")
    assert parsed.events[0].is_active_for("2026-08")
    assert not parsed.events[0].is_active_for("2024-12")


def test_refresh_preflight_persists_active_result():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        result = refresh_r1000_preflight(
            session, FakeClient(), 1, "12.345.678", "2026-08", 2
        )
        assert result.active is True
        assert result.status == "active"
        assert result.taxpayer_number == "12345678"


def test_batch_is_blocked_without_active_r1000_preflight():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        event = Event(
            taxpayer_number="12345678",
            event_type="R-4010",
            event_xml_id="ID1000000000000000000000000000000001",
            period="2026-08",
            environment=2,
            status=EventStatus.SIGNED.value,
            payload={"contributor": {"registration_type": 1}},
            unsigned_xml="<Reinf/>",
            signed_xml="<Reinf/>",
        )
        session.add(event)
        session.commit()
        with pytest.raises(ValueError, match="consulte o R-1000 ativo"):
            create_batch_record(session, [event.id])
