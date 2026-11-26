from datetime import UTC, datetime, timedelta

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from lxml import etree
from pydantic import ValidationError

from reinf_service.r1000 import R1000Request, build_r1000
from reinf_service.schema_catalog import get_schema_catalog
from reinf_service.signing import A1Certificate, sign_event_xml
from reinf_service.xsd_validation import validate_xml

EVENT_ID = "ID1123456780001992026080712304500001"


def _certificate() -> A1Certificate:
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


def _payload():
    return {
        "external_id": "R1000-EFR-2026-08",
        "identity": {"environment": 2, "period": "2026-08"},
        "contributor": {
            "registration_type": 1,
            "registration_number": "12345678",
            "legal_nature": "1023",
        },
        "operation": "inclusion",
        "validity": {"start": "2026-08"},
        "registration": {
            "tax_classification": "85",
            "accounting_required": 0,
            "payroll_tax_exemption": 0,
            "international_fine_exemption": 0,
            "legal_entity_situation": 0,
            "efr": {"is_efr": "N", "efr_cnpj": "87654321000199"},
            "contact": {
                "name": "Responsavel Teste",
                "cpf": "12345678909",
                "landline": "1133334444",
            },
        },
    }


def test_r1000_state_public_body_generates_valid_efr():
    request = R1000Request.model_validate(_payload())
    xml = build_r1000(request, EVENT_ID)
    document = etree.fromstring(xml)

    assert document.xpath("string(//*[local-name()='infoEFR']/*[local-name()='ideEFR'])") == "N"
    assert document.xpath("string(//*[local-name()='infoEFR']/*[local-name()='cnpjEFR'])") == "87654321000199"
    signed = sign_event_xml(xml, _certificate())
    validate_xml(signed, get_schema_catalog().select("R-1000", 2).path)


def test_r1000_state_public_body_rejects_missing_efr():
    payload = _payload()
    del payload["registration"]["efr"]

    with pytest.raises(ValidationError, match="efr is required"):
        R1000Request.model_validate(payload)


def test_r1000_state_public_body_rejects_full_cnpj():
    payload = _payload()
    payload["contributor"]["registration_number"] = "12345678000199"

    with pytest.raises(ValidationError, match="8-character CNPJ root"):
        R1000Request.model_validate(payload)
