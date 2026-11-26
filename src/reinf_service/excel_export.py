from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.table import Table, TableStyleInfo

from .models import Batch

LOCAL_TIMEZONE = ZoneInfo("America/Sao_Paulo")
STATUS_LABELS = {
    "draft": "Rascunho",
    "generated": "Aguardando assinatura",
    "signed": "Assinado",
    "queued": "Na fila",
    "batched": "Em lote",
    "submitted": "Transmitido",
    "processing": "Processando",
    "accepted": "Aceito",
    "rejected": "Rejeitado",
    "technical_error": "Erro técnico",
    "created": "Criado",
    "processed": "Processado",
    "partial": "ERRO",
    "active": "Ativo",
}


def _latest_receipt(event):
    receipts = sorted(event.receipts, key=lambda item: item.created_at, reverse=True)
    return receipts[0] if receipts else None


def _local_datetime(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(LOCAL_TIMEZONE).replace(tzinfo=None)


def _format_document(value: str | None) -> str | None:
    if not value:
        return None
    digits = "".join(character for character in str(value) if character.isdigit())
    if len(digits) == 11:
        return f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"
    if len(digits) == 14:
        return f"{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}"
    return str(value)


def _sum_payments(payments: list[dict], field: str) -> float | None:
    if not payments:
        return None
    total = Decimal(0)
    found = False
    for payment in payments:
        value = payment.get(field)
        if value in (None, ""):
            continue
        try:
            total += Decimal(str(value))
            found = True
        except (InvalidOperation, ValueError):
            continue
    return float(total) if found else None


def _filter_description(
    event_type: str | None,
    batch_status: str | None,
    period: str | None,
    receipt_mode: str | None,
) -> str:
    parts = [
        f"Evento: {event_type or 'todos'}",
        f"Situação do lote: {STATUS_LABELS.get(batch_status, batch_status) if batch_status else 'todas'}",
        f"Competência: {period or 'todas'}",
    ]
    receipt_label = {"with": "somente com recibo", "without": "somente sem recibo"}.get(
        receipt_mode, "com ou sem recibo"
    )
    parts.append(f"Recibo: {receipt_label}")
    return "Filtros — " + " | ".join(parts)


def build_batches_workbook(
    batches: list[Batch],
    *,
    event_type: str | None = None,
    batch_status: str | None = None,
    period: str | None = None,
    receipt_mode: str | None = None,
) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Lotes e recibos"
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = "E6"

    headers = [
        "Lote",
        "Ambiente",
        "Tipo do evento",
        "Competência",
        "Identificador externo",
        "ID do XML",
        "Status do evento",
        "Status do lote",
        "Protocolo",
        "Recibo",
        "Status do recibo",
        "Recebido em",
        "CPF/CNPJ do beneficiário",
        "CNPJ do estabelecimento",
        "Naturezas do rendimento",
        "Rendimento bruto",
        "Rendimento tributável",
        "IR retido",
        "Criado em",
    ]

    rows: list[list] = []
    for batch in batches:
        if batch_status and batch.status != batch_status:
            continue
        for link in sorted(batch.events, key=lambda item: item.position):
            event = link.event
            receipt = _latest_receipt(event)
            if event_type and event.event_type != event_type:
                continue
            if period and event.period != period:
                continue
            if receipt_mode == "with" and receipt is None:
                continue
            if receipt_mode == "without" and receipt is not None:
                continue

            payload = event.payload or {}
            payments = payload.get("payments") or []
            establishment = payload.get("establishment") or {}
            beneficiary = payload.get("beneficiary_cpf") or payload.get("beneficiary_cnpj")
            nature_codes = sorted(
                {str(payment.get("nature_code")) for payment in payments if payment.get("nature_code")}
            )
            rows.append(
                [
                    str(batch.id)[:8],
                    "Produção restrita" if batch.environment == 2 else "Produção",
                    event.event_type,
                    event.period,
                    event.external_id,
                    event.event_xml_id,
                    STATUS_LABELS.get(event.status, event.status),
                    STATUS_LABELS.get(batch.status, batch.status),
                    batch.protocol,
                    receipt.receipt_number if receipt else None,
                    STATUS_LABELS.get(receipt.status, receipt.status) if receipt else None,
                    _local_datetime(receipt.received_at or receipt.created_at) if receipt else None,
                    _format_document(beneficiary),
                    _format_document(establishment.get("registration_number")),
                    ", ".join(nature_codes),
                    _sum_payments(payments, "gross_amount"),
                    _sum_payments(payments, "taxable_amount"),
                    _sum_payments(payments, "income_tax_amount"),
                    _local_datetime(event.created_at),
                ]
            )

    last_column = "S"
    sheet.merge_cells(f"A1:{last_column}1")
    sheet["A1"] = "Lotes e recibos — EFD-Reinf"
    sheet.merge_cells(f"A2:{last_column}2")
    sheet["A2"] = f"Exportado em {datetime.now(LOCAL_TIMEZONE):%d/%m/%Y %H:%M}"
    sheet.merge_cells(f"A3:{last_column}3")
    sheet["A3"] = _filter_description(event_type, batch_status, period, receipt_mode)

    sheet.append([])
    sheet.append(headers)
    for row in rows:
        sheet.append(row)

    sheet["A1"].fill = PatternFill("solid", fgColor="152641")
    sheet["A1"].font = Font(color="FFFFFF", bold=True, size=18)
    sheet["A1"].alignment = Alignment(vertical="center")
    sheet["A2"].fill = PatternFill("solid", fgColor="EDF5FF")
    sheet["A2"].font = Font(color="315C93", size=10)
    sheet["A3"].fill = PatternFill("solid", fgColor="FFF0EA")
    sheet["A3"].font = Font(color="A4401F", italic=True, size=10)
    sheet.row_dimensions[1].height = 32
    sheet.row_dimensions[2].height = 22
    sheet.row_dimensions[3].height = 22
    sheet.row_dimensions[5].height = 32

    header_fill = PatternFill("solid", fgColor="1C355A")
    header_font = Font(color="FFFFFF", bold=True, size=10)
    border = Border(bottom=Side(style="thin", color="D9E0EA"))
    for cell in sheet[5]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    for row in sheet.iter_rows(min_row=6, max_row=5 + len(rows), min_col=1, max_col=19):
        for cell in row:
            cell.border = border
            cell.alignment = Alignment(vertical="top")
        if row[7].value == "ERRO":
            row[7].fill = PatternFill("solid", fgColor="FDECEC")
            row[7].font = Font(color="A32E29", bold=True)

    if rows:
        table = Table(displayName="LotesRecibos", ref=f"A5:{last_column}{5 + len(rows)}")
        table.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium2",
            showFirstColumn=False,
            showLastColumn=False,
            showRowStripes=True,
            showColumnStripes=False,
        )
        sheet.add_table(table)
    else:
        sheet.auto_filter.ref = f"A5:{last_column}5"

    for row_number in range(6, 6 + len(rows)):
        for column in (1, 4, 5, 6, 9, 10, 13, 14, 15):
            sheet.cell(row_number, column).number_format = "@"
        for column in (16, 17, 18):
            sheet.cell(row_number, column).number_format = '"R$" #,##0.00'
        for column in (12, 19):
            sheet.cell(row_number, column).number_format = "dd/mm/yyyy hh:mm"

    widths = [
        12,
        18,
        16,
        13,
        29,
        39,
        21,
        18,
        23,
        35,
        18,
        19,
        25,
        25,
        25,
        19,
        22,
        16,
        19,
    ]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[chr(64 + index) if index <= 26 else "A"].width = width

    sheet.auto_filter.ref = f"A5:{last_column}{max(5 + len(rows), 5)}"
    sheet.print_title_rows = "1:5"
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.sheet_properties.pageSetUpPr.fitToPage = True

    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
