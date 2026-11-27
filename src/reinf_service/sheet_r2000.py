"""Importação por planilha do R-2010 (serviços tomados) e do R-2020 (serviços prestados).

Uma linha por tipo de serviço de cada nota fiscal. As linhas são agrupadas em eventos
(estabelecimento + prestador/tomador na competência) e, dentro do evento, em notas
(série + número). Se uma linha de um evento tem erro, o evento inteiro fica de fora.
"""

from __future__ import annotations

import re
from collections import OrderedDict
from typing import Any

from .bulk_import import (
    ImportFormatError,
    _clean,
    _display,
    _identifier,
    _normalize_header,
    _simple_date,
    _simple_money,
    _simple_period,
)

# (chave, rótulo na planilha, obrigatória)
R2010_COLUMNS = [
    ("period", "Competência", True),
    ("contributor", "CNPJ do contribuinte", False),
    ("establishment", "Estabelecimento tomador (CNPJ ou CNO)", True),
    ("counterpart", "CNPJ do prestador", True),
    ("works", "Obra de construção civil", False),
    ("cprb", "Prestador na CPRB", False),
    ("series", "Série da nota", True),
    ("number", "Número da nota", True),
    ("issue_date", "Data de emissão", True),
    ("gross_amount", "Valor bruto da nota", True),
    ("service_type", "Tipo de serviço", True),
    ("base_amount", "Base da retenção", True),
    ("retention_amount", "Valor retido", True),
    ("additional_amount", "Adicional", False),
    ("observation", "Observação", False),
]
R2020_COLUMNS = [
    ("period", "Competência", True),
    ("establishment", "Estabelecimento prestador (CNPJ)", True),
    ("counterpart", "Tomador (CNPJ ou CNO)", True),
    ("works", "Obra de construção civil", False),
    ("series", "Série da nota", True),
    ("number", "Número da nota", True),
    ("issue_date", "Data de emissão", True),
    ("gross_amount", "Valor bruto da nota", True),
    ("service_type", "Tipo de serviço", True),
    ("base_amount", "Base da retenção", True),
    ("retention_amount", "Valor retido", True),
    ("additional_amount", "Adicional", False),
    ("observation", "Observação", False),
]
SHEETS = {"R-2010": R2010_COLUMNS, "R-2020": R2020_COLUMNS}
WORKS = {"0": 0, "nao": 0, "nao_e_obra": 0, "1": 1, "terceiros": 1, "obra_de_terceiros": 1,
         "2": 2, "propria": 2, "obra_propria": 2}
YES_NO = {"0": 0, "nao": 0, "n": 0, "1": 1, "sim": 1, "s": 1}


def _rows(sheet, columns) -> list[tuple[int, dict[str, Any]]]:
    by_label = {_normalize_header(label): key for key, label, _ in columns}
    required = {key for key, _label, needed in columns if needed}
    headers: list[str] | None = None
    output = []
    for row_number, values in enumerate(sheet.iter_rows(values_only=True), start=1):
        if headers is None:
            normalized = [by_label.get(_normalize_header(value), "") for value in values]
            if required.issubset(set(normalized)):
                headers = normalized
            continue
        record = {key: _clean(value) for key, value in zip(headers, values) if key}
        if any(value is not None for value in record.values()):
            output.append((row_number, record))
    if headers is None:
        raise ImportFormatError(f"a aba {sheet.title} não contém as colunas do modelo")
    return output


def _registration(value: Any, label: str) -> tuple[int, str]:
    number = _identifier(value) or ""
    if re.fullmatch(r"[0-9A-Z]{14}", number):
        return 1, number
    if re.fullmatch(r"[0-9]{12}", number):
        return 4, number
    raise ImportFormatError(f"{label} deve ter 14 posições (CNPJ) ou 12 dígitos (CNO)")


def _choice(value: Any, options: dict[str, int], label: str, default: int = 0) -> int:
    text = _normalize_header(_display(value))
    if not text:
        return default
    if text not in options:
        raise ImportFormatError(f"{label} inválido: {_display(value)}")
    return options[text]


