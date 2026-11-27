"""Exclusão de eventos aceitos (R-9000) e monitor de falhas.

A exclusão segue a mesma esteira dos demais eventos: o R-9000 nasce "aguardando assinatura"
e só vai à Receita quando o usuário assinar, montar o lote e confirmar a transmissão.
Quando o R-9000 é aceito, o recibo do evento original passa a "excluído" (marca Exc.).
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .event_schemas import R9000Request
from .history import EXCLUDED_RECEIPT_STATUSES, event_flags, record_event_history
from .models import Batch, BatchEvent, BatchStatus, Event, EventStatus, Job, JobStatus, Receipt
from .services import create_event

EXCLUDABLE_TYPES = {"R-2010", "R-2020", "R-4010", "R-4020"}
FAILED_EVENT_STATUSES = {EventStatus.REJECTED.value, EventStatus.TECHNICAL_ERROR.value}
FAILED_BATCH_STATUSES = {
    BatchStatus.REJECTED.value,
    BatchStatus.TECHNICAL_ERROR.value,
    BatchStatus.PARTIAL.value,
}


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _pending_exclusions(session: Session) -> dict[str, Event]:
    """R-9000 ainda válidos (não rejeitados), por número do recibo que excluem."""
    rows = session.scalars(
        select(Event).where(
            Event.event_type == "R-9000", Event.status.not_in(FAILED_EVENT_STATUSES)
        )
    )
    return {row.payload["exclusion"]["receipt_number"]: row for row in rows}


def _active_receipt(event: Event) -> Receipt | None:
    receipts = [item for item in event.receipts if item.status not in EXCLUDED_RECEIPT_STATUSES]
    receipts.sort(key=lambda item: _iso(item.created_at) or "")
    return receipts[-1] if receipts else None


def request_exclusions(session: Session, event_ids: list[UUID]) -> dict:
    """Gera um R-9000 para cada evento aceito. Eventos que não podem ser excluídos são pulados."""
    events = {
        event.id: event
        for event in session.scalars(
            select(Event).where(Event.id.in_(event_ids)).options(selectinload(Event.receipts))
        )
    }
    pending = _pending_exclusions(session)
    created, skipped = [], []
    for event_id in event_ids:
        event = events.get(event_id)
        if event is None:
            skipped.append({"event_id": str(event_id), "reason": "evento não encontrado"})
            continue
        label = f"{event.event_type} {event.event_xml_id}"
        receipt = _active_receipt(event)
        if event.event_type not in EXCLUDABLE_TYPES:
            reason = f"{event.event_type} não é excluído por R-9000"
        elif event.status != EventStatus.ACCEPTED.value or receipt is None:
            reason = "só eventos aceitos, com recibo ativo, podem ser excluídos"
        elif receipt.receipt_number in pending:
            reason = f"já existe exclusão em andamento ({pending[receipt.receipt_number].event_xml_id})"
        else:
            reason = None
        if reason:
            skipped.append({"event_id": str(event.id), "label": label, "reason": reason})
            continue
        contributor = event.payload["contributor"]
        request = R9000Request.model_validate(
            {
                "identity": {"environment": event.environment, "period": event.period},
                "contributor": {
                    "registration_type": contributor["registration_type"],
                    "registration_number": contributor["registration_number"],
                },
                "exclusion": {
                    "event_type": event.event_type,
                    "receipt_number": receipt.receipt_number,
                },
            }
        )
        exclusion = create_event(session, "R-9000", request, None)
        record_event_history(
            session,
            event,
            "exclusion_requested",
            f"R-9000 {exclusion.event_xml_id} gerado para o recibo {receipt.receipt_number}",
        )
        record_event_history(
            session,
            exclusion,
            "exclusion_requested",
            f"Exclui o {event.event_type} {event.event_xml_id} (recibo {receipt.receipt_number})",
        )
        session.commit()
        pending[receipt.receipt_number] = exclusion
        created.append(
            {"event_id": str(exclusion.id), "original_id": str(event.id), "label": label}
        )
    return {"created": created, "skipped": skipped}


def apply_accepted_exclusion(session: Session, exclusion: Event) -> None:
    """Chamado quando a Receita aceita um R-9000: marca o recibo original como excluído."""
    receipt_number = exclusion.payload["exclusion"]["receipt_number"]
    receipt = session.scalar(select(Receipt).where(Receipt.receipt_number == receipt_number))
    if receipt is None:
        return
    receipt.status = "deleted"
    original = session.get(Event, receipt.event_id)
    if original is not None:
        record_event_history(
            session,
            original,
            "excluded",
            f"Recibo {receipt_number} excluído pelo R-9000 {exclusion.event_xml_id}",
        )


def monitor_summary(session: Session) -> dict:
    failed_events = list(
        session.scalars(
            select(Event)
            .where(Event.status.in_(FAILED_EVENT_STATUSES))
            .options(selectinload(Event.receipts), selectinload(Event.batches))
            .order_by(Event.updated_at.desc())
        )
    )
    groups: dict[tuple, dict] = {}
    for event in failed_events:
        key = (event.error_code or "—", event.error_message or "Sem descrição")
        group = groups.setdefault(
            key,
            {
                "error_code": key[0],
                "error_message": key[1],
                "count": 0,
                "event_types": set(),
                "last_at": None,
            },
        )
        group["count"] += 1
        group["event_types"].add(event.event_type)
        at = _iso(event.updated_at or event.created_at)
        if at and (group["last_at"] is None or at > group["last_at"]):
            group["last_at"] = at
    occurrences = sorted(groups.values(), key=lambda item: (-item["count"], item["error_code"]))
    for item in occurrences:
        item["event_types"] = sorted(item["event_types"])

    batches = list(
        session.scalars(
            select(Batch)
            .where(Batch.status.in_(FAILED_BATCH_STATUSES))
            .options(selectinload(Batch.events).selectinload(BatchEvent.event))
            .order_by(Batch.updated_at.desc())
            .limit(100)
        )
    )
    batch_errors: dict[UUID, str] = {}
    jobs = list(
        session.scalars(
            select(Job)
            .where(Job.last_error.is_not(None))
            .where(Job.status.in_([JobStatus.FAILED.value, JobStatus.PENDING.value]))
            .order_by(Job.created_at.desc())
            .limit(100)
        )
    )
    for job in jobs:
        batch_errors.setdefault(job.aggregate_id, job.last_error or "")

    return {
        "totals": {
            "rejected": sum(1 for e in failed_events if e.status == EventStatus.REJECTED.value),
            "technical": sum(
                1 for e in failed_events if e.status == EventStatus.TECHNICAL_ERROR.value
            ),
            "batches": len(batches),
            "jobs": sum(1 for job in jobs if job.status == JobStatus.FAILED.value),
            "retrying": sum(1 for job in jobs if job.status == JobStatus.PENDING.value),
        },
        "occurrences": occurrences,
        "events": [
            {
                "id": str(event.id),
                "event_type": event.event_type,
                "event_xml_id": event.event_xml_id,
                "external_id": event.external_id,
                "taxpayer_number": event.taxpayer_number,
                "period": event.period,
                "status": event.status,
                "error_code": event.error_code,
                "error_message": event.error_message,
                "updated_at": _iso(event.updated_at or event.created_at),
                **event_flags(event),
            }
            for event in failed_events[:200]
        ],
        "batches": [
            {
                "id": str(batch.id),
                "status": batch.status,
                "protocol": batch.protocol,
                "count": len(batch.events),
                "event_types": sorted({link.event.event_type for link in batch.events}),
                "updated_at": _iso(batch.updated_at or batch.created_at),
                "last_error": batch_errors.get(batch.id) or None,
            }
            for batch in batches
        ],
        "jobs": [
            {
                "id": str(job.id),
                "kind": job.kind,
                "batch_id": str(job.aggregate_id),
                "status": job.status,
                "attempts": job.attempts,
                "last_error": job.last_error,
                "next_try_at": _iso(job.run_after) if job.status == JobStatus.PENDING.value else None,
            }
            for job in jobs
        ],
    }
