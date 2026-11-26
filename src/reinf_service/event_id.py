from __future__ import annotations

import re
from datetime import datetime

NON_ALNUM = re.compile(r"[^0-9A-Z]")


def normalize_registration(value: str) -> str:
    normalized = NON_ALNUM.sub("", value.upper())
    if not normalized:
        raise ValueError("registration number cannot be empty")
    return normalized


def generate_event_xml_id(
    registration_type: int,
    registration_number: str,
    generated_at: datetime,
    sequence: int,
) -> str:
    if registration_type not in (1, 2):
        raise ValueError("registration_type must be 1 (CNPJ) or 2 (CPF)")
    if not 1 <= sequence <= 99999:
        raise ValueError("sequence must be between 1 and 99999")

    number = normalize_registration(registration_number)
    if len(number) > 14:
        raise ValueError("registration_number must have at most 14 characters")
    padded = number.ljust(14, "0")
    result = f"ID{registration_type}{padded}{generated_at:%Y%m%d%H%M%S}{sequence:05d}"
    if len(result) != 36:
        raise AssertionError("EFD-Reinf event id must have 36 characters")
    return result
