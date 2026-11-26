from __future__ import annotations

import argparse
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import delete

from .db import Base, SessionLocal, engine
from .models import ReferenceCode


def _date(value) -> date | None:
    if value in (None, "", "-"):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    try:
        return date.fromisoformat(text)
    except ValueError:
        pass
    parts = text.split("/")
    if len(parts) == 3:
        day, month, year = (int(part) for part in parts)
        return date(year, month, day)
    raise ValueError(f"unsupported date: {value!r}")


def import_table(path: Path, event_type: str, version: str, replace: bool = False) -> int:
    workbook = load_workbook(path, read_only=True, data_only=True)
    sheet = workbook.active
    rows = sheet.iter_rows(values_only=True)
    header = [str(value).strip() if value is not None else "" for value in next(rows)]
    indices = {name: index for index, name in enumerate(header)}
    classification_index = indices.get("Classificação tributária 85")
    required = [
        "Cód. da natureza do rendimento",
        "Natureza de rendimento",
        "Residência fiscal no exterior",
        "Tributo",
        "Código de receita",
        "Período de apuração",
        "Início da vigência",
        "Fim da vigência",
    ]
    missing = [name for name in required if name not in indices]
    if missing:
        raise ValueError(f"missing columns: {', '.join(missing)}")

    imported = 0
    with SessionLocal() as session:
        if replace:
            session.execute(delete(ReferenceCode).where(ReferenceCode.event_type == event_type))
        for row in rows:
            nature_code = row[indices[required[0]]]
            if nature_code is None:
                continue
            valid_from = _date(row[indices[required[6]]])
            if valid_from is None:
                continue
            abroad = str(row[indices[required[2]]]).strip().lower() in {"sim", "s", "true", "1"}
            session.add(
                ReferenceCode(
                    event_type=event_type,
                    nature_code=str(nature_code).strip().zfill(5),
                    description=str(row[indices[required[1]]]).strip(),
                    resident_abroad=abroad,
                    tax=str(row[indices[required[3]]]).strip(),
                    tax_classification=(
                        str(row[classification_index]).strip()
                        if classification_index is not None
                        and row[classification_index] not in (None, "", "N/A")
                        else None
                    ),
                    revenue_code=str(row[indices[required[4]]]).strip().zfill(6),
                    assessment_period=str(row[indices[required[5]]]).strip(),
                    valid_from=valid_from,
                    valid_to=_date(row[indices[required[7]]]),
                    source_version=version,
                )
            )
            imported += 1
        session.commit()
    return imported


def run() -> None:
    parser = argparse.ArgumentParser(description="Importa tabelas editaveis da EFD-Reinf")
    parser.add_argument("event_type", choices=["R-4010", "R-4020"])
    parser.add_argument("xlsx", type=Path)
    parser.add_argument("--version", default="2026-08-21-NT04")
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    Base.metadata.create_all(bind=engine)
    count = import_table(args.xlsx, args.event_type, args.version, args.replace)
    print(f"Imported {count} {args.event_type} reference rows")


if __name__ == "__main__":
    run()
