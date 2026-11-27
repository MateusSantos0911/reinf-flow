from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
import zipfile
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from openpyxl import load_workbook

PAYMENT_COLUMNS = [
    "external_id",
    "payment_id",
    "nature_code",
    "payment_date",
    "payroll_competence",
    "thirteenth_salary",
    "gross_amount",
    "taxable_amount",
    "income_tax_amount",
    "aggregated_tax_base",
    "aggregated_tax_amount",
    "csll_base",
    "csll_amount",
    "cofins_base",
    "cofins_amount",
    "pis_pasep_base",
    "pis_pasep_amount",
    "accounting_date",
    "observation",
    "payment_advanced_json",
]

SIMPLE_SHEET_NAMES = {"R-4010", "R4010"}
SIMPLE_HEADER_ALIASES = {
    "competencia": "period",
    "cpf_beneficiario": "beneficiary_cpf",
    "cpf_do_beneficiario": "beneficiary_cpf",
    "cnpj_estabelecimento": "establishment_number",
    "cnpj_do_estabelecimento": "establishment_number",
    "estabelecimento": "establishment_number",
    "natureza_rendimento": "nature_code",
    "natureza_do_rendimento": "nature_code",
    "natureza_pagamento": "nature_code",
    "data_pagamento": "payment_date",
    "data_do_pagamento": "payment_date",
    "rendimento_bruto": "gross_amount",
    "rendimento_tributavel": "taxable_amount",
    "ir_retido": "income_tax_amount",
    "imposto_renda_retido": "income_tax_amount",
}
SIMPLE_HEADERS = {
    "period",
    "beneficiary_cpf",
    "establishment_number",
    "nature_code",
    "payment_date",
    "gross_amount",
    "taxable_amount",
    "income_tax_amount",
}


class ImportFormatError(ValueError):
    pass


