from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from .config import settings
from .event_id import generate_event_xml_id, normalize_registration
from .event_schemas import R4010Request, R4020Request, R4099Request, R9000Request
from .history import record_event_history
from .models import (
    Batch,
    BatchEvent,
    BatchStatus,
    Company,
    Event,
    EventStatus,
    Job,
    JobStatus,
    R1000Preflight,
    Receipt,
    ReferenceCode,
)
from .r1000 import R1000Request, build_r1000
from .r2000 import R2010Request, R2020Request, build_r2010, build_r2020
from .reinf_client import ReinfClient
from .response_parser import parse_reinf_response
from .rule_engine import get_rule_engine
from .schema_catalog import get_schema_catalog
from .signing import A1Certificate, sign_event_xml
from .tenancy import current_company_id
from .xml_builders import build_batch, build_r4010, build_r4020, build_r4099, build_r9000
from .xsd_validation import validate_xml


def _next_xml_id(session: Session, registration_type: int, number: str) -> str:
    now = datetime.now(UTC)
    prefix = generate_event_xml_id(registration_type, number, now, 1)[:-5]
    count = (
        session.scalar(
            select(func.count()).select_from(Event).where(Event.event_xml_id.like(f"{prefix}%"))
        )
        or 0
    )
    return generate_event_xml_id(registration_type, number, now, count + 1)


def _validate_business_rules(event_type: str, request) -> None:
    if event_type != "R-4010":
        return
    engine = get_rule_engine()
    for payment in request.payments:
        context = "rra" if payment.rra else "payment"
        values = {
            "deduction_type": [item.deduction_type for item in payment.deductions],
            "exemption_type": [item.exemption_type for item in payment.exempt_income],
        }
        violations = engine.validate(
            event_type,
            payment.nature_code,
            payment.payment_date,
            context,
            values,
        )
        if violations:
            details = "; ".join(
                f"{item.rule_id}: {item.field}={item.value} - {item.description}"
                for item in violations
            )
            raise ValueError(details)


def create_event(
    session: Session,
    event_type: str,
    request: R1000Request
    | R2010Request
    | R2020Request
    | R4010Request
    | R4020Request
    | R4099Request
    | R9000Request,
    certificate: A1Certificate | None,
) -> Event:
    existing = None
    taxpayer_number = normalize_registration(request.contributor.registration_number)
    company_id = current_company_id.get()
    if company_id is not None:
        company = session.get(Company, company_id)
        registered = normalize_registration(company.registration_number or "") if company else ""
        if registered and not (
            taxpayer_number == registered
            or taxpayer_number.startswith(registered)
            or registered.startswith(taxpayer_number)
        ):
            raise ValueError("the contributor does not belong to the selected company")
    if request.external_id:
        existing = session.scalar(
            select(Event).where(
                Event.taxpayer_number == taxpayer_number,
                Event.external_id == request.external_id,
            )
        )
    if existing:
        return existing

    _validate_business_rules(event_type, request)
    event_xml_id = _next_xml_id(
        session,
        request.contributor.registration_type,
        request.contributor.registration_number,
    )
    builders = {
        "R-1000": build_r1000,
        "R-4010": build_r4010,
        "R-4020": build_r4020,
        "R-4099": build_r4099,
        "R-9000": build_r9000,
        "R-2010": build_r2010,
        "R-2020": build_r2020,
    }
    try:
        unsigned = builders[event_type](request, event_xml_id)
    except KeyError as exc:
        raise ValueError(f"unsupported event type: {event_type}") from exc
    signed: bytes | None = sign_event_xml(unsigned, certificate) if certificate else None
    content = signed or unsigned
    status = EventStatus.SIGNED.value if signed else EventStatus.GENERATED.value
    if signed:
        selection = get_schema_catalog().select(event_type, request.identity.environment)
        validate_xml(signed, selection.path)

    event = Event(
        external_id=request.external_id,
        taxpayer_number=taxpayer_number,
        event_type=event_type,
        event_xml_id=event_xml_id,
        period=request.identity.period,
        environment=request.identity.environment,
        status=status,
        payload=request.model_dump(mode="json"),
        unsigned_xml=unsigned.decode("utf-8"),
        signed_xml=signed.decode("utf-8") if signed else None,
        content_hash=hashlib.sha256(content).hexdigest(),
    )
    session.add(event)
    session.flush()
    record_event_history(session, event, "generated")
    if signed:
        record_event_history(session, event, "signed", "Assinado na geração")
    session.commit()
    session.refresh(event)
    return event



