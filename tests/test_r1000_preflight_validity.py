from datetime import UTC, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from reinf_service.db import Base
from reinf_service.models import R1000Preflight
from reinf_service.services import has_active_r1000_preflight


def test_active_r1000_validity_covers_later_periods():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        record = R1000Preflight(
            registration_type=1,
            taxpayer_number="12345678",
            environment=2,
            period="2025-01",
            status="active",
            active=True,
            receipt_number="TEST-RECEIPT",
            valid_from="2025-01",
            valid_to=None,
            checked_at=datetime.now(UTC),
        )
        session.add(record)
        session.commit()

        assert has_active_r1000_preflight(session, 1, "12345678", 2, "2025-01")
        assert has_active_r1000_preflight(session, 1, "12345678", 2, "2026-08")
        assert not has_active_r1000_preflight(session, 1, "12345678", 2, "2024-12")

        record.valid_to = "2025-12"
        session.commit()
        assert not has_active_r1000_preflight(session, 1, "12345678", 2, "2026-08")
