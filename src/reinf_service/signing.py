from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from signxml import XMLSigner, XMLVerifier, methods
from signxml.exceptions import InvalidInput
from signxml.exceptions import InvalidSignature as SignXMLInvalidSignature

from .xml_utils import DS_NS, parse_xml, serialize_xml

C14N_ALGORITHM = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
ENVELOPED_ALGORITHM = "http://www.w3.org/2000/09/xmldsig#enveloped-signature"
RSA_SHA256_ALGORITHM = "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
SHA256_ALGORITHM = "http://www.w3.org/2001/04/xmlenc#sha256"


@dataclass(frozen=True)
class A1Certificate:
    private_key: rsa.RSAPrivateKey
    certificate: x509.Certificate

    @property
    def expires_at(self) -> datetime:
        return self.certificate.not_valid_after_utc

    @property
    def serial_number(self) -> str:
        return format(self.certificate.serial_number, "X")

    def assert_usable(self, now: datetime | None = None) -> None:
        now = now or datetime.now(UTC)
        if not isinstance(self.private_key, rsa.RSAPrivateKey):
            raise TypeError("EFD-Reinf requires an RSA private key")
        if (
            now < self.certificate.not_valid_before_utc
            or now > self.certificate.not_valid_after_utc
        ):
            raise ValueError("A1 certificate is outside its validity period")


def load_a1_certificate(path: Path, password: str | None) -> A1Certificate:
    return load_a1_certificate_bytes(path.read_bytes(), password)


def load_a1_certificate_bytes(raw: bytes, password: str | None) -> A1Certificate:
    key, certificate, _chain = pkcs12.load_key_and_certificates(
        raw, password.encode("utf-8") if password else None
    )
    if key is None or certificate is None:
        raise ValueError("PFX/P12 must contain a private key and an end-user certificate")
    if not isinstance(key, rsa.RSAPrivateKey):
        raise TypeError("EFD-Reinf requires an RSA A1 certificate")
    result = A1Certificate(private_key=key, certificate=certificate)
    result.assert_usable()
    return result


def sign_event_xml(xml: bytes | str, certificate: A1Certificate) -> bytes:
    certificate.assert_usable()
    root = parse_xml(xml)
    event_nodes = root.xpath("./*[starts-with(local-name(), 'evt')]")
    if len(event_nodes) != 1:
        raise ValueError("XML must contain exactly one EFD-Reinf event element")
    event = event_nodes[0]
    event_id = event.get("id") or event.get("Id")
    if not event_id:
        raise ValueError("event element must contain the Id attribute")

    private_key_pem = certificate.private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    certificate_pem = certificate.certificate.public_bytes(serialization.Encoding.PEM)
    signer = XMLSigner(
        method=methods.enveloped,
        signature_algorithm=RSA_SHA256_ALGORITHM,
        digest_algorithm=SHA256_ALGORITHM,
        c14n_algorithm=C14N_ALGORITHM,
    )
    signed_root = signer.sign(root, key=private_key_pem, cert=certificate_pem)
    reference_uri = signed_root.xpath(
        "string(./ds:Signature/ds:SignedInfo/ds:Reference/@URI)",
        namespaces={"ds": DS_NS},
    )
    if reference_uri != "":
        raise ValueError("EFD-Reinf signature must reference the complete XML document")
    return serialize_xml(signed_root)


def verify_event_signature(xml: bytes | str) -> bool:
    root = parse_xml(xml)
    signatures = root.xpath("./ds:Signature", namespaces={"ds": DS_NS})
    if len(signatures) != 1:
        return False
    certificate_value = signatures[0].xpath(
        "string(./ds:KeyInfo/ds:X509Data/ds:X509Certificate)",
        namespaces={"ds": DS_NS},
    )
    if not certificate_value:
        return False
    try:
        certificate = x509.load_der_x509_certificate(base64.b64decode(certificate_value))
        XMLVerifier().verify(
            serialize_xml(root),
            x509_cert=certificate.public_bytes(serialization.Encoding.PEM),
            validate_schema=False,
        )
    except (InvalidInput, SignXMLInvalidSignature, ValueError):
        return False
    return True
