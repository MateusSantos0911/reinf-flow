from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from reinf_service.db import Base, get_session
from reinf_service.main import app
from reinf_service.models import Event, EventHistory, Receipt
from reinf_service.r1000 import R1000Request
from reinf_service.services import create_batch_record, create_event

from .test_r1000 import certificate, payload

R4010 = {
    "external_id": "marks-4010",
    "identity": {"environment": 2, "period": "2026-08"},
    "contributor": {"registration_type": 1, "registration_number": "12345678"},
    "establishment": {"registration_type": 1, "registration_number": "12345678000199"},
    "beneficiary_cpf": "12345678901",
    "payments": [{"nature_code": "10002", "payment_date": "2026-08-05", "gross_amount": "1000.00"}],
}


def _engine():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    return engine


def _client(engine):
    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    return TestClient(app)


def test_list_shows_exc_rec_val_marks_and_history():
    engine = _engine()
    with Session(engine) as session:
        signed = create_event(session, "R-1000", R1000Request.model_validate(payload()), certificate())
        batch = create_batch_record(session, [signed.id])
        session.add(
            Receipt(
                event_id=signed.id,
                receipt_number="1-00-0000-0000-0001",
                event_xml_id=signed.event_xml_id,
                response_xml="<ok/>",
            )
        )
        signed.status = "accepted"
        session.commit()
        signed_id, batch_id = str(signed.id), str(batch.id)
    try:
        with _client(engine) as client:
            listed = client.get("/api/v1/events?limit=10").json()
            details = client.get(f"/api/v1/events/{signed_id}/details").json()
    finally:
        app.dependency_overrides.clear()

    row = listed[0]
    assert row["validated"] is True
    assert row["has_receipt"] is True
    assert row["excluded"] is False
    assert row["receipt_number"] == "1-00-0000-0000-0001"
    assert row["editable"] is False
    assert [item["action"] for item in details["history"]] == ["generated", "signed", "batched"]
    assert details["batches"][0]["id"] == batch_id
    assert details["payload"]["operation"] == "inclusion"


def test_edit_replaces_unsent_event_and_keeps_history():
    engine = _engine()
    try:
        with _client(engine) as client:
            created = client.post("/api/v1/events/r4010", json=R4010).json()
            listed = client.get("/api/v1/events").json()
            assert listed[0]["editable"] is True and listed[0]["validated"] is False
            changed = {**R4010, "payments": [{**R4010["payments"][0], "gross_amount": "2500.00"}]}
            edited = client.put(f"/api/v1/events/{created['id']}", json=changed)
            invalid = client.put(f"/api/v1/events/{edited.json()['id']}", json={"payments": []})
            details = client.get(f"/api/v1/events/{edited.json()['id']}/details").json()
            missing = client.get(f"/api/v1/events/{created['id']}/details")
    finally:
        app.dependency_overrides.clear()

    assert edited.status_code == 200
    assert edited.json()["id"] != created["id"]
    assert edited.json()["status"] == "generated"
    assert invalid.status_code == 422
    assert missing.status_code == 404
    assert details["payload"]["payments"][0]["gross_amount"] == "2500.00"
    actions = [item["action"] for item in details["history"]]
    assert actions == ["generated", "generated", "edited"]
    assert "Assine novamente" in details["history"][-1]["detail"]
    with Session(engine) as session:
        assert session.scalar(select(Event).where(Event.external_id == "marks-4010")) is not None
        assert len(list(session.scalars(select(Event)))) == 1
        assert len(list(session.scalars(select(EventHistory)))) == 3


def test_edit_is_blocked_after_the_event_entered_a_batch():
    engine = _engine()
    with Session(engine) as session:
        event = create_event(session, "R-1000", R1000Request.model_validate(payload()), certificate())
        create_batch_record(session, [event.id])
        event_id = str(event.id)
    try:
        with _client(engine) as client:
            response = client.put(f"/api/v1/events/{event_id}", json=payload())
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 409


def test_events_screen_has_marks_and_actions():
    with TestClient(app) as client:
        interface = client.get("/").text
        script = client.get("/static/app.js").text
    assert 'title="Excluído na Receita">Exc.</th>' in interface
    assert 'id="event-detail-dialog"' in interface
    assert 'id="edit-banner"' in interface
    assert "async function openEventDetails(eventId)" in script
    assert "function fillEventForm(payload)" in script
