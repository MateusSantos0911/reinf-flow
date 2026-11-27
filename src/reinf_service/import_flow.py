"""Importar e enviar numa tela só: depois de importar, assina e monta os lotes dos eventos.

Nada é transmitido aqui. A transmissão continua pedindo a confirmação do ambiente, lote a lote.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .history import record_event_history
from .models import Event, EventStatus
from .pipeline import MAX_EVENTS_PER_BATCH
from .preflight import refresh_r1000_preflight
from .reinf_client import ReinfClient
from .services import create_batch_record, has_active_r1000_preflight
from .signing import A1Certificate, sign_event_xml
from .xsd_validation import validate_xml


def prepare_events(
    session: Session,
    certificate: A1Certificate,
    schema_path_for,
    client: ReinfClient | None,
    event_ids: list[UUID],
) -> dict:
    events = list(
        session.scalars(select(Event).where(Event.id.in_(event_ids)).order_by(Event.created_at))
    )
    signed = 0
    for event in events:
        if event.status != EventStatus.GENERATED.value or not event.unsigned_xml:
            continue
        xml = sign_event_xml(event.unsigned_xml, certificate)
        validate_xml(xml, schema_path_for(event.event_type, event.environment))
        event.signed_xml = xml.decode("utf-8")
        event.content_hash = hashlib.sha256(xml).hexdigest()
        event.status = EventStatus.SIGNED.value
        record_event_history(session, event, "signed", "Assinado na importação")
        signed += 1
    session.commit()

    ready = [event for event in events if event.status == EventStatus.SIGNED.value]
    groups: dict[tuple, list[Event]] = defaultdict(list)
    for event in ready:
        registration_type = int(event.payload["contributor"]["registration_type"])
        key = (event.taxpayer_number, event.environment, registration_type, event.event_type == "R-1000")
        groups[key].append(event)

    consulted = []
    if client is not None:
        for (taxpayer, environment, registration_type, is_r1000), items in groups.items():
            if is_r1000:
                continue
            for period in sorted({event.period for event in items}):
                if has_active_r1000_preflight(
                    session, registration_type, taxpayer, environment, period
                ):
                    continue
                try:
                    result = refresh_r1000_preflight(
                        session, client, registration_type, taxpayer, period, environment
                    )
                except httpx.HTTPError as exc:
                    raise ValueError(f"não foi possível consultar o R-1000 na Receita: {exc}") from exc
                consulted.append({"period": period, "active": result.active})

    batches = []
    for items in groups.values():
        for start in range(0, len(items), MAX_EVENTS_PER_BATCH):
            chunk = items[start : start + MAX_EVENTS_PER_BATCH]
            batch = create_batch_record(session, [event.id for event in chunk])
            batches.append(
                {
                    "id": str(batch.id),
                    "environment": batch.environment,
                    "status": batch.status,
                    "count": len(chunk),
                    "event_types": sorted({event.event_type for event in chunk}),
                    "periods": sorted({event.period for event in chunk}),
                }
            )
    return {"signed": signed, "batched": sum(item["count"] for item in batches), "batches": batches, "r1000_checks": consulted}
