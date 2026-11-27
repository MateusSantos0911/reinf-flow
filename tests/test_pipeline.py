from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from reinf_service.db import Base, get_session
from reinf_service.main import app
from reinf_service.models import Batch, BatchEvent, Event, EventStatus
from reinf_service.pipeline import batch_group, build_summary, due_date, sign_group
from reinf_service.r1000 import R1000Request
from reinf_service.schema_catalog import get_schema_catalog
from reinf_service.services import create_event

from .test_r1000 import certificate, payload


def _engine():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    return engine


def _event(number: int, status: str, event_type="R-4010", period="2026-10", error=None) -> Event:
    return Event(
        taxpayer_number="12345678",
        event_type=event_type,
        event_xml_id=f"ID{number:034d}",
        period=period,
        environment=2,
        status=status,
        payload={"contributor": {"registration_type": 1}},
        unsigned_xml="<Reinf/>",
        error_message=error,
    )


def _schema_path(event_type: str, environment: int):
    return get_schema_catalog().select(event_type, environment).path


def test_due_date_is_day_15_of_next_month_moved_back_from_weekends():
    assert due_date("R-4010", "2026-11") == date(2026, 12, 15)
    # 15/03/2026 is a Sunday: the deadline moves back to Friday 13/03.
    assert due_date("R-4020", "2026-02") == date(2026, 3, 13)
    assert due_date("R-4099", "2026-12") == date(2027, 1, 15)
    assert due_date("R-1000", "2026-10") is None


def test_summary_groups_pending_events_by_stage():
    with Session(_engine()) as session:
        session.add_all(
            [
                _event(1, EventStatus.GENERATED.value),
                _event(2, EventStatus.GENERATED.value),
                _event(3, EventStatus.GENERATED.value, event_type="R-4020"),
                _event(4, EventStatus.SIGNED.value),
                _event(5, EventStatus.REJECTED.value, error="MS0030 - CPF invalido"),
                _event(6, EventStatus.ACCEPTED.value),
                _event(7, EventStatus.BATCHED.value),
            ]
        )
        session.flush()
        batch = Batch(taxpayer_number="12345678", environment=2, status="queued")
        session.add(batch)
        session.flush()
        batched = session.scalar(select(Event).where(Event.status == "batched"))
        session.add(BatchEvent(batch_id=batch.id, event_id=batched.id, position=1))
        session.commit()

        summary = build_summary(session, today=date(2026, 11, 26))

    totals = summary["totals"]
    assert totals == {
        "sign": 3,
        "batch": 1,
        "transmit": 1,
        "waiting": 0,
        "errors": 1,
        "accepted": 1,
    }
    sign_groups = {item["event_type"]: item for item in summary["stages"]["sign"]}
    assert sign_groups["R-4010"]["count"] == 2
    assert sign_groups["R-4010"]["due_date"] == "2026-11-13"  # 15/11/2026 is a Sunday: moved back to Friday
    assert sign_groups["R-4010"]["days_left"] == -13
    assert summary["stages"]["errors"][0]["sample_error"] == "MS0030 - CPF invalido"
    transmit = summary["stages"]["transmit"][0]
    assert transmit["event_types"] == ["R-4010"] and transmit["count"] == 1


def test_sign_group_and_batch_group_never_transmit():
    with Session(_engine()) as session:
        ids = []
        for index in range(51):
            data = payload()
            data["external_id"] = f"R1000-PIPELINE-{index}"
            event = create_event(session, "R-1000", R1000Request.model_validate(data), None)
            ids.append(event.id)
        assert all(session.get(Event, item).status == "generated" for item in ids)

        signed = sign_group(session, certificate(), _schema_path, "R-1000", "12345678", "2026-08", 2)
        assert signed == 51

        batches = batch_group(session, "R-1000", "12345678", "2026-08", 2)
        assert [len(batch.events) for batch in batches] == [50, 1]
        assert all(batch.protocol is None for batch in batches)
        assert {batch.status for batch in batches} == {"queued"}

        summary = build_summary(session)
        assert summary["totals"]["sign"] == 0
        assert summary["totals"]["batch"] == 0
        assert summary["totals"]["transmit"] == 2


def test_pipeline_endpoints():
    engine = _engine()

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    try:
        with TestClient(app) as client:
            summary = client.get("/api/v1/pipeline")
            empty_batch = client.post(
                "/api/v1/pipeline/batch",
                json={
                    "event_type": "R-4010",
                    "taxpayer_number": "12345678",
                    "period": "2026-10",
                    "environment": 2,
                },
            )
            interface = client.get("/")
            script = client.get("/static/app.js")
    finally:
        app.dependency_overrides.clear()

    assert summary.status_code == 200
    assert set(summary.json()["stages"]) == {"sign", "batch", "transmit", "waiting", "errors"}
    assert empty_batch.status_code == 422
    assert 'data-view="pipeline"' in interface.text
    assert 'id="view-pipeline"' in interface.text
    assert "async function loadPipeline()" in script.text
