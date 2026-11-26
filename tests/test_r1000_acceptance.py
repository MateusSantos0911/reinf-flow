from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from reinf_service.db import Base
from reinf_service.models import Event, R1000Preflight
from reinf_service.services import _record_accepted_r1000


def test_accepted_r1000_enables_preflight_record():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    payload = {
        "contributor": {"registration_type": 1, "registration_number": "12345678"},
        "operation": "inclusion",
        "validity": {"start": "2026-08", "end": None},
    }
    with Session(engine) as session:
        event = Event(
            taxpayer_number="12345678",
            event_type="R-1000",
            event_xml_id="ID1123456780000002026080712304500001",
            period="2026-08",
            environment=2,
            status="accepted",
            payload=payload,
        )
        session.add(event)
        session.flush()
        _record_accepted_r1000(session, event, "RECIBO-R1000", "<retorno/>")
        session.commit()

        record = session.scalar(select(R1000Preflight))
        assert record is not None
        assert record.active is True
        assert record.period == "2026-08"
        assert record.receipt_number == "RECIBO-R1000"