def parse_r2000_sheet(sheet, event_type: str) -> dict:
    """Devolve {"records", "errors", "rows", "briefs", "record_rows"} para a aba."""
    columns = SHEETS[event_type]
    labels = [(key, label) for key, label, _ in columns]
    events: OrderedDict[tuple, dict] = OrderedDict()
    group_rows: dict[tuple, list[int]] = {}
    failed: dict[tuple, int] = {}
    result = {"records": [], "errors": [], "rows": {}, "briefs": {}, "record_rows": {}}

    for row_number, record in _rows(sheet, columns):
        result["rows"][row_number] = {label: _display(record.get(key)) for key, label in labels}
        result["briefs"][row_number] = {
            "document": _display(record.get("counterpart")),
            "period": _display(record.get("period")),
            "amount": _display(record.get("gross_amount")),
        }
        key = None
        try:
            period = _simple_period(record.get("period"))
            establishment_type, establishment = _registration(
                record.get("establishment"), columns[2 if event_type == "R-2010" else 1][1]
            )
            if event_type == "R-2020" and establishment_type != 1:
                raise ImportFormatError("o estabelecimento prestador precisa ser um CNPJ")
            if event_type == "R-2010":
                counterpart = _identifier(record.get("counterpart")) or ""
                if not re.fullmatch(r"[0-9A-Z]{14}", counterpart):
                    raise ImportFormatError("CNPJ do prestador deve ter 14 posições")
                counterpart_type = 1
            else:
                counterpart_type, counterpart = _registration(record.get("counterpart"), "tomador")
            key = (period, establishment, counterpart)
            contributor = _identifier(record.get("contributor")) if event_type == "R-2010" else None
            if not contributor:
                if establishment_type != 1:
                    raise ImportFormatError("com estabelecimento CNO, informe o CNPJ do contribuinte")
                contributor = establishment[:8]
            contributor = contributor[:8] if len(contributor) == 14 else contributor
            works = _choice(record.get("works"), WORKS, "obra de construção civil")
            cprb = _choice(record.get("cprb"), YES_NO, "prestador na CPRB") if event_type == "R-2010" else 0
            series = _display(record.get("series"))
            number = _display(record.get("number"))
            if not series or not number:
                raise ImportFormatError("série e número da nota são obrigatórios")
            issue_date = _simple_date(record.get("issue_date"))
            if issue_date.strftime("%Y-%m") != period:
                raise ImportFormatError("data de emissão deve pertencer à competência informada")
            gross = _simple_money(record.get("gross_amount"), "valor bruto da nota", required=True)
            service_type = _identifier(record.get("service_type")) or ""
            if not re.fullmatch(r"[0-9]{9}", service_type):
                raise ImportFormatError("tipo de serviço deve ter 9 dígitos (Tabela 06)")
            base = _simple_money(record.get("base_amount"), "base da retenção", required=True)
            retention = _simple_money(record.get("retention_amount"), "valor retido", required=True)
            additional = _simple_money(record.get("additional_amount"), "adicional")
            observation = _display(record.get("observation")) or None

            event = events.get(key)
            if event is None:
                payload = {
                    "external_id": f"{event_type.replace('-', '')}-{period.replace('-', '')}-{establishment}-{counterpart}"[:100],
                    "identity": {"environment": 2, "period": period, "rectification": 1},
                    "contributor": {"registration_type": 1 if len(contributor) in (8, 14) else 2, "registration_number": contributor},
                    "works_indicator": works,
                    "invoices": [],
                }
                if event_type == "R-2010":
                    payload["establishment"] = {"registration_type": establishment_type, "registration_number": establishment}
                    payload["provider_cnpj"] = counterpart
                    payload["cprb"] = cprb
                else:
                    payload["establishment_cnpj"] = establishment
                    payload["taker"] = {"registration_type": counterpart_type, "registration_number": counterpart}
                event = events[key] = {"first_row": row_number, "payload": payload, "invoices": {}}
            invoice = event["invoices"].get((series, number))
            if invoice is None:
                invoice = {"series": series, "number": number, "issue_date": issue_date.isoformat(),
                           "gross_amount": gross, "services": []}
                if observation:
                    invoice["observation"] = observation
                event["invoices"][(series, number)] = invoice
                event["payload"]["invoices"].append(invoice)
            elif invoice["gross_amount"] != gross or invoice["issue_date"] != issue_date.isoformat():
                raise ImportFormatError(
                    f"a nota {series}/{number} aparece em outra linha com data ou valor bruto diferente"
                )
            if len(invoice["services"]) >= 9:
                raise ImportFormatError(f"a nota {series}/{number} passou de 9 tipos de serviço")
            service = {"service_type": service_type, "base_amount": base, "retention_amount": retention}
            if additional is not None:
                service["additional_amount"] = additional
            invoice["services"].append(service)
        except ImportFormatError as exc:
            result["errors"].append({"row": row_number, "message": str(exc)})
            if key is not None:
                failed.setdefault(key, row_number)
            continue
        group_rows.setdefault(key, []).append(row_number)

    for key, bad_row in failed.items():
        if key in events:
            del events[key]
            for row_number in group_rows.get(key, []):
                result["errors"].append({
                    "row": row_number,
                    "message": f"não importada porque a linha {bad_row}, do mesmo evento, tem erro "
                               "(o evento precisa de todas as notas)",
                })
    result["errors"].sort(key=lambda item: item["row"])
    for key, event in events.items():
        result["records"].append((event["first_row"], event_type, event["payload"]))
        result["record_rows"][event["payload"]["external_id"]] = group_rows[key]
    return result
