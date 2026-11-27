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
    assert again["imported"] == 0 and len(again["existing"]) == 3  # one per sheet row
    assert prepared.status_code == 200, prepared.text
    body = prepared.json()
    assert body["signed"] == 2 and body["batched"] == 2
    assert len(body["batches"]) == 1 and body["batches"][0]["status"] == "queued"
    assert pipeline["totals"]["transmit"] == 1
    assert 'id="import-prepare"' in interface and 'id="back-button"' in interface
    assert "Em construção" in interface


def test_bad_rows_stay_out_with_report_of_who_did_not_enter():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)

    def override_session():
        with Session(engine) as session:
            yield session

    rows = [
        # row 2-3: same beneficiary; row 3 is bad -> both stay out (event needs every payment)
        ["10/2026", "12345678909", "12345678000199", "11009", date(2026, 10, 5), 1500, 1500, 120.5],
        ["10/2026", "12345678909", "12345678000199", "10002", date(2026, 11, 2), 800, None, None],
        # row 4: bad CPF
        ["10/2026", "5556667", "12345678000199", "10002", date(2026, 10, 8), 300, None, None],
        # row 5: good -> imported
        ["10/2026", "98765432100", "12345678000199", "10002", date(2026, 10, 9), 450, None, None],
    ]
    app.dependency_overrides[get_session] = override_session
    try:
        with TestClient(app) as client:
            result = client.post(
                "/api/v1/import/events", files={"file": ("folha.xlsx", _sheet(rows))}
            ).json()
            report = client.post("/api/v1/import/report", json=result)
    finally:
        app.dependency_overrides.clear()

    assert result["imported"] == 1
    assert result["rows_read"] == 4
    by_row = {item["row"]: item for item in result["errors"]}
    assert sorted(by_row) == [2, 3, 4]
    assert "competência" in by_row[3]["message"]
    assert "linha 3" in by_row[2]["message"]
    assert "11 dígitos" in by_row[4]["message"]
    assert by_row[4]["data"]["CPF do beneficiário"] == "5556667"

    assert report.status_code == 200
    assert "relatorio-importacao-" in report.headers["content-disposition"]
    workbook = load_workbook(io.BytesIO(report.content))
    assert workbook.sheetnames == ["Resumo", "Não importadas R-4010"]
    lines = list(workbook["Não importadas R-4010"].iter_rows(min_row=2, values_only=True))
    assert [line[0] for line in lines] == [2, 3, 4]
    assert lines[2][2] == "5556667" and "11 dígitos" in lines[2][-1]


def test_r2010_and_r2020_sheets_group_invoices_and_report_bad_rows():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)

    def override_session():
        with Session(engine) as session:
            yield session

    workbook = load_workbook(TEMPLATE)
    r2010 = workbook["R-2010"]
    # same invoice, two service types + a second invoice -> one event with 2 invoices
    r2010.append(["10/2026", None, "12345678000199", "98765432000155", "0", "Não", "1", "10",
                  date(2026, 10, 5), 10000, "100000003", 6000, 660, None, None])
    r2010.append(["10/2026", None, "12345678000199", "98765432000155", "0", "Não", "1", "10",
                  date(2026, 10, 5), 10000, "100000005", 4000, 440, None, None])
    r2010.append(["10/2026", None, "12345678000199", "98765432000155", "0", "Não", "1", "11",
                  date(2026, 10, 9), 2000, "100000003", 2000, 220, None, "Nota 11"])
    # another provider with a bad service type -> stays out
    r2010.append(["10/2026", None, "12345678000199", "11222333000181", "0", "Não", "A", "7",
                  date(2026, 10, 9), 900, "1000003", 900, 99, None, None])
    workbook["R-2020"].append(["10/2026", "12345678000199", "11222333000181", "0", "1", "456",
                               date(2026, 10, 20), 5000, "100000003", 5000, 550, None, None])
    output = io.BytesIO()
    workbook.save(output)

    app.dependency_overrides[get_session] = override_session
    try:
        with TestClient(app) as client:
            result = client.post(
                "/api/v1/import/events", files={"file": ("servicos.xlsx", output.getvalue())}
            ).json()
            r2010_events = client.get("/api/v1/events", params={"event_type": "R-2010"}).json()
            details = client.get(f"/api/v1/events/{r2010_events[0]['id']}/details").json()
            report = client.post("/api/v1/import/report", json=result)
    finally:
        app.dependency_overrides.clear()

    assert result["imported"] == 2  # one R-2010 + one R-2020
    assert [(item["sheet"], item["row"]) for item in result["errors"]] == [("R-2010", 5)]
    assert "9 dígitos" in result["errors"][0]["message"]
    assert result["errors"][0]["brief"]["document"] == "11222333000181"
    invoices = details["payload"]["invoices"]
    assert [(item["number"], len(item["services"])) for item in invoices] == [("10", 2), ("11", 1)]
    assert details["payload"]["provider_cnpj"] == "98765432000155"
    sheets = load_workbook(io.BytesIO(report.content)).sheetnames
    assert sheets == ["Resumo", "Não importadas R-2010"]