def has_active_r1000_preflight(
    session: Session,
    registration_type: int,
    taxpayer_number: str,
    environment: int,
    period: str,
) -> bool:
    cutoff = datetime.now(UTC) - timedelta(hours=settings.r1000_preflight_max_age_hours)
    validity = or_(
        and_(
            R1000Preflight.valid_from.is_not(None),
            R1000Preflight.valid_from <= period,
            or_(R1000Preflight.valid_to.is_(None), R1000Preflight.valid_to >= period),
        ),
        and_(R1000Preflight.valid_from.is_(None), R1000Preflight.period == period),
    )
    record = session.scalar(
        select(R1000Preflight.id)
        .where(
            R1000Preflight.registration_type == registration_type,
            R1000Preflight.taxpayer_number == taxpayer_number,
            R1000Preflight.environment == environment,
            R1000Preflight.active.is_(True),
            R1000Preflight.checked_at >= cutoff,
            validity,
        )
        .limit(1)
    )
    return record is not None

def create_batch_record(session: Session, event_ids: list[UUID]) -> Batch:
    events = list(session.scalars(select(Event).where(Event.id.in_(event_ids))))
    if len(events) != len(set(event_ids)):
        raise ValueError("um ou mais eventos não existem")
    taxpayer_numbers = {event.taxpayer_number for event in events}
    environments = {event.environment for event in events}
    if len(taxpayer_numbers) != 1 or len(environments) != 1:
        raise ValueError("todos os eventos do lote precisam ser do mesmo contribuinte e do mesmo ambiente")
    if any(event.status != EventStatus.SIGNED.value for event in events):
        raise ValueError("todos os eventos precisam estar assinados antes de montar o lote")
    if len(events) > 50:
        raise ValueError("a EFD-Reinf aceita no máximo 50 eventos por lote")

    event_types = {event.event_type for event in events}
    if "R-1000" in event_types:
        if event_types != {"R-1000"}:
            raise ValueError(
                "o R-1000 vai em lote próprio e precisa ser aceito antes dos R-4010/R-4020"
            )
    else:
        registration_types = {
            int(event.payload["contributor"]["registration_type"]) for event in events
        }
        if len(registration_types) != 1:
            raise ValueError("todos os eventos precisam ter o mesmo tipo de inscrição do contribuinte")
        registration_type = registration_types.pop()
        for period in {event.period for event in events}:
            if not has_active_r1000_preflight(
                session,
                registration_type,
                events[0].taxpayer_number,
                events[0].environment,
                period,
            ):
                raise ValueError(
                    "o contribuinte precisa ter o R-1000 ativo na Receita; consulte em "
                    "Administração › Cadastro do contribuinte (consulta feita nas últimas "
                    f"{settings.r1000_preflight_max_age_hours} horas) do contribuinte "
                    f"{events[0].taxpayer_number}, ambiente {events[0].environment}, "
                    f"competência {period}"
                )

    batch_xml = build_batch([event.signed_xml for event in events if event.signed_xml])
    selection = get_schema_catalog().select("batch", events[0].environment)
    validate_xml(batch_xml, selection.path)
    batch = Batch(
        taxpayer_number=events[0].taxpayer_number,
        environment=events[0].environment,
        status=BatchStatus.QUEUED.value,
        request_xml=batch_xml.decode("utf-8"),
    )
    session.add(batch)
    session.flush()
    for position, event in enumerate(events, start=1):
        session.add(BatchEvent(batch_id=batch.id, event_id=event.id, position=position))
        event.status = EventStatus.BATCHED.value
        record_event_history(
            session, event, "batched", f"Lote {str(batch.id)[:8]} · posição {position}"
        )
    session.add(Job(kind="submit_batch", aggregate_id=batch.id, payload={}))
    session.commit()
    session.refresh(batch)
    return batch


