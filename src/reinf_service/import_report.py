"""Relatório da importação: quem não entrou e por quê (Excel gerado na hora, nada fica salvo)."""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .bulk_import import REPORT_FIELDS

BRASILIA = timezone(timedelta(hours=-3))
STATUS_NAMES = {
    "generated": "aguardando assinatura",
    "signed": "assinado",
    "batched": "em lote",
    "submitted": "transmitido",
    "processing": "processando",
    "accepted": "aceito",
    "rejected": "rejeitado",
    "technical_error": "erro técnico",
}


def build_import_report(
    filename: str, rows_read: int | None, imported_events: int, errors: list[dict], existing: list[dict]
) -> bytes:
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Resumo"
    bold = Font(bold=True)
    header_fill = PatternFill("solid", fgColor="E6EFF5")
    now = datetime.now(BRASILIA).strftime("%d/%m/%Y %H:%M")
    rejected_rows = sorted({item.get("row") for item in errors if item.get("row") is not None})
    existing_rows = sorted({item.get("row") for item in existing if item.get("row") is not None})
    summary.append(["Relatório de importação — Reinf Flow"])
    summary["A1"].font = Font(bold=True, size=13)
    for label, value in [
        ("Arquivo", filename or "—"),
        ("Gerado em", now),
        ("Linhas lidas", rows_read if rows_read is not None else "—"),
        ("Eventos importados", imported_events),
        ("Linhas recusadas (com erro)", len(rejected_rows)),
        ("Linhas já importadas antes (ignoradas)", len(existing_rows)),
    ]:
        summary.append([label, value])
        summary.cell(summary.max_row, 1).font = bold
    summary.column_dimensions["A"].width = 40
    summary.column_dimensions["B"].width = 40

    entries = [(item, "Recusada", item.get("message", "")) for item in errors] + [
        (
            item,
            "Já importada",
            (
                "já foi importada antes (evento "
                f"{STATUS_NAMES.get(item.get('status'), item.get('status') or '—')}); "
                "não foi duplicada"
            ),
        )
        for item in existing
    ]
    by_sheet: dict[str, list] = {}
    for entry in entries:
        by_sheet.setdefault(entry[0].get("sheet") or "R-4010", []).append(entry)
    if not by_sheet:
        sheet = workbook.create_sheet("Não importadas")
        sheet.append(["Todas as linhas foram importadas."])
    for sheet_name in sorted(by_sheet):
        items = sorted(by_sheet[sheet_name], key=lambda entry: entry[0].get("row") or 0)
        labels = list(next((entry[0].get("data") for entry in items if entry[0].get("data")), {}) or [])
        if not labels and sheet_name == "R-4010":
            labels = [label for _key, label in REPORT_FIELDS]
        sheet = workbook.create_sheet(f"Não importadas {sheet_name}")
        sheet.append(["Linha da planilha", *labels, "Situação", "Motivo"])
        for cell in sheet[1]:
            cell.font = bold
            cell.fill = header_fill
        for item, situation, reason in items:
            data = item.get("data") or {}
            sheet.append([item.get("row"), *[data.get(label, "") for label in labels], situation, reason])
        for index in range(1, len(labels) + 4):
            sheet.column_dimensions[sheet.cell(1, index).column_letter].width = 16
        sheet.column_dimensions[sheet.cell(1, len(labels) + 3).column_letter].width = 70
        for row in sheet.iter_rows(min_row=2):
            row[-1].alignment = Alignment(wrap_text=True, vertical="top")
        sheet.freeze_panes = "A2"

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()
