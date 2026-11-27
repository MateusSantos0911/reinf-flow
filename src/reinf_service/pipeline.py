"""Painel de pendentes: agrupa o trabalho em etapas (assinar, montar lote, transmitir, retorno).

Inspirado na esteira da mensageria eSocial da PGE: os eventos pendentes aparecem agrupados por
evento + contribuinte + competência + ambiente, com a quantidade e uma ação por grupo.
Nenhuma ação daqui transmite nada: a transmissão continua exigindo a confirmação do lote.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .history import record_event_history
from .models import Batch, BatchEvent, BatchStatus, Event, EventStatus
from .services import create_batch_record
from .signing import A1Certificate, sign_event_xml
from .xsd_validation import validate_xml

MAX_EVENTS_PER_BATCH = 50
BRASILIA = timezone(timedelta(hours=-3), "America/Sao_Paulo")

SIGN_STAGE = "sign"
BATCH_STAGE = "batch"
ERROR_STAGE = "errors"

EVENT_STAGES = {
    EventStatus.GENERATED.value: SIGN_STAGE,
    EventStatus.SIGNED.value: BATCH_STAGE,
    EventStatus.REJECTED.value: ERROR_STAGE,
    EventStatus.TECHNICAL_ERROR.value: ERROR_STAGE,
}
TRANSMIT_BATCH_STATUSES = {BatchStatus.CREATED.value, BatchStatus.QUEUED.value}
WAITING_BATCH_STATUSES = {BatchStatus.SUBMITTED.value, BatchStatus.PROCESSING.value}


def due_date(event_type: str, period: str) -> date | None:
    """Prazo da série R-4000: dia 15 do mês seguinte, antecipado se cair em fim de semana.

    Feriados não são considerados; o R-1000 não tem prazo mensal.
    """
    if event_type in {"R-1000", "R-9000"}:
        return None
    year, month = (int(part) for part in period.split("-"))
    year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    due = date(year, month, 15)
    while due.weekday() >= 5:
        due -= timedelta(days=1)
    return due


def _iso(value: datetime | None) -> str | None:
    """SQLite devolve datas sem fuso; elas são gravadas em UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _group_key(event: Event) -> tuple[str, str, str, int]:
    return (event.event_type, event.taxpayer_number, event.period, event.environment)


def _batch_summary(batch: Batch) -> dict:
    events = [link.event for link in sorted(batch.events, key=lambda item: item.position)]
    types = sorted({event.event_type for event in events})
    periods = sorted({event.period for event in events})
    return {
        "id": str(batch.id),
        "status": batch.status,
        "protocol": batch.protocol,
        "taxpayer_number": batch.taxpayer_number,
        "environment": batch.environment,
        "event_types": types,
        "periods": periods,
        "count": len(events),
        "created_at": _iso(batch.created_at),
    }


def build_summary(session: Session, today: date | None = None) -> dict:
    today = today or datetime.now(BRASILIA).date()
    groups: dict[str, dict[tuple, dict]] = {SIGN_STAGE: {}, BATCH_STAGE: {}, ERROR_STAGE: {}}
    events = session.scalars(
        select(Event).where(Event.status.in_(EVENT_STAGES)).order_by(Event.created_at)
    )
    for event in events:
        stage = EVENT_STAGES[event.status]
        key = _group_key(event)
        group = groups[stage].get(key)
        if group is None:
            due = due_date(event.event_type, event.period)
            group = groups[stage][key] = {
                "event_type": event.event_type,
                "taxpayer_number": event.taxpayer_number,
                "period": event.period,
                "environment": event.environment,
                "count": 0,
                "oldest_at": _iso(event.created_at),
                "due_date": due.isoformat() if due else None,
                "days_left": (due - today).days if due else None,
                "sample_error": None,
            }
        group["count"] += 1
        if stage == ERROR_STAGE and not group["sample_error"] and event.error_message:
            group["sample_error"] = event.error_message[:300]

    batches = list(
        session.scalars(
            select(Batch)
            .where(Batch.status.in_(TRANSMIT_BATCH_STATUSES | WAITING_BATCH_STATUSES))
            .options(selectinload(Batch.events).selectinload(BatchEvent.event))
            .order_by(Batch.created_at)
        )
    )
    accepted = session.scalar(
        select(func.count()).select_from(Event).where(Event.status == EventStatus.ACCEPTED.value)
    )

    def ordered(stage: str) -> list[dict]:
        return sorted(
            groups[stage].values(),
            key=lambda item: (item["due_date"] or "9999", item["event_type"], item["period"]),
        )

    stages = {
        SIGN_STAGE: ordered(SIGN_STAGE),
        BATCH_STAGE: ordered(BATCH_STAGE),
        "transmit": [_batch_summary(b) for b in batches if b.status in TRANSMIT_BATCH_STATUSES],
        "waiting": [_batch_summary(b) for b in batches if b.status in WAITING_BATCH_STATUSES],
        ERROR_STAGE: ordered(ERROR_STAGE),
    }
    totals = {
        SIGN_STAGE: sum(item["count"] for item in stages[SIGN_STAGE]),
        BATCH_STAGE: sum(item["count"] for item in stages[BATCH_STAGE]),
        "transmit": len(stages["transmit"]),
        "waiting": len(stages["waiting"]),
        ERROR_STAGE: sum(item["count"] for item in stages[ERROR_STAGE]),
        "accepted": accepted or 0,
    }
    return {"today": today.isoformat(), "totals": totals, "stages": stages}


def _group_events(
    session: Session,
    status: str,
    event_type: str,
    taxpayer_number: str,
    period: str,
    environment: int,
) -> list[Event]:
    return list(
        session.scalars(
            select(Event)
            .where(
                Event.status == status,
                Event.event_type == event_type,
                Event.taxpayer_number == taxpayer_number,
                Event.period == period,
                Event.environment == environment,
            )
            .order_by(Event.created_at)
        )
    )


def sign_group(
    session: Session,
    certificate: A1Certificate,
    schema_path_for,
    event_type: str,
    taxpayer_number: str,
    period: str,
    environment: int,
) -> int:
    """Assina e valida no XSD todos os eventos do grupo que aguardam assinatura."""
    import hashlib

    events = _group_events(
        session, EventStatus.GENERATED.value, event_type, taxpayer_number, period, environment
    )
    if not events:
        raise ValueError("não há eventos aguardando assinatura neste grupo")
    schema_path = schema_path_for(event_type, environment)
    for event in events:
        if not event.unsigned_xml:
            raise ValueError(f"evento {event.event_xml_id} não tem XML gerado")
        signed = sign_event_xml(event.unsigned_xml, certificate)
        validate_xml(signed, schema_path)
        event.signed_xml = signed.decode("utf-8")
        event.content_hash = hashlib.sha256(signed).hexdigest()
        event.status = EventStatus.SIGNED.value
        record_event_history(session, event, "signed", "Assinatura em grupo (painel de pendências)")
    session.commit()
    return len(events)


def batch_group(
    session: Session,
    event_type: str,
    taxpayer_number: str,
    period: str,
    environment: int,
) -> list[Batch]:
    """Monta lotes de até 50 eventos assinados do grupo. Não transmite."""
    events = _group_events(
        session, EventStatus.SIGNED.value, event_type, taxpayer_number, period, environment
    )
    if not events:
        raise ValueError("não há eventos assinados neste grupo")
    created: list[Batch] = []
    for start in range(0, len(events), MAX_EVENTS_PER_BATCH):
        chunk = events[start : start + MAX_EVENTS_PER_BATCH]
        created.append(create_batch_record(session, [event.id for event in chunk]))
    return created