def get_batch(session: Session, batch_id: UUID) -> Batch | None:
    return session.scalar(
        select(Batch).options(selectinload(Batch.events)).where(Batch.id == batch_id)
    )


def lookup_reference_codes(
    session: Session,
    event_type: str,
    nature_code: str,
    effective_date,
    resident_abroad: bool | None = None,
) -> list[ReferenceCode]:
    query = select(ReferenceCode).where(
        ReferenceCode.event_type == event_type,
        ReferenceCode.nature_code == nature_code,
        ReferenceCode.valid_from <= effective_date,
        or_(ReferenceCode.valid_to.is_(None), ReferenceCode.valid_to >= effective_date),
    )
    if resident_abroad is not None:
        query = query.where(ReferenceCode.resident_abroad == resident_abroad)
    return list(session.scalars(query.order_by(ReferenceCode.tax, ReferenceCode.revenue_code)))


def _record_accepted_r1000(
    session: Session,
    event: Event,
    receipt_number: str,
    response_xml: str,
) -> None:
    payload = event.payload
    contributor = payload["contributor"]
    validity = payload["validity"]
    registration_type = int(contributor["registration_type"])
    period = validity["start"]
    record = session.scalar(
        select(R1000Preflight).where(
            R1000Preflight.registration_type == registration_type,
            R1000Preflight.taxpayer_number == event.taxpayer_number,
            R1000Preflight.environment == event.environment,
            R1000Preflight.period == period,
        )
    )
    if record is None:
        record = R1000Preflight(
            registration_type=registration_type,
            taxpayer_number=event.taxpayer_number,
            environment=event.environment,
            period=period,
        )
        session.add(record)
    active = payload.get("operation") != "deletion"
    record.status = "active" if active else "deleted"
    record.active = active
    record.receipt_number = receipt_number
    record.valid_from = period
    record.valid_to = validity.get("end")
    record.response_description = "R-1000 accepted in the submitted batch"
    record.response_xml = response_xml
    record.checked_at = datetime.now(UTC)


