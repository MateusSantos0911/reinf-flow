from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from reinf_service import reference_import
from reinf_service.db import Base
from reinf_service.models import ReferenceCode

TABLES = Path(__file__).resolve().parents[1] / "tabelas"


def _import(monkeypatch, event_type: str) -> list[ReferenceCode]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(reference_import, "SessionLocal", factory)
    reference_import.import_table(
        TABLES / f"EFD-REINF - Tabela {event_type}.xlsx", event_type, "2026-08-21-NT04"
    )
    with factory() as session:
        return list(session.scalars(select(ReferenceCode)))


def test_nt_04_2026_nature_11009_is_in_r4010(monkeypatch):
    rows = [row for row in _import(monkeypatch, "R-4010") if row.nature_code == "11009"]
    assert sorted((row.tax, row.revenue_code) for row in rows) == [
        ("IRPF", "047305"),
        ("IRPF", "189502"),
        ("RRA", "188904"),
    ]
    assert all(str(row.valid_from) == "2024-01-01" for row in rows)


def test_nt_04_2026_nature_11009_is_in_r4020_and_classification_is_read(monkeypatch):
    rows = _import(monkeypatch, "R-4020")
    nature = [row for row in rows if row.nature_code == "11009"]
    assert sorted(row.revenue_code for row in nature) == ["047305", "189502"]
    # The "Classificação tributária 85" column used to be ignored by a broken header name.
    assert any(row.tax_classification for row in rows)


def test_nt_04_2026_codes_are_in_table_01():
    sheet = load_workbook(TABLES / "EFD-REINF - Tabela 01.xlsx", read_only=True).active
    rows = {row[1]: row for row in sheet.iter_rows(min_row=2, values_only=True)}
    assert rows["11009"][10] == "PF/PJ"
    assert rows["11009"][12] == "01/01/2024"
    assert rows["20011"][12] == "01/10/2026"
