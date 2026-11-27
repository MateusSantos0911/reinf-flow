"""Histórico dos eventos e marcas Exc./Rec./Val. (inspirado na mensageria eSocial da PGE)."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Event, EventHistory, EventStatus, User
from .tenancy import current_company_id, current_user_id

ACTION_LABELS = {
    "generated": "XML gerado e conferido pelas regras do sistema",
    "signed": "Assinado com o certificado A1 e validado no leiaute oficial",
    "edited": "Evento editado",
    "batched": "Incluído em lote",
    "submitted": "Lote transmitido à Receita",
    "accepted": "Aceito pela Receita",
    "rejected": "Rejeitado pela Receita",
    "technical_error": "Erro técnico",
    "exclusion_requested": "Exclusão solicitada (R-9000)",
    "excluded": "Excluído na Receita",
    "corrected": "Corrigido em novo evento",
}

EXCLUDED_RECEIPT_STATUSES = {"excluded", "deleted"}
EDITABLE_STATUSES = {EventStatus.GENERATED.value, EventStatus.SIGNED.value}


def record_event_history(
    session: Session, event: Event, action: str, detail: str | None = None
) -> None:
    if event.id is None:
        session.flush()
    session.add(
        EventHistory(
            event_id=event.id,
            company_id=event.company_id or current_company_id.get(),
            action=action,
            detail=detail,
            user_id=current_user_id.get(),
        )
    )


def primary_document(event: Event) -> str | None:
    """Documento que identifica o evento na pesquisa (beneficiário, prestador, tomador...)."""
    payload = event.payload or {}
    by_type = {
        "R-4010": payload.get("beneficiary_cpf") or payload.get("beneficiary_name"),
        "R-4020": payload.get("beneficiary_cnpj") or payload.get("beneficiary_name"),
        "R-2010": payload.get("provider_cnpj"),
        "R-2020": (payload.get("taker") or {}).get("registration_number"),
        "R-9000": (payload.get("exclusion") or {}).get("receipt_number"),
    }
    return by_type.get(event.event_type) or event.taxpayer_number


def event_flags(event: Event) -> dict:
    """Marcas da grade: Exc. (excluído), Rec. (tem recibo), Val. (validado no XSD)."""
    receipts = sorted(event.receipts, key=lambda item: _iso(item.created_at) or "")
    active = [item for item in receipts if item.status not in EXCLUDED_RECEIPT_STATUSES]
    return {
        "validated": event.signed_xml is not None,
        "has_receipt": bool(active),
        "excluded": any(item.status in EXCLUDED_RECEIPT_STATUSES for item in receipts),
        "receipt_number": active[-1].receipt_number if active else None,
        "editable": event.status in EDITABLE_STATUSES and not event.batches,
    }


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def event_timeline(session: Session, event: Event) -> list[dict]:
    rows = list(
        session.scalars(
            select(EventHistory)
            .where(EventHistory.event_id == event.id)
            .order_by(EventHistory.created_at)
        )
    )
    user_ids = {row.user_id for row in rows if row.user_id}
    names = {}
    if user_ids:
        names = {
            user.id: user.full_name
            for user in session.scalars(select(User).where(User.id.in_(user_ids)))
        }
    timeline = [
        {
            "at": _iso(row.created_at),
            "action": row.action,
            "label": ACTION_LABELS.get(row.action, row.action),
            "detail": row.detail,
            "user": names.get(row.user_id),
        }
        for row in rows
    ]
    if not timeline:
        timeline.append(
            {
                "at": _iso(event.created_at),
                "action": "generated",
                "label": ACTION_LABELS["generated"],
                "detail": "Evento anterior ao histórico detalhado (26/11/2026).",
                "user": None,
            }
        )
    return timeline


def event_details(session: Session, event: Event) -> dict:
    batches = sorted(
        (link.batch for link in event.batches), key=lambda batch: _iso(batch.created_at) or ""
    )
    return {
        "id": str(event.id),
        "event_type": event.event_type,
        "event_xml_id": event.event_xml_id,
        "external_id": event.external_id,
        "taxpayer_number": event.taxpayer_number,
        "period": event.period,
        "environment": event.environment,
        "status": event.status,
        "error_code": event.error_code,
        "error_message": event.error_message,
        "created_at": _iso(event.created_at),
        "has_unsigned_xml": event.unsigned_xml is not None,
        "has_signed_xml": event.signed_xml is not None,
        **event_flags(event),
        "payload": event.payload,
        "batches": [
            {
                "id": str(batch.id),
                "status": batch.status,
                "protocol": batch.protocol,
                "created_at": _iso(batch.created_at),
            }
            for batch in batches
        ],
        "receipts": [
            {
                "receipt_number": receipt.receipt_number,
                "status": receipt.status,
                "received_at": _iso(receipt.received_at or receipt.created_at),
            }
            for receipt in sorted(event.receipts, key=lambda item: _iso(item.created_at) or "")
        ],
        "history": event_timeline(session, event),
    }