def _clean(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        return value or None
    if isinstance(value, datetime):
        return value.date()
    return value


def _number(value: Any, default: int | None = None) -> int | None:
    value = _clean(value)
    if value is None:
        return default
    return int(value)


def _identifier(value: Any) -> str | None:
    value = _clean(value)
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return "".join(character for character in str(value).upper() if character.isalnum())


def _normalize_header(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(character for character in text if not unicodedata.combining(character))
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _simple_period(value: Any) -> str:
    value = _clean(value)
    if isinstance(value, date):
        return value.strftime("%Y-%m")
    text = str(value or "").strip()
    if match := re.fullmatch(r"(20[1-9][0-9])[-/](0[1-9]|1[0-2])", text):
        return f"{match.group(1)}-{match.group(2)}"
    if match := re.fullmatch(r"(0[1-9]|1[0-2])[-/](20[1-9][0-9])", text):
        return f"{match.group(2)}-{match.group(1)}"
    raise ImportFormatError("competência deve estar no formato MM/AAAA ou AAAA-MM")


def _simple_date(value: Any) -> date:
    value = _clean(value)
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    try:
        if re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", text):
            day, month, year = (int(part) for part in text.split("/"))
            return date(year, month, day)
        return date.fromisoformat(text)
    except ValueError as exc:
        raise ImportFormatError("data do pagamento deve ser uma data válida") from exc


def _simple_money(value: Any, label: str, *, required: bool = False) -> Decimal | None:
    value = _clean(value)
    if value is None:
        if required:
            raise ImportFormatError(f"{label} é obrigatório")
        return None
    if isinstance(value, bool):
        raise ImportFormatError(f"{label} deve ser um valor monetário")
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    text = str(value).strip().replace("R$", "").replace(" ", "")
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".")
    elif "," in text:
        text = text.replace(",", ".")
    elif re.fullmatch(r"[0-9]{1,3}(\.[0-9]{3})+", text):
        text = text.replace(".", "")
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ImportFormatError(f"{label} deve ser um valor monetário") from exc


def _simple_sheet_rows(sheet) -> list[tuple[int, dict[str, Any]]]:
    header_row = None
    headers: list[str] = []
    for row_number, values in enumerate(sheet.iter_rows(values_only=True), start=1):
        normalized = [SIMPLE_HEADER_ALIASES.get(_normalize_header(value), "") for value in values]
        if SIMPLE_HEADERS.issubset(set(normalized)):
            header_row = row_number
            headers = normalized
            break
    if header_row is None:
        raise ImportFormatError(
            "a aba R-4010 não contém as oito colunas do modelo simplificado"
        )
    output = []
    for row_number, values in enumerate(
        sheet.iter_rows(min_row=header_row + 1, values_only=True), start=header_row + 1
    ):
        record = {header: _clean(value) for header, value in zip(headers, values) if header}
        if any(value is not None for value in record.values()):
            output.append((row_number, record))
    return output


def _display(value: Any) -> str:
    """Valor da célula como texto, para o relatório de importação."""
    value = _clean(value)
    if value is None:
        return ""
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    return str(value)


REPORT_FIELDS = [
    ("period", "Competência"),
    ("beneficiary_cpf", "CPF do beneficiário"),
    ("establishment_number", "CNPJ do estabelecimento"),
    ("nature_code", "Natureza do rendimento"),
    ("payment_date", "Data do pagamento"),
    ("gross_amount", "Rendimento bruto"),
    ("taxable_amount", "Rendimento tributável"),
    ("income_tax_amount", "IR retido"),
]


@dataclass
class ImportOutcome:
    """Resultado linha a linha: eventos válidos, linhas recusadas e os dados de cada linha."""

    records: list[tuple[int, str, dict]] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    rows: dict = field(default_factory=dict)
    # Preenchidos na junção das abas (parse_import_detailed): chaves (aba, linha).
    briefs: dict = field(default_factory=dict)
    record_rows: dict = field(default_factory=dict)


def _parse_simple_r4010_detailed(sheet) -> ImportOutcome:
    outcome = ImportOutcome()
    events: OrderedDict[tuple[str, str, str], tuple[int, str, dict]] = OrderedDict()
    group_rows: dict[tuple[str, str, str], list[int]] = {}
    failed_groups: dict[tuple[str, str, str], int] = {}
    for row_number, record in _simple_sheet_rows(sheet):
        outcome.rows[row_number] = {
            label: _display(record.get(key)) for key, label in REPORT_FIELDS
        }
        cpf = _identifier(record.get("beneficiary_cpf"))
        establishment = _identifier(record.get("establishment_number"))
        try:
            period = _simple_period(record.get("period"))
        except ImportFormatError:
            period = None
        key = (period, establishment, cpf) if period and cpf and establishment else None
        try:
            if period is None:
                _simple_period(record.get("period"))
            nature_code = _identifier(record.get("nature_code"))
            payment_date = _simple_date(record.get("payment_date"))
            gross_amount = _simple_money(
                record.get("gross_amount"), "rendimento bruto", required=True
            )
            taxable_amount = _simple_money(
                record.get("taxable_amount"), "rendimento tributável"
            )
            income_tax_amount = _simple_money(record.get("income_tax_amount"), "IR retido")
            if not cpf or not re.fullmatch(r"[0-9]{11}", cpf):
                raise ImportFormatError("CPF do beneficiário deve ter 11 dígitos")
            if not establishment or not re.fullmatch(r"[0-9A-Z]{14}", establishment):
                raise ImportFormatError("CNPJ do estabelecimento deve ter 14 posições")
            if not nature_code or not re.fullmatch(r"[0-9]{5}", nature_code):
                raise ImportFormatError("natureza do rendimento deve ter 5 dígitos")
            if payment_date.strftime("%Y-%m") != period:
                raise ImportFormatError(
                    "data do pagamento deve pertencer à competência informada"
                )
            if income_tax_amount is not None and taxable_amount is None:
                raise ImportFormatError(
                    "rendimento tributável é obrigatório quando houver IR retido"
                )
        except ImportFormatError as exc:
            outcome.errors.append({"row": row_number, "message": str(exc)})
            if key is not None:
                failed_groups.setdefault(key, row_number)
            continue

        group_rows.setdefault(key, []).append(row_number)
        if key not in events:
            external_id = f"R4010-{period.replace('-', '')}-{establishment}-{cpf}"
            events[key] = (
                row_number,
                "R-4010",
                {
                    "external_id": external_id,
                    "identity": {"environment": 2, "period": period, "rectification": 1},
                    "contributor": {
                        "registration_type": 1,
                        "registration_number": establishment[:8],
                    },
                    "establishment": {
                        "registration_type": 1,
                        "registration_number": establishment,
                    },
                    "beneficiary_cpf": cpf,
                    "payments": [],
                },
            )
        payment = {
            "payment_id": f"LINHA-{row_number}",
            "nature_code": nature_code,
            "payment_date": payment_date.isoformat(),
            "gross_amount": gross_amount,
        }
        if taxable_amount is not None:
            payment["taxable_amount"] = taxable_amount
        if income_tax_amount is not None:
            payment["income_tax_amount"] = income_tax_amount
        events[key][2]["payments"].append(payment)

    # Um evento R-4010 reúne todos os pagamentos do beneficiário na competência. Se uma linha
    # do grupo tem erro, o grupo inteiro fica de fora para não enviar um evento incompleto.
    for key, bad_row in failed_groups.items():
        if key in events:
            del events[key]
            for row_number in group_rows.get(key, []):
                outcome.errors.append(
                    {
                        "row": row_number,
                        "message": (
                            f"não importada porque a linha {bad_row}, do mesmo beneficiário "
                            "e competência, tem erro (o evento precisa de todos os pagamentos)"
                        ),
                    }
                )
    outcome.errors.sort(key=lambda item: item["row"])
    outcome.records = list(events.values())
    return outcome


def _parse_simple_r4010(sheet) -> list[tuple[int, str, dict]]:
    outcome = _parse_simple_r4010_detailed(sheet)
    if outcome.errors:
        first = outcome.errors[0]
        raise ImportFormatError(f"R-4010 linha {first['row']}: {first['message']}")
    return outcome.records

def _json_object(value: Any, label: str) -> dict:
    value = _clean(value)
    if value is None:
        return {}
    try:
        parsed = json.loads(str(value))
    except json.JSONDecodeError as exc:
        raise ImportFormatError(f"{label} contains invalid JSON: {exc.msg}") from exc
    if not isinstance(parsed, dict):
        raise ImportFormatError(f"{label} must contain a JSON object")
    return parsed


def _sheet_rows(sheet) -> list[tuple[int, dict[str, Any]]]:
    rows = sheet.iter_rows(values_only=True)
    try:
        headers = [str(value).strip() if value is not None else "" for value in next(rows)]
    except StopIteration:
        return []
    output = []
    for row_number, values in enumerate(rows, start=2):
        record = {header: _clean(value) for header, value in zip(headers, values) if header}
        if any(value is not None for value in record.values()):
            output.append((row_number, record))
    return output


def _csv_rows(data: bytes) -> list[tuple[int, dict[str, Any]]]:
    text = data.decode("utf-8-sig")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    return [
        (row_number, {key.strip(): _clean(value) for key, value in row.items() if key})
        for row_number, row in enumerate(reader, start=2)
        if any(_clean(value) is not None for value in row.values())
    ]


def _build_payload(record: dict[str, Any]) -> tuple[str, dict]:
    event_type = str(record.get("event_type") or "").upper().replace("_", "-")
    if event_type not in {"R-4010", "R-4020"}:
        raise ImportFormatError("event_type must be R-4010 or R-4020")
    external_id = _clean(record.get("external_id"))
    if not external_id:
        raise ImportFormatError("external_id is required")
    contributor_number = _identifier(record.get("contributor_number"))
    establishment_number = _identifier(record.get("establishment_number"))
    if not contributor_number or not establishment_number:
        raise ImportFormatError("contributor_number and establishment_number are required")
    payload = {
        "external_id": str(external_id),
        "identity": {
            "environment": _number(record.get("environment"), 2),
            "period": str(record.get("period") or ""),
            "rectification": _number(record.get("rectification"), 1),
        },
        "contributor": {
            "registration_type": _number(record.get("contributor_type"), 1),
            "registration_number": contributor_number,
        },
        "establishment": {
            "registration_type": _number(record.get("establishment_type"), 1),
            "registration_number": establishment_number,
        },
        "beneficiary_name": _clean(record.get("beneficiary_name")),
        "additional_event_id": _clean(record.get("additional_event_id")),
        "payments": [],
    }
    previous_receipt = _clean(record.get("previous_receipt"))
    legal_nature = _identifier(record.get("legal_nature"))
    if previous_receipt:
        payload["identity"]["previous_receipt"] = str(previous_receipt)
    if legal_nature:
        payload["contributor"]["legal_nature"] = legal_nature
    beneficiary_document = _identifier(record.get("beneficiary_document"))
    if event_type == "R-4010":
        payload["beneficiary_cpf"] = beneficiary_document
    else:
        payload["beneficiary_cnpj"] = beneficiary_document
        exempt = _number(record.get("exempt_or_immune"))
        if exempt is not None:
            payload["exempt_or_immune"] = exempt
    payload.update(_json_object(record.get("event_advanced_json"), "event_advanced_json"))
    return event_type, payload


def _build_payment(record: dict[str, Any], event_type: str) -> dict:
    nature_code = _identifier(record.get("nature_code"))
    payment_date = _clean(record.get("payment_date"))
    if not nature_code or payment_date is None:
        raise ImportFormatError("nature_code and payment_date are required in Pagamentos")
    fields = PAYMENT_COLUMNS[1:-1]
    payment = {
        key: _clean(record.get(key))
        for key in fields
        if _clean(record.get(key)) is not None
    }
    payment["nature_code"] = nature_code
    if isinstance(payment_date, date):
        payment["payment_date"] = payment_date.isoformat()
    payment.update(_json_object(record.get("payment_advanced_json"), "payment_advanced_json"))
    allowed_pf = {
        "payment_id",
        "nature_code",
        "payment_date",
        "payroll_competence",
        "thirteenth_salary",
        "gross_amount",
        "taxable_amount",
        "income_tax_amount",
        "accounting_date",
        "observation",
    }
    if event_type == "R-4010":
        payment = {key: value for key, value in payment.items() if key in allowed_pf or key not in fields}
    else:
        payment.pop("payroll_competence", None)
        payment.pop("thirteenth_salary", None)
        payment.pop("taxable_amount", None)
    return payment


def _sheet_name(name: str) -> str | None:
    compact = name.upper().replace(" ", "").replace("-", "")
    return {"R4010": "R-4010", "R2010": "R-2010", "R2020": "R-2020"}.get(compact)


def parse_import_detailed(data: bytes, filename: str) -> ImportOutcome:
    """Lê as abas R-4010, R-2010 e R-2020 e recusa só as linhas com erro (com aba e linha)."""
    if not filename.lower().endswith(".xlsx"):
        return ImportOutcome(records=parse_import(data, filename))
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except (zipfile.BadZipFile, OSError, KeyError, ValueError) as exc:
        raise ImportFormatError("o arquivo não é uma planilha XLSX válida") from exc
    sheets = [(name, _sheet_name(name)) for name in workbook.sheetnames if _sheet_name(name)]
    if not sheets:
        return ImportOutcome(records=parse_import(data, filename))

    from .sheet_r2000 import parse_r2000_sheet

    merged = ImportOutcome()
    for name, event_type in sheets:
        if event_type == "R-4010":
            part = _parse_simple_r4010_detailed(workbook[name])
            briefs = {
                row: {
                    "document": data_row.get("CPF do beneficiário", ""),
                    "period": data_row.get("Competência", ""),
                    "amount": data_row.get("Rendimento bruto", ""),
                }
                for row, data_row in part.rows.items()
            }
            record_rows = {
                payload["external_id"]: [
                    int(item["payment_id"].split("-", 1)[1]) for item in payload["payments"]
                ]
                for _first, _type, payload in part.records
            }
            part = {"records": part.records, "errors": part.errors, "rows": part.rows,
                    "briefs": briefs, "record_rows": record_rows}
        else:
            part = parse_r2000_sheet(workbook[name], event_type)
        merged.records.extend(part["records"])
        merged.errors.extend({**item, "sheet": event_type} for item in part["errors"])
        merged.rows.update({(event_type, row): value for row, value in part["rows"].items()})
        merged.briefs.update({(event_type, row): value for row, value in part["briefs"].items()})
        merged.record_rows.update(
            {external_id: (event_type, rows) for external_id, rows in part["record_rows"].items()}
        )
    return merged

def parse_import(data: bytes, filename: str) -> list[tuple[int, str, dict]]:
    if filename.lower().endswith(".csv"):
        event_rows = _csv_rows(data)
        payment_rows = event_rows
    elif filename.lower().endswith(".xlsx"):
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        simple_sheet = next(
            (name for name in workbook.sheetnames if name.upper().replace(" ", "") in SIMPLE_SHEET_NAMES),
            None,
        )
        if simple_sheet:
            return _parse_simple_r4010(workbook[simple_sheet])
        if "Eventos" not in workbook.sheetnames or "Pagamentos" not in workbook.sheetnames:
            raise ImportFormatError(
                "the workbook must contain R-4010 or the legacy Eventos and Pagamentos sheets"
            )
        event_rows = _sheet_rows(workbook["Eventos"])
        payment_rows = _sheet_rows(workbook["Pagamentos"])
    else:
        raise ImportFormatError("only .xlsx and .csv files are supported")

    events: OrderedDict[str, tuple[int, str, dict]] = OrderedDict()
    for row_number, record in event_rows:
        if not _clean(record.get("external_id")):
            continue
        event_type, payload = _build_payload(record)
        external_id = payload["external_id"]
        if external_id in events:
            if filename.lower().endswith(".csv"):
                continue
            raise ImportFormatError(f"duplicate external_id in Eventos: {external_id}")
        events[external_id] = (row_number, event_type, payload)

    for row_number, record in payment_rows:
        external_id = str(record.get("external_id") or "").strip()
        if not external_id:
            continue
        if external_id not in events:
            raise ImportFormatError(
                f"Pagamentos row {row_number} references unknown external_id {external_id}"
            )
        _, event_type, payload = events[external_id]
        payload["payments"].append(_build_payment(record, event_type))
    return list(events.values())
