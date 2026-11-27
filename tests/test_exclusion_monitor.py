from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from reinf_service.db import Base, get_session
from reinf_service.event_schemas import R9000Request
from reinf_service.exclusion import apply_accepted_exclusion
from reinf_service.history import event_flags
from reinf_service.main import app
from reinf_service.models import Batch, BatchEvent, Event, EventHistory, Job, Receipt
from reinf_service.schema_catalog import get_schema_catalog
from reinf_service.signing import sign_event_xml
from reinf_service.xml_builders import build_r9000
from reinf_service.xsd_validation import validate_xml

from .test_event_marks import R4010
from .test_r1000 import certificate

RECEIPT = "1234-01-4010-2610-5678"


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


def _accepted_event(session: Session, number: int = 1, receipt: str = RECEIPT) -> Event:
    event = Event(
        taxpayer_number="12345678",
        event_type="R-4010",
        event_xml_id=f"ID1{number:034d}",
        period="2026-10",
        environment=2,
        status="accepted",
        payload={**R4010, "identity": {"environment": 2, "period": "2026-10"}},
        unsigned_xml="<Reinf/>",
        signed_xml="<Reinf/>",
    )
    session.add(event)
    session.flush()
    session.add(
        Receipt(
            event_id=event.id,
            receipt_number=receipt,
            event_xml_id=event.event_xml_id,
            response_xml="<ok/>",
        )
    )
    session.commit()
    return event


def test_r9000_is_valid_against_official_xsd():
    request = R9000Request.model_validate(
        {
            "identity": {"environment": 2, "period": "2026-10"},
            "contributor": {"registration_type": 1, "registration_number": "12345678"},
            "exclusion": {"event_type": "R-4010", "receipt_number": RECEIPT},
        }
    )
    signed = sign_event_xml(
        build_r9000(request, "ID1123456780000002026112700000000001"), certificate()
    )
    validate_xml(signed, get_schema_catalog().select("R-9000", 2).path)
    assert b"<nrRecEvt>1234-01-4010-2610-5678</nrRecEvt>" in signed


def test_exclusion_creates_r9000_once_and_skips_invalid_events():
    engine = _engine()
    with Session(engine) as session:
        accepted_id = str(_accepted_event(session).id)
    try:
        with _client(engine) as client:
            new = client.post("/api/v1/events/r4010", json=R4010).json()
            first = client.post(
                "/api/v1/exclusions", json={"event_ids": [accepted_id, new["id"]]}
            ).json()
            second = client.post("/api/v1/exclusions", json={"event_ids": [accepted_id]}).json()
            r9000 = client.get("/api/v1/events?event_type=R-9000").json()
            history = client.get(f"/api/v1/events/{accepted_id}/details").json()["history"]
    finally:
        app.dependency_overrides.clear()

    assert len(first["created"]) == 1
    assert first["skipped"][0]["reason"].startswith("só eventos aceitos")
    assert second["created"] == []
    assert "já existe exclusão em andamento" in second["skipped"][0]["reason"]
    assert len(r9000) == 1 and r9000[0]["status"] == "generated"
    assert history[-1]["action"] == "exclusion_requested"


def test_accepted_r9000_marks_original_receipt_as_excluded():
    engine = _engine()
    with Session(engine) as session:
        original = _accepted_event(session)
        exclusion = Event(
            taxpayer_number="12345678",
            event_type="R-9000",
            event_xml_id="ID1" + "9" * 34,
            period="2026-10",
            environment=2,
            status="accepted",
            payload={"exclusion": {"event_type": "R-4010", "receipt_number": RECEIPT}},
        )
        session.add(exclusion)
        session.flush()
        apply_accepted_exclusion(session, exclusion)
        session.commit()
        session.refresh(original)
        flags = event_flags(original)
        actions = [
            row.action
            for row in session.scalars(
                select(EventHistory).where(EventHistory.event_id == original.id)
            )
        ]
    assert flags["excluded"] is True
    assert flags["has_receipt"] is False
    assert actions == ["excluded"]


def test_monitor_groups_failures_and_correction_creates_new_event():
    engine = _engine()
    with Session(engine) as session:
        rejected = []
        for number in (1, 2):
            event = Event(
                taxpayer_number="12345678",
                event_type="R-4010",
                event_xml_id=f"ID2{number:034d}",
                external_id=f"REJ-{number}",
                period="2026-10",
                environment=2,
                status="rejected",
                error_code="MS0030",
                error_message="CPF do beneficiário inválido",
                payload={**R4010, "external_id": f"REJ-{number}"},
            )
            session.add(event)
            rejected.append(event)
        batch = Batch(taxpayer_number="12345678", environment=2, status="partial")
        session.add(batch)
        session.flush()
        session.add(BatchEvent(batch_id=batch.id, event_id=rejected[0].id, position=1))
        session.add(
            Job(
                kind="query_batch",
                aggregate_id=batch.id,
                status="failed",
                attempts=8,
                last_error="temporary EFD-Reinf error: HTTP 503",
            )
        )
        session.commit()
        rejected_id = str(rejected[0].id)
    try:
        with _client(engine) as client:
            monitor = client.get("/api/v1/monitor").json()
            same_id = client.post(
                f"/api/v1/events/{rejected_id}/correction",
                json={**R4010, "external_id": "REJ-1"},
            )
            corrected = client.post(
                f"/api/v1/events/{rejected_id}/correction",
                json={**R4010, "external_id": "REJ-1-corr"},
            )
            history = client.get(f"/api/v1/events/{rejected_id}/details").json()["history"]
            interface = client.get("/").text
            script = client.get("/static/app.js").text
    finally:
        app.dependency_overrides.clear()

    assert monitor["totals"] == {
        "rejected": 2,
        "technical": 0,
        "batches": 1,
        "jobs": 1,
        "retrying": 0,
    }
    assert monitor["occurrences"][0]["count"] == 2
    assert monitor["batches"][0]["last_error"] == "temporary EFD-Reinf error: HTTP 503"
    assert same_id.status_code == 422
    assert corrected.status_code == 200 and corrected.json()["status"] == "generated"
    assert history[-1]["action"] == "corrected"
    assert 'data-view="monitor"' in interface and 'id="exclude-selected"' in interface
    assert "async function loadMonitor()" in script
