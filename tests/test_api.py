from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from reinf_service.db import Base, get_session
from reinf_service.main import app


def test_create_r4010_through_api():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/events/r4010",
                json={
                    "external_id": "integration-test-4010",
                    "identity": {"environment": 2, "period": "2026-08"},
                    "contributor": {
                        "registration_type": 1,
                        "registration_number": "12345678",
                    },
                    "establishment": {
                        "registration_type": 1,
                        "registration_number": "12345678000199",
                    },
                    "beneficiary_cpf": "12345678901",
                    "payments": [
                        {
                            "nature_code": "10002",
                            "payment_date": "2026-08-05",
                            "gross_amount": "1000.00",
                        }
                    ],
                },
            )
        assert response.status_code == 201
        assert response.json()["event_type"] == "R-4010"
        assert response.json()["status"] == "generated"
    finally:
        app.dependency_overrides.clear()