class WorkerService:
    def __init__(self, session: Session, client: ReinfClient | None = None):
        self.session = session
        self.client = client

    def _client_for_batch(self, batch: Batch) -> ReinfClient:
        if self.client is not None:
            return self.client
        if batch.company_id is None:
            raise RuntimeError("batch has no company and cannot load a server-side certificate")
        from .certificate_store import load_company_certificate

        return ReinfClient(settings.base_url, load_company_certificate(self.session, batch.company_id))

    def claim_next_job(self) -> Job | None:
        now = datetime.now(UTC)
        query = (
            select(Job)
            .where(Job.status == JobStatus.PENDING.value, Job.run_after <= now)
            .order_by(Job.run_after, Job.created_at)
            .limit(1)
        )
        if self.session.bind and self.session.bind.dialect.name == "postgresql":
            query = query.with_for_update(skip_locked=True)
        job = self.session.scalar(query)
        if job:
            job.status = JobStatus.RUNNING.value
            job.locked_at = now
            job.attempts += 1
            self.session.commit()
        return job

    def process(self, job: Job) -> None:
        try:
            if job.kind == "submit_batch":
                self._submit_batch(job)
            elif job.kind == "query_batch":
                self._query_batch(job)
            else:
                raise ValueError(f"unknown job kind: {job.kind}")
            job.status = JobStatus.DONE.value
            self.session.commit()
        except Exception as exc:
            job.last_error = str(exc)
            if job.attempts >= 8:
                job.status = JobStatus.FAILED.value
            else:
                job.status = JobStatus.PENDING.value
                job.run_after = datetime.now(UTC) + timedelta(
                    seconds=min(2**job.attempts * 5, settings.query_max_delay_seconds)
                )
            self.session.commit()
            raise

    def _batch_events(self, batch: Batch) -> list[Event]:
        return list(
            self.session.scalars(
                select(Event)
                .join(BatchEvent, BatchEvent.event_id == Event.id)
                .where(BatchEvent.batch_id == batch.id)
            )
        )

    def _submit_batch(self, job: Job) -> None:
        batch = self.session.get(Batch, job.aggregate_id)
        if not batch or not batch.request_xml:
            raise ValueError("batch does not exist or has no request XML")
        selection = get_schema_catalog().select("batch", batch.environment)
        validate_xml(batch.request_xml, selection.path)
        response = self._client_for_batch(batch).submit_batch(batch.request_xml)
        batch.response_xml = response.body
        if response.status_code == 201:
            parsed = parse_reinf_response(response.body)
            if not parsed.protocol:
                raise ValueError("EFD-Reinf accepted the batch but did not return a protocol")
            batch.protocol = parsed.protocol
            batch.status = BatchStatus.SUBMITTED.value
            for event in self._batch_events(batch):
                record_event_history(
                    self.session, event, "submitted", f"Protocolo {parsed.protocol}"
                )
            batch.next_query_at = datetime.now(UTC) + timedelta(
                seconds=settings.query_initial_delay_seconds
            )
            self.session.add(
                Job(
                    kind="query_batch",
                    aggregate_id=batch.id,
                    run_after=batch.next_query_at,
                    payload={"protocol": parsed.protocol},
                )
            )
        elif response.status_code in (429, 500, 503):
            raise RuntimeError(f"temporary EFD-Reinf error: HTTP {response.status_code}")
        else:
            batch.status = BatchStatus.REJECTED.value
            for event in self._batch_events(batch):
                record_event_history(
                    self.session,
                    event,
                    "rejected",
                    f"Lote recusado na recepção (HTTP {response.status_code})",
                )
            raise RuntimeError(f"EFD-Reinf rejected the batch: HTTP {response.status_code}")

    def _query_batch(self, job: Job) -> None:
        batch = self.session.get(Batch, job.aggregate_id)
        if not batch or not batch.protocol:
            raise ValueError("batch does not have a protocol")
        response = self._client_for_batch(batch).query_batch(batch.protocol)
        if response.status_code in (429, 500, 503):
            raise RuntimeError(f"temporary EFD-Reinf error: HTTP {response.status_code}")
        if response.status_code != 200:
            raise RuntimeError(f"unexpected query response: HTTP {response.status_code}")
        batch.response_xml = response.body
        batch.query_attempts += 1
        parsed = parse_reinf_response(response.body)
        if parsed.response_code == "1":
            batch.status = BatchStatus.PROCESSING.value
            delay = min(
                settings.query_initial_delay_seconds * (2**batch.query_attempts),
                settings.query_max_delay_seconds,
            )
            batch.next_query_at = datetime.now(UTC) + timedelta(seconds=delay)
            self.session.add(
                Job(
                    kind="query_batch",
                    aggregate_id=batch.id,
                    run_after=batch.next_query_at,
                    payload={"protocol": batch.protocol},
                )
            )
            return
        batch.status = (
            BatchStatus.PROCESSED.value
            if parsed.response_code == "2"
            else BatchStatus.PARTIAL.value
        )
        events = list(
            self.session.scalars(
                select(Event)
                .join(BatchEvent, BatchEvent.event_id == Event.id)
                .where(BatchEvent.batch_id == batch.id)
            )
        )
        by_xml_id = {event.event_xml_id: event for event in events}
        for result in parsed.events:
            event = by_xml_id.get(result.event_xml_id or "")
            if not event:
                continue
            if result.receipt_number:
                event.status = EventStatus.ACCEPTED.value
                if event.event_type == "R-1000":
                    _record_accepted_r1000(
                        self.session,
                        event,
                        result.receipt_number,
                        response.body,
                    )
                record_event_history(
                    self.session, event, "accepted", f"Recibo {result.receipt_number}"
                )
                if event.event_type == "R-9000":
                    from .exclusion import apply_accepted_exclusion

                    apply_accepted_exclusion(self.session, event)
                self.session.add(
                    Receipt(
                        event_id=event.id,
                        receipt_number=result.receipt_number,
                        event_xml_id=event.event_xml_id,
                        received_at=datetime.now(UTC),
                        response_xml=response.body,
                    )
                )
            elif result.occurrences:
                event.status = EventStatus.REJECTED.value
                event.error_code = result.occurrences[0].code
                event.error_message = result.occurrences[0].description
                record_event_history(
                    self.session,
                    event,
                    "rejected",
                    f"{event.error_code} - {event.error_message}",
                )
