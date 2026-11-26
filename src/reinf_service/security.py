from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_password_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=19 * 1024,
    parallelism=1,
    hash_len=32,
    salt_len=16,
)


def normalize_email(value: str) -> str:
    return value.strip().casefold()


def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("a senha deve ter pelo menos 12 caracteres")
    if len(password.encode("utf-8")) > 1024:
        raise ValueError("a senha excede o tamanho permitido")
    return _password_hasher.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    try:
        return _password_hasher.verify(encoded, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def password_needs_rehash(encoded: str) -> bool:
    try:
        return _password_hasher.check_needs_rehash(encoded)
    except InvalidHashError:
        return True


def random_token(size: int = 32) -> str:
    return secrets.token_urlsafe(size)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def secure_equal(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def utcnow() -> datetime:
    return datetime.now(UTC)


def _decode_master_key(encoded: str | None) -> bytes:
    if not encoded:
        raise RuntimeError("REINF_SECRETS_KEY is required for encrypted company certificates")
    try:
        key = base64.urlsafe_b64decode(encoded.encode("ascii"))
    except (ValueError, UnicodeError) as exc:
        raise RuntimeError("REINF_SECRETS_KEY is not valid URL-safe base64") from exc
    if len(key) != 32:
        raise RuntimeError("REINF_SECRETS_KEY must decode to exactly 32 bytes")
    return key


def encrypt_secret(value: bytes, master_key: str | None, *, context: bytes) -> bytes:
    nonce = secrets.token_bytes(12)
    encrypted = AESGCM(_decode_master_key(master_key)).encrypt(nonce, value, context)
    return nonce + encrypted


def decrypt_secret(value: bytes, master_key: str | None, *, context: bytes) -> bytes:
    if len(value) < 29:
        raise RuntimeError("encrypted secret is invalid")
    return AESGCM(_decode_master_key(master_key)).decrypt(value[:12], value[12:], context)


def generate_master_key() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")

