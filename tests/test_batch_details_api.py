from io import BytesIO
from uuid import uuid4

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from reinf_service.db import Base, get_session
from reinf_service.main import app
from reinf_service.models import Batch, BatchEvent, Event, Receipt


def test_local_batch_details_expose_receipt_and_both_xml_documents():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    event_id = uuid4()
    batch_id = uuid4()
    with Session(engine) as session:
        event = Event(
            id=event_id, taxpayer_number="12345678", event_type="R-4010",
            event_xml_id="ID1123456780000002026080712304500001", period="2026-08",
            environment=2, status="accepted", payload={}, unsigned_xml="<Reinf/>",
            signed_xml="<Reinf><Signature/></Reinf>",
        )
        batch = Batch(
            id=batch_id, taxpayer_number="12345678", environment=2,
            status="processed", protocol="2.202608.00000001",
            request_xml="<envioLoteEventos/>", response_xml="<retornoLoteEventos/>",
        )
        session.add_all([event, batch])
        session.flush()
        session.add(BatchEvent(batch_id=batch_id, event_id=event_id, position=1))
        session.add(Receipt(
            event_id=event_id, receipt_number="12345-04-4010-2608-12345",
            event_xml_id=event.event_xml_id, status="active",
            received_at=None, response_xml="<retornoLoteEventos/>",
        ))
        session.commit()

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    try:
        with TestClient(app) as client:
            overview = client.get("/api/v1/batches")
            exported = client.get("/api/v1/exports/batches.xlsx?event_type=R-4010&period=2026-08&receipt=with")
            detail = client.get(f"/api/v1/batches/{batch_id}/details")
            request_xml = client.get(f"/api/v1/batches/{batch_id}/xml?kind=request")
            response_xml = client.get(f"/api/v1/batches/{batch_id}/xml?kind=response&download=true")
        assert overview.status_code == 200
        assert exported.status_code == 200
        assert exported.content.startswith(b"PK")
        assert "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" in exported.headers["content-type"]
        workbook = load_workbook(BytesIO(exported.content), read_only=True, data_only=True)
        sheet = workbook["Lotes e recibos"]
        assert sheet["A5"].value == "Lote"
        assert sheet["C5"].value == "Tipo do evento"
        assert sheet["J5"].value == "Recibo"
        assert sheet["A6"].value == str(batch_id)[:8]
        assert sheet["C6"].value == "R-4010"
        assert sheet["J6"].value == "12345-04-4010-2608-12345"
        listed = overview.json()[0]
        assert listed["events"][0]["event_type"] == "R-4010"
        assert listed["events"][0]["period"] == "2026-08"
        assert listed["events"][0]["receipt_number"] == "12345-04-4010-2608-12345"
        assert detail.status_code == 200
        body = detail.json()
        assert body["protocol"] == "2.202608.00000001"
        assert body["request_xml_available"] is True
        assert body["response_xml_available"] is True
        assert body["events"][0]["status"] == "accepted"
        assert body["events"][0]["receipts"][0]["receipt_number"] == "12345-04-4010-2608-12345"
        assert body["events"][0]["receipts"][0]["received_at"] is not None
        assert request_xml.text == "<envioLoteEventos/>"
        assert response_xml.text == "<retornoLoteEventos/>"
        assert response_xml.headers["content-disposition"].startswith("attachment;")
    finally:
        app.dependency_overrides.clear()


def test_batch_details_reject_non_local_clients():
    from fastapi import HTTPException
    from starlette.requests import Request

    from reinf_service.main import require_local_request

    request = Request({"type": "http", "client": ("203.0.113.25", 50000)})
    try:
        require_local_request(request)
    except HTTPException as exc:
        assert exc.status_code == 403
    else:
        raise AssertionError("a remote client must not access fiscal XML details")
