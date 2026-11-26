from datetime import UTC, datetime, timedelta

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from lxml import etree
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from reinf_service.db import Base
from reinf_service.r1000 import R1000Request, build_r1000
from reinf_service.schema_catalog import get_schema_catalog
from reinf_service.services import create_batch_record, create_event
from reinf_service.signing import A1Certificate, sign_event_xml
from reinf_service.xsd_validation import validate_xml

EVENT_ID = "ID1123456780001992026080712304500001"


def certificate() -> A1Certificate:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test A1")]))
        .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test A1")]))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .sign(key, hashes.SHA256())
    )
    return A1Certificate(key, cert)


def payload() -> dict:
    return {
        "external_id": "R1000-RESTRICTED-2026-08",
        "identity": {"environment": 2, "period": "2026-08"},
        "contributor": {"registration_type": 1, "registration_number": "12345678"},
        "operation": "inclusion",
        "validity": {"start": "2026-08"},
        "registration": {
            "tax_classification": "99",
            "accounting_required": 1,
            "payroll_tax_exemption": 0,
            "international_fine_exemption": 0,
            "legal_entity_situation": 0,
            "contact": {
                "name": "Responsavel Teste",
                "cpf": "12345678901",
                "mobile": "11999999999",
                "email": "teste@example.com",
            },
        },
    }


def test_r1000_inclusion_is_valid_against_official_xsd():
    request = R1000Request.model_validate(payload())
    signed = sign_event_xml(build_r1000(request, EVENT_ID), certificate())
    validate_xml(signed, get_schema_catalog().select("R-1000", 2).path)
    root = etree.fromstring(signed)
    assert root.xpath("string(.//*[local-name()='classTrib'])") == "99"
    assert root.xpath("string(.//*[local-name()='foneCel'])") == "11999999999"


def test_r1000_can_be_batched_without_preflight():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        event = create_event(
            session,
            "R-1000",
            R1000Request.model_validate(payload()),
            certificate(),
        )
        batch = create_batch_record(session, [event.id])
        assert batch.status == "queued"
        assert "evtInfoContri" in batch.request_xml
