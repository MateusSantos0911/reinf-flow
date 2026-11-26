from datetime import UTC, datetime, timedelta

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from lxml import etree

from reinf_service.signing import A1Certificate, sign_event_xml, verify_event_signature
from reinf_service.xml_builders import build_batch, build_r4010

from .test_xml_builders import EVENT_ID, r4010_payload


def test_xml_signature_is_cryptographically_valid():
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
    unsigned = build_r4010(r4010_payload(), EVENT_ID)
    signed = sign_event_xml(unsigned, A1Certificate(key, cert))
    assert verify_event_signature(signed)
    assert b"rsa-sha256" in signed
    assert b"X509Certificate" in signed
    signed_root = etree.fromstring(signed)
    assert signed_root.xpath(
        "string(./ds:Signature/ds:SignedInfo/ds:Reference/@URI)",
        namespaces={"ds": "http://www.w3.org/2000/09/xmldsig#"},
    ) == ""

    batch_root = etree.fromstring(build_batch([signed.decode("utf-8")]))
    embedded_root = batch_root.xpath(
        "//*[local-name()='evento']/*[local-name()='Reinf']"
    )[0]
    assert verify_event_signature(etree.tostring(embedded_root))
