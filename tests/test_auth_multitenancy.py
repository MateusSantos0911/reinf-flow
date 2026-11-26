from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import reinf_service.auth as auth_module
from reinf_service.config import settings
from reinf_service.db import Base, get_session
from reinf_service.main import app
from reinf_service.models import AuthThrottle


def _event_payload(contributor: str, external_id: str) -> dict:
    return {
        "external_id": external_id,
        "identity": {"environment": 2, "period": "2026-08"},
        "contributor": {"registration_type": 1, "registration_number": contributor},
        "establishment": {
            "registration_type": 1,
            "registration_number": f"{contributor}000199",
        },
        "beneficiary_cpf": "12345678901",
        "payments": [
            {
                "nature_code": "10002",
                "payment_date": "2026-08-05",
                "gross_amount": "1000.00",
            }
        ],
    }


def test_login_csrf_roles_and_company_isolation(monkeypatch):
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(test_engine)

    def session_factory():
        return Session(test_engine)

    def override_session():
        with Session(test_engine) as session:
            yield session

    monkeypatch.setattr(auth_module, "SessionLocal", session_factory)
    object.__setattr__(settings, "auth_enabled", True)
    object.__setattr__(settings, "cookie_secure", False)
    app.dependency_overrides[get_session] = override_session
    try:
        with TestClient(app) as client:
            setup = client.post(
                "/api/v1/auth/setup",
                json={
                    "company_name": "Empresa A",
                    "registration_number": "12345678",
                    "full_name": "Admin Teste",
                    "email": "admin@example.test",
                    "password": "uma-senha-segura-123",
                },
            )
            assert setup.status_code == 201
            csrf = setup.json()["csrf_token"]
            headers = {"X-CSRF-Token": csrf}

            blocked = client.post(
                "/api/v1/events/r4010",
                json=_event_payload("12345678", "without-csrf"),
            )
            assert blocked.status_code == 403

            created = client.post(
                "/api/v1/events/r4010",
                headers=headers,
                json=_event_payload("12345678", "company-a-event"),
            )
            assert created.status_code == 201
            assert len(client.get("/api/v1/events").json()) == 1

            second_company = client.post(
                "/api/v1/admin/companies",
                headers=headers,
                json={"name": "Empresa B", "registration_number": "87654321"},
            )
            assert second_company.status_code == 201
            assert client.get("/api/v1/events").json() == []

            created_b = client.post(
                "/api/v1/events/r4010",
                headers=headers,
                json=_event_payload("87654321", "company-b-event"),
            )
            assert created_b.status_code == 201
            rows_b = client.get("/api/v1/events").json()
            assert [item["external_id"] for item in rows_b] == ["company-b-event"]

            company_a_id = setup.json()["company"]["id"]
            switched = client.post(
                f"/api/v1/auth/company/{company_a_id}", headers=headers
            )
            assert switched.status_code == 200
            rows_a = client.get("/api/v1/events").json()
            assert [item["external_id"] for item in rows_a] == ["company-a-event"]
    finally:
        app.dependency_overrides.clear()
        object.__setattr__(settings, "auth_enabled", False)


def test_first_successful_login_discards_pending_throttle(monkeypatch):
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(test_engine)

    def session_factory():
        return Session(test_engine, autoflush=False)

    def override_session():
        with Session(test_engine, autoflush=False) as session:
            yield session

    monkeypatch.setattr(auth_module, "SessionLocal", session_factory)
    object.__setattr__(settings, "auth_enabled", True)
    object.__setattr__(settings, "cookie_secure", False)
    app.dependency_overrides[get_session] = override_session
    try:
        with TestClient(app) as client:
            setup = client.post(
                "/api/v1/auth/setup",
                json={
                    "company_name": "Empresa Login",
                    "registration_number": "12345678",
                    "full_name": "Admin Login",
                    "email": "login@example.test",
                    "password": "uma-senha-segura-123",
                },
            )
            assert setup.status_code == 201

            client.cookies.clear()
            login = client.post(
                "/api/v1/auth/login",
                json={
                    "email": "login@example.test",
                    "password": "uma-senha-segura-123",
                },
            )
            assert login.status_code == 200

            with Session(test_engine) as session:
                throttle_count = session.scalar(
                    select(func.count()).select_from(AuthThrottle)
                )
                assert throttle_count == 0

            client.cookies.clear()
            rejected = client.post(
                "/api/v1/auth/login",
                json={
                    "email": "login@example.test",
                    "password": "senha-incorreta",
                },
            )
            assert rejected.status_code == 401

            accepted = client.post(
                "/api/v1/auth/login",
                json={
                    "email": "login@example.test",
                    "password": "uma-senha-segura-123",
                },
            )
            assert accepted.status_code == 200

            with Session(test_engine) as session:
                throttle_count = session.scalar(
                    select(func.count()).select_from(AuthThrottle)
                )
                assert throttle_count == 0
    finally:
        app.dependency_overrides.clear()
        object.__setattr__(settings, "auth_enabled", False)
