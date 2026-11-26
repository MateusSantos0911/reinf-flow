from __future__ import annotations

import uuid
from datetime import UTC

from cryptography.hazmat.primitives import hashes
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .models import CompanyCertificate
from .security import decrypt_secret, encrypt_secret
from .signing import A1Certificate, load_a1_certificate_bytes


def _context(company_id: uuid.UUID, field: str) -> bytes:
    return f"reinf:{company_id}:{field}:v1".encode("ascii")


def save_company_certificate(
    session: Session,
    *,
    company_id: uuid.UUID,
    pfx_data: bytes,
    password: str,
    updated_by: uuid.UUID,
) -> CompanyCertificate:
    certificate = load_a1_certificate_bytes(pfx_data, password)
    certificate.assert_usable()
    row = session.scalar(
        select(CompanyCertificate).where(CompanyCertificate.company_id == company_id)
    )
    if row is None:
        row = CompanyCertificate(company_id=company_id)
        session.add(row)
    row.encrypted_pfx = encrypt_secret(
        pfx_data, settings.secrets_key, context=_context(company_id, "pfx")
    )
    row.encrypted_password = encrypt_secret(
        password.encode("utf-8"),
        settings.secrets_key,
        context=_context(company_id, "password"),
    )
    row.fingerprint_sha256 = certificate.certificate.fingerprint(hashes.SHA256()).hex()
    row.subject = certificate.certificate.subject.rfc4514_string()
    row.expires_at = certificate.expires_at.astimezone(UTC)
    row.updated_by = updated_by
    return row


def load_company_certificate(session: Session, company_id: uuid.UUID) -> A1Certificate:
    row = session.scalar(
        select(CompanyCertificate).where(CompanyCertificate.company_id == company_id)
    )
    if row is None:
        raise RuntimeError("a empresa ainda não possui certificado A1 configurado")
    pfx_data = decrypt_secret(
        row.encrypted_pfx, settings.secrets_key, context=_context(company_id, "pfx")
    )
    password = decrypt_secret(
        row.encrypted_password,
        settings.secrets_key,
        context=_context(company_id, "password"),
    ).decode("utf-8")
    certificate = load_a1_certificate_bytes(pfx_data, password)
    certificate.assert_usable()
    return certificate

