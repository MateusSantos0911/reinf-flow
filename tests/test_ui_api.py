from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from reinf_service.db import Base, get_session
from reinf_service.main import app


def test_interface_and_template_are_served():
    with TestClient(app) as client:
        interface = client.get("/")
        template = client.get("/api/v1/import/template")
        script = client.get("/static/app.js")
    assert interface.status_code == 200
    assert "Reinf Flow" in interface.text
    assert 'value="generated" selected' in interface.text
    assert 'id="batch-filter-type"' in interface.text
    assert 'id="batch-filter-receipt"' in interface.text
    assert 'id="export-batches"' in interface.text
    assert "<th>Recibo</th>" in interface.text
    for event_view in ("r1000", "r2010", "r2020", "r4010", "r4020", "r4099", "r9000"):
        assert f'data-view="list-{event_view}"' in interface.text
    assert 'data-view="new-event"' not in interface.text
    assert 'id="view-r4000-event"' in interface.text
    assert 'id="view-r4099"' in interface.text
    assert 'data-event-type="R-4010"' in interface.text
    assert 'eventTypeByView = {r4010:"R-4010",r4020:"R-4020"}' in script.text
    assert "pendingEventType" in script.text
    assert 'partial:"ERRO"' in script.text
    assert "recibos emitidos" in script.text
    # Logout answers 204 with a JSON content type and no body; api() must not parse it.
    assert 'response.status === 204 ? ""' in script.text
    assert 'id="menu-toggle"' in interface.text
    # Events have their own menu group; each opens a search screen with "Novo evento".
    assert '<p class="menu-group">Eventos</p>' in interface.text
    assert 'id="view-event-list"' in interface.text and 'id="list-new"' in interface.text
    assert 'id="view-r2000-event"' in interface.text
    # Naive UTC timestamps from SQLite must not be read as local time.
    assert "function parseServerDate(value)" in script.text
    assert 'timeZone:"America/Sao_Paulo"' in script.text
    assert template.status_code == 200
    assert template.content.startswith(b"PK")


def test_event_forms_highlight_required_and_conditional_fields():
    with TestClient(app) as client:
        interface = client.get("/")
        script = client.get("/static/app.js")
        stylesheet = client.get("/static/app.css")

    for note_id in (
        "r1000-required-note",
        "event-required-note",
        "r4099-required-note",
    ):
        assert f'id="{note_id}"' in interface.text

    for required_control in (
        'name="operation" required',
        'name="contributor_type" required',
        'name="environment" required',
        'name="rectification" required',
        'name="establishment_type" required',
        'name="closing" required',
    ):
        assert required_control in interface.text

    assert 'id="previous-receipt-label"' in interface.text
    assert 'id="beneficiary-document-text"' in interface.text
    assert 'id="payments-requirement"' in interface.text
    assert 'name="responsible_email" type="email"' in interface.text
    assert 'class="required-marker"' in interface.text
    assert "function setRequired(control, required)" in script.text
    assert "function syncEventRequirements()" in script.text
    assert "function syncR1000Requirements()" in script.text
    assert "function syncPaymentRequirements(card)" in script.text
    assert "function syncClosingRequirements()" in script.text
    assert 'pattern="[0-9]{5}"' in script.text
    assert "input:required,select:required,textarea:required" in stylesheet.text


def test_r4099_can_be_generated_through_api():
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
            response = client.post(
                "/api/v1/events/r4099",
                json={
                    "identity": {"environment": 2, "period": "2026-08"},
                    "contributor": {
                        "registration_type": 1,
                        "registration_number": "12345678",
                    },
                    "closing": True,
                },
            )
        assert response.status_code == 201
        assert response.json()["event_type"] == "R-4099"
    finally:
        app.dependency_overrides.clear()
