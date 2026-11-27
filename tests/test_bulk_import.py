import io
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from reinf_service.bulk_import import ImportFormatError, parse_import
from reinf_service.event_schemas import R4010Request

TEMPLATE = (
    Path(__file__).parents[1]
    / "src"
    / "reinf_service"
    / "static"
    / "modelo-importacao-efd-reinf.xlsx"
)


def _filled_simple_workbook(rows: list[list]) -> bytes:
    workbook = load_workbook(TEMPLATE)
    sheet = workbook["R-4010"]
    for row_number, values in enumerate(rows, start=6):
        for column, value in enumerate(values, start=1):
            sheet.cell(row=row_number, column=column, value=value)
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def test_official_template_is_simple_and_blank():
    workbook = load_workbook(TEMPLATE, read_only=True, data_only=True)
    assert workbook.sheetnames == ["R-4010", "R-2010", "R-2020", "Instruções"]
    assert [workbook["R-4010"].cell(1, column).value for column in range(1, 9)] == [
        "Competência",
        "CPF do beneficiário",
        "CNPJ do estabelecimento",
        "Natureza do rendimento",
        "Data do pagamento",
        "Rendimento bruto",
        "Rendimento tributável",
        "IR retido",
    ]
    instructions = [row[0] for row in workbook["Instruções"].iter_rows(values_only=True)]
    assert {"Aba R-4010", "Aba R-2010", "Aba R-2020"} <= set(instructions)
    assert "CNPJ do prestador" in instructions and "Tomador (CNPJ ou CNO)" in instructions
    assert TEMPLATE.stat().st_size < 15_000
    assert parse_import(TEMPLATE.read_bytes(), TEMPLATE.name) == []


def test_simple_r4010_groups_payments_and_derives_fixed_fields():
    data = _filled_simple_workbook(
        [
            ["02/2025", "12345678909", "12345678000199", "10011", date(2025, 2, 10), "10.000", "8.000,50", "123,45"],
            ["2025-02", "12345678909", "12345678000199", "10011", date(2025, 2, 28), 500, 500, 0],
        ]
    )
    records = parse_import(data, "r4010.xlsx")
    assert len(records) == 1
    row_number, event_type, payload = records[0]
    assert row_number == 6
    assert event_type == "R-4010"
    assert payload["identity"] == {"environment": 2, "period": "2025-02", "rectification": 1}
    assert payload["contributor"]["registration_number"] == "12345678"
    assert payload["establishment"]["registration_number"] == "12345678000199"
    assert payload["beneficiary_cpf"] == "12345678909"
    assert len(payload["payments"]) == 2
    assert payload["payments"][0]["gross_amount"] == Decimal(10000)
    assert payload["payments"][0]["taxable_amount"] == Decimal("8000.50")
    assert payload["payments"][0]["income_tax_amount"] == Decimal("123.45")
    R4010Request.model_validate(payload)


def test_simple_r4010_requires_taxable_income_when_ir_is_present():
    data = _filled_simple_workbook(
        [["02/2025", "12345678909", "12345678000199", "10011", date(2025, 2, 28), 10000, None, 10]]
    )
    with pytest.raises(ImportFormatError, match="rendimento tributável é obrigatório"):
        parse_import(data, "r4010.xlsx")


def test_simple_r4010_rejects_payment_outside_period():
    data = _filled_simple_workbook(
        [["02/2025", "12345678909", "12345678000199", "10011", date(2025, 3, 1), 10000, None, None]]
    )
    with pytest.raises(ImportFormatError, match="deve pertencer à competência"):
        parse_import(data, "r4010.xlsx")


def test_csv_groups_multiple_payments_by_external_id():
    csv_data = b"""external_id;event_type;period;environment;contributor_number;establishment_number;beneficiary_document;nature_code;payment_date;gross_amount
CSV-1;R-4010;2026-08;2;12345678;12345678000199;12345678901;10002;2026-08-01;100.00
CSV-1;R-4010;2026-08;2;12345678;12345678000199;12345678901;10002;2026-08-02;200.00
"""
    records = parse_import(csv_data, "pagamentos.csv")
    assert len(records) == 1
    assert len(records[0][2]["payments"]) == 2
    R4010Request.model_validate(records[0][2])
