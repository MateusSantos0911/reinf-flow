import io
from datetime import date

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from reinf_service import import_flow, main, services
from reinf_service.db import Base, get_session
from reinf_service.main import app

from .test_bulk_import import TEMPLATE
from .test_r1000 import certificate


def _sheet(rows):
    workbook = load_workbook(TEMPLATE)
    sheet = workbook["R-4010"]
    for values in rows:
        sheet.append(values)
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


ROWS = [
    ["10/2026", "12345678909", "12345678000199", "11009", date(2026, 10, 5), 1500, 1500, 120.5],
    ["10/2026", "12345678909", "12345678000199", "10002", date(2026, 10, 20), 800, None, None],
    ["10/2026", "98765432100", "12345678000199", "10002", date(2026, 10, 8), 300, None, None],
]


def test_import_validates_prepares_batches_and_reports_duplicates(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)

    def override_session():
        with Session(engine) as session:
            yield session

    monkeypatch.setattr(main, "certificate", certificate())
    # The R-1000 check talks to the Receita; here it is considered active.
    monkeypatch.setattr(import_flow, "has_active_r1000_preflight", lambda *args: True)
    monkeypatch.setattr(services, "has_active_r1000_preflight", lambda *args: True)
    app.dependency_overrides[get_session] = override_session
    try:
        with TestClient(app) as client:
            monkeypatch.setattr(main, "certificate", certificate())
            data = _sheet(ROWS)
            first = client.post(
                "/api/v1/import/events", files={"file": ("pagamentos.xlsx", data)}
            ).json()
            again = client.post(
                "/api/v1/import/events", files={"file": ("pagamentos.xlsx", data)}
            ).json()
            prepared = client.post(
                "/api/v1/import/prepare", json={"event_ids": first["event_ids"]}
            )
            pipeline = client.get("/api/v1/pipeline").json()
            interface = client.get("/").text
    finally:
        app.dependency_overrides.clear()

    assert first["imported"] == 2 and first["failed"] == 0
    assert again["imported"] == 0 and len(again["existing"]) == 2
    assert prepared.status_code == 200, prepared.text
    body = prepared.json()
    assert body["signed"] == 2 and body["batched"] == 2
    assert len(body["batches"]) == 1 and body["batches"][0]["status"] == "queued"
    assert pipeline["totals"]["transmit"] == 1
    assert 'id="import-prepare"' in interface and 'id="back-button"' in interface
    assert "Em construção" in interface
