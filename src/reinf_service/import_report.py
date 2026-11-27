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

    sheet = workbook.create_sheet("Não importadas")
    headers = ["Linha da planilha", *[label for _key, label in REPORT_FIELDS], "Situação", "Motivo"]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = bold
        cell.fill = header_fill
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
    entries.sort(key=lambda entry: (entry[0].get("row") is None, entry[0].get("row") or 0))
    for item, situation, reason in entries:
        data = item.get("data") or {}
        sheet.append(
            [item.get("row"), *[data.get(label, "") for _key, label in REPORT_FIELDS], situation, reason]
        )
    widths = [10, 12, 16, 20, 12, 14, 14, 14, 12, 14, 70]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[sheet.cell(1, index).column_letter].width = width
    for row in sheet.iter_rows(min_row=2):
        row[-1].alignment = Alignment(wrap_text=True, vertical="top")
    sheet.freeze_panes = "A2"
    if not entries:
        sheet.append(["—", *[""] * len(REPORT_FIELDS), "", "Todas as linhas foram importadas."])

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()
