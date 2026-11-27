from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from reinf_service.db import Base, get_session
from reinf_service.main import app
from reinf_service.r2000 import R2010Request, R2020Request, build_r2010, build_r2020
from reinf_service.schema_catalog import get_schema_catalog
from reinf_service.signing import sign_event_xml
from reinf_service.xsd_validation import validate_xml

from .test_r1000 import certificate

INVOICES = [
    {
        "series": "1",
        "number": "123",
        "issue_date": "2026-10-10",
        "gross_amount": "10000.00",
        "services": [
            {
                "service_type": "100000003",
                "base_amount": "10000.00",
                "retention_amount": "1100.00",
                "additional_amount": "200.00",
            }
        ],
    },
    {
        "series": "1",
        "number": "124",
        "issue_date": "2026-10-20",
        "gross_amount": "5000.00",
        "services": [
            {"service_type": "100000003", "base_amount": "5000.00", "retention_amount": "550.00"}
        ],
    },
]
COMMON = {
    "identity": {"environment": 2, "period": "2026-10"},
    "contributor": {"registration_type": 1, "registration_number": "12345678"},
    "invoices": INVOICES,
}
R2010 = {
    **COMMON,
    "external_id": "R2010-TESTE",
    "establishment": {"registration_type": 1, "registration_number": "12345678000199"},
    "provider_cnpj": "98765432000155",
}
R2020 = {
    **COMMON,
    "external_id": "R2020-TESTE",
    "establishment_cnpj": "12345678000199",
    "taker": {"registration_type": 1, "registration_number": "11222333000181"},
}


def test_r2010_and_r2020_are_valid_against_official_xsd_with_computed_totals():
    catalog = get_schema_catalog()
    for build, model, data, key in (
        (build_r2010, R2010Request, R2010, "R-2010"),
        (build_r2020, R2020Request, R2020, "R-2020"),
    ):
        xml = build(model.model_validate(data), "ID1123456780000002026112700000000001")
        validate_xml(sign_event_xml(xml, certificate()), catalog.select(key, 2).path)
        assert b"<vlrTotalBruto>15000,00</vlrTotalBruto>" in xml
        assert b"<vlrTotalRetPrinc>1650,00</vlrTotalRetPrinc>" in xml
        assert b"<vlrTotalRetAdic>200,00</vlrTotalRetAdic>" in xml


def test_invoice_outside_period_is_rejected():
    bad = {**R2010, "invoices": [{**INVOICES[0], "issue_date": "2026-11-01"}]}
    try:
        R2010Request.model_validate(bad)
    except ValueError as exc:
        assert "fora da competência" in str(exc)
    else:
        raise AssertionError("invoice outside the period must be rejected")


def test_create_and_search_by_document():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    try:
        with TestClient(app) as client:
            r2010 = client.post("/api/v1/events/r2010", json=R2010)
            r2020 = client.post("/api/v1/events/r2020", json=R2020)
            by_provider = client.get(
                "/api/v1/events", params={"event_type": "R-2010", "document": "98.765.432/0001-55"}
            ).json()
            nothing = client.get(
                "/api/v1/events", params={"event_type": "R-2010", "document": "11111111111111"}
            ).json()
            by_taker = client.get(
                "/api/v1/events", params={"event_type": "R-2020", "document": "11222333"}
            ).json()
            details = client.get(f"/api/v1/events/{r2010.json()['id']}/details").json()
    finally:
        app.dependency_overrides.clear()

    assert r2010.status_code == 201 and r2020.status_code == 201
    assert [row["document"] for row in by_provider] == ["98765432000155"]
    assert nothing == []
    assert [row["document"] for row in by_taker] == ["11222333000181"]
    assert details["editable"] is True and details["payload"]["provider_cnpj"] == "98765432000155"


def test_not_withheld_by_process_cannot_exceed_retention_nt_05_2026():
    ok = {**R2010, "main_processes": [{"process_type": 1, "process_number": "123", "amount": "1650.00"}]}
    xml = build_r2010(R2010Request.model_validate(ok), "ID1123456780000002026112700000000001")
    assert b"<vlrTotalNRetPrinc>1650,00</vlrTotalNRetPrinc>" in xml
    too_much = {**R2010, "main_processes": [{"process_type": 1, "process_number": "123", "amount": "1650.01"}]}
    try:
        R2010Request.model_validate(too_much)
    except ValueError as exc:
        assert "maior que a retenção principal" in str(exc)
    else:
        raise AssertionError("not-withheld above retention must be rejected")
