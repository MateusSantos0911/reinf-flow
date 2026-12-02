from __future__ import annotations

import re
import time
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated
from uuid import UUID

import httpx
import uvicorn
from fastapi import (
    Depends,
    FastAPI,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .api_schemas import (
    BatchCreateRequest,
    BatchResponse,
    BatchTransmitRequest,
    EventListResponse,
    EventResponse,
    ExclusionCreateRequest,
    ImportPrepareRequest,
    ImportReportRequest,
    ImportResult,
    PipelineGroupRequest,
    R1000PreflightRequest,
    R1000PreflightResponse,
    ReferenceLookupResponse,
    RuleOverlayResponse,
)
from .auth import AuthTenantMiddleware
from .auth import router as auth_router
from .bulk_import import ImportFormatError, parse_import_detailed
from .certificate_store import load_company_certificate
from .config import settings
from .db import Base, engine, get_session
from .event_schemas import R4010Request, R4020Request, R4099Request
from .excel_export import build_batches_workbook
from .exclusion import monitor_summary, request_exclusions
from .history import event_details, event_flags, primary_document, record_event_history
from .import_flow import prepare_events
from .import_report import BRASILIA, build_import_report
from .models import (
    Batch,
    BatchEvent,
    BatchStatus,
    Event,
    EventHistory,
    EventStatus,
    Job,
    JobStatus,
    Receipt,
)
from .pipeline import batch_group, build_summary, sign_group
from .preflight import refresh_r1000_preflight
from .r1000 import R1000Request
from .r2000 import R2010Request, R2020Request
from .reinf_client import ReinfClient
from .rule_engine import get_rule_engine
from .schema_catalog import SchemaReleaseUnavailable, get_schema_catalog
from .services import (
    WorkerService,
    create_batch_record,
    create_event,
    get_batch,
    lookup_reference_codes,
)
from .signing import A1Certificate, load_a1_certificate, sign_event_xml
from .xsd_validation import validate_xml

certificate: A1Certificate | None = None
certificate_error: str | None = None
SessionDep = Annotated[Session, Depends(get_session)]
STATIC_DIR = Path(__file__).with_name("static")
TEMPLATE_PATH = STATIC_DIR / "modelo-importacao-efd-reinf.xlsx"


def require_local_request(request: Request) -> None:
    """Remote fiscal details require authentication; legacy mode remains local-only."""
    if settings.auth_enabled:
        return
    client_host = request.client.host if request.client else ""
    if client_host not in {"127.0.0.1", "::1", "testclient"}:
        raise HTTPException(
            status_code=403,
            detail="fiscal XML details are available only from the local computer",
        )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global certificate, certificate_error
    Base.metadata.create_all(bind=engine)
    certificate = None
    certificate_error = None
    if settings.pfx_path and not settings.auth_enabled:
        try:
            certificate = load_a1_certificate(settings.pfx_path, settings.pfx_password)
        except (OSError, TypeError, ValueError) as exc:
            certificate_error = str(exc)
    yield


app = FastAPI(
    title="Reinf Flow — Mensageria EFD-Reinf",
    version="0.2.0",
    description="Geração, assinatura, lote e acompanhamento de eventos EFD-Reinf.",
    lifespan=lifespan,
)

app.add_middleware(AuthTenantMiddleware)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))
app.include_router(auth_router)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def to_event_response(event: Event) -> EventResponse:
    return EventResponse(
        id=event.id,
        event_xml_id=event.event_xml_id,
        event_type=event.event_type,
        period=event.period,
        status=event.status,
        content_hash=event.content_hash,
        created_at=event.created_at,
    )


def to_event_list_response(event: Event) -> EventListResponse:
    return EventListResponse(
        id=event.id,
        external_id=event.external_id,
        taxpayer_number=event.taxpayer_number,
        event_xml_id=event.event_xml_id,
        event_type=event.event_type,
        period=event.period,
        environment=event.environment,
        status=event.status,
        content_hash=event.content_hash,
        error_code=event.error_code,
        error_message=event.error_message,
        created_at=event.created_at,
        **event_flags(event),
        document=primary_document(event),
    )


def to_batch_response(batch) -> BatchResponse:
    links = sorted(batch.events, key=lambda item: item.position)
    event_summaries = []
    for link in links:
        event = link.event
        receipts = sorted(event.receipts, key=lambda item: item.created_at, reverse=True)
        latest_receipt = receipts[0] if receipts else None
        event_summaries.append(
            {
                "id": event.id,
                "event_xml_id": event.event_xml_id,
                "event_type": event.event_type,
                "period": event.period,
                "status": event.status,
                "receipt_number": latest_receipt.receipt_number if latest_receipt else None,
                "receipt_status": latest_receipt.status if latest_receipt else None,
            }
        )
    return BatchResponse(
        id=batch.id,
        taxpayer_number=batch.taxpayer_number,
        environment=batch.environment,
        status=batch.status,
        protocol=batch.protocol,
        event_ids=[item.event_id for item in links],
        events=event_summaries,
        created_at=batch.created_at,
    )


@app.get("/", include_in_schema=False)
def web_interface() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/login", include_in_schema=False)
def login_interface() -> FileResponse:
    return FileResponse(STATIC_DIR / "login.html")


def active_certificate(session: Session, request: Request) -> A1Certificate:
    if settings.auth_enabled:
        company = getattr(request.state, "company", None)
        if company is None:
            raise HTTPException(status_code=401, detail="authentication required")
        try:
            return load_company_certificate(session, company.id)
        except (RuntimeError, TypeError, ValueError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
    if certificate is None:
        raise HTTPException(status_code=503, detail="o certificado A1 não está configurado (Administração › Certificado)")
    return certificate


@app.get("/health")
def health() -> dict:
    schema = get_schema_catalog().verify(settings.environment)
    return {
        "status": "ok",
        "environment": settings.environment,
        "certificate_loaded": certificate is not None,
        "certificate_configured": settings.pfx_path is not None,
        "certificate_file_exists": bool(settings.pfx_path and settings.pfx_path.is_file()),
        "certificate_password_configured": bool(settings.pfx_password),
        "certificate_error": certificate_error,
        "schema": schema,
    }


@app.get("/api/v1/import/template", include_in_schema=False)
def download_import_template() -> FileResponse:
    if not TEMPLATE_PATH.is_file():
        raise HTTPException(status_code=404, detail="import template is not available")
    return FileResponse(
        TEMPLATE_PATH,
        filename="modelo-importacao-efd-reinf.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.post("/api/v1/import/events", response_model=ImportResult)
async def import_events(
    session: SessionDep,
    file: Annotated[UploadFile, File()],
) -> ImportResult:
    data = await file.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="file exceeds the 15 MB limit")
    try:
        outcome = parse_import_detailed(data, file.filename or "")
    except ImportFormatError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    def entry(sheet: str | None, row: int | None, **extra) -> dict:
        key = (sheet, row)
        return {
            "sheet": sheet,
            "row": row,
            "data": outcome.rows.get(key, {}),
            "brief": outcome.briefs.get(key, {}),
            **extra,
        }

    def rows_of(payload: dict, first_row: int, event_type: str) -> tuple[str, list[int]]:
        return outcome.record_rows.get(payload.get("external_id"), (event_type, [first_row]))

    imported_ids = []
    errors = [
        entry(item.get("sheet"), item["row"], external_id=None, message=item["message"])
        for item in outcome.errors
    ]
    existing = []
    models = {
        "R-4010": R4010Request,
        "R-4020": R4020Request,
        "R-2010": R2010Request,
        "R-2020": R2020Request,
    }
    for row_number, event_type, payload in outcome.records:
        sheet, rows = rows_of(payload, row_number, event_type)
        try:
            request = models[event_type].model_validate(payload)
            previous = None
            if request.external_id:
                previous = session.scalar(
                    select(Event).where(Event.external_id == request.external_id)
                )
            if previous is not None:
                existing.extend(
                    entry(
                        sheet,
                        row,
                        external_id=request.external_id,
                        event_id=str(previous.id),
                        status=previous.status,
                    )
                    for row in rows
                )
                continue
            event = create_event(session, event_type, request, None)
            imported_ids.append(event.id)
        except (ValidationError, ValueError, SchemaReleaseUnavailable) as exc:
            session.rollback()
            message = str(exc)
            if isinstance(exc, ValidationError):
                message = "; ".join(
                    str(item.get("msg", "")).removeprefix("Value error, ") for item in exc.errors()
                )
            errors.extend(
                entry(sheet, row, external_id=payload.get("external_id"), message=message)
                for row in rows
            )
    errors.sort(key=lambda item: (item["sheet"] or "", item["row"] is None, item["row"] or 0))
    existing.sort(key=lambda item: (item["sheet"] or "", item["row"] or 0))
    return ImportResult(
        imported=len(imported_ids),
        failed=len(errors),
        event_ids=imported_ids,
        errors=errors,
        existing=existing,
        rows_read=len(outcome.rows) or None,
        filename=file.filename,
    )


@app.post("/api/v1/import/report")
def import_report(payload: ImportReportRequest) -> Response:
    """Excel com as linhas que não entraram e o motivo (gerado na hora, não fica salvo)."""
    content = build_import_report(
        payload.filename or "", payload.rows_read, payload.imported, payload.errors, payload.existing
    )
    stamp = datetime.now(BRASILIA).strftime("%Y%m%d-%H%M")
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="relatorio-importacao-{stamp}.xlsx"'},
    )


@app.post("/api/v1/import/prepare")
def prepare_import(payload: ImportPrepareRequest, request: Request, session: SessionDep) -> dict:
    """Assina os eventos importados e monta os lotes. Não transmite."""
    request_certificate = active_certificate(session, request)

    def schema_path_for(event_type: str, environment: int):
        return get_schema_catalog().select(event_type, environment).path

    client = ReinfClient(settings.base_url, request_certificate)
    try:
        return prepare_events(
            session, request_certificate, schema_path_for, client, payload.event_ids
        )
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SchemaReleaseUnavailable as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/v1/events/r1000", response_model=EventResponse, status_code=status.HTTP_201_CREATED)
def post_r1000(payload: R1000Request, session: SessionDep) -> EventResponse:
    try:
        return to_event_response(create_event(session, "R-1000", payload, None))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SchemaReleaseUnavailable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/v1/events/r4010", response_model=EventResponse, status_code=status.HTTP_201_CREATED)
def post_r4010(payload: R4010Request, session: SessionDep) -> EventResponse:
    try:
        return to_event_response(create_event(session, "R-4010", payload, None))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SchemaReleaseUnavailable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/v1/events/r4020", response_model=EventResponse, status_code=status.HTTP_201_CREATED)
def post_r4020(payload: R4020Request, session: SessionDep) -> EventResponse:
    try:
        return to_event_response(create_event(session, "R-4020", payload, None))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SchemaReleaseUnavailable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/v1/events/r4099", response_model=EventResponse, status_code=status.HTTP_201_CREATED)
def post_r4099(payload: R4099Request, session: SessionDep) -> EventResponse:
    try:
        return to_event_response(create_event(session, "R-4099", payload, None))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SchemaReleaseUnavailable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/v1/events/r2010", response_model=EventResponse, status_code=status.HTTP_201_CREATED)
def post_r2010(payload: R2010Request, session: SessionDep) -> EventResponse:
    try:
        return to_event_response(create_event(session, "R-2010", payload, None))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/v1/events/r2020", response_model=EventResponse, status_code=status.HTTP_201_CREATED)
def post_r2020(payload: R2020Request, session: SessionDep) -> EventResponse:
    try:
        return to_event_response(create_event(session, "R-2020", payload, None))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _event_documents(event: Event) -> set[str]:
    """Documentos de um evento usados na pesquisa (CPF/CNPJ de beneficiário, prestador etc.)."""
    payload = event.payload or {}
    values = {
        event.taxpayer_number,
        payload.get("beneficiary_cpf"),
        payload.get("beneficiary_cnpj"),
        payload.get("provider_cnpj"),
        payload.get("establishment_cnpj"),
        (payload.get("establishment") or {}).get("registration_number"),
        (payload.get("taker") or {}).get("registration_number"),
    }
    return {str(value) for value in values if value}


@app.get("/api/v1/events", response_model=list[EventListResponse])
def list_events(
    session: SessionDep,
    event_type: Annotated[str | None, Query(pattern=r"^R-(1000|2010|2020|4010|4020|4099|9000)$")] = None,
    event_status: Annotated[str | None, Query(alias="status")] = None,
    period: Annotated[str | None, Query(pattern=r"^20[1-9][0-9]-(0[1-9]|1[0-2])$")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    document: Annotated[str | None, Query(max_length=20)] = None,
    receipt: Annotated[str | None, Query(max_length=52)] = None,
) -> list[EventListResponse]:
    query = select(Event).options(selectinload(Event.receipts), selectinload(Event.batches))
    if event_type:
        query = query.where(Event.event_type == event_type)
    if event_status:
        query = query.where(Event.status == event_status)
    if period:
        query = query.where(Event.period == period)
    digits = re.sub(r"[^0-9A-Za-z]", "", document or "").upper()
    receipt_text = (receipt or "").strip()
    if not digits and not receipt_text:
        rows = session.scalars(query.order_by(Event.created_at.desc()).limit(limit))
        return [to_event_list_response(event) for event in rows]
    found = []
    for event in session.scalars(query.order_by(Event.created_at.desc()).limit(5000)):
        if digits and not any(digits in value for value in _event_documents(event)):
            continue
        if receipt_text and not any(receipt_text in item.receipt_number for item in event.receipts):
            continue
        found.append(to_event_list_response(event))
        if len(found) >= limit:
            break
    return found


@app.get("/api/v1/events/{event_id}", response_model=EventResponse)
def get_event(event_id: UUID, session: SessionDep) -> EventResponse:
    event = session.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=404, detail="event not found")
    return to_event_response(event)


@app.get("/api/v1/events/{event_id}/details")
def get_event_details(event_id: UUID, session: SessionDep) -> dict:
    event = session.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=404, detail="evento não encontrado")
    return event_details(session, event)


EDIT_MODELS = {
    "R-1000": R1000Request,
    "R-4010": R4010Request,
    "R-4020": R4020Request,
    "R-4099": R4099Request,
    "R-2010": R2010Request,
    "R-2020": R2020Request,
}


@app.put("/api/v1/events/{event_id}", response_model=EventResponse)
def edit_event(event_id: UUID, payload: dict, session: SessionDep) -> EventResponse:
    """Substitui um evento ainda não enviado por uma nova versão (novo XML e novo Id)."""
    old = session.get(Event, event_id)
    if not old:
        raise HTTPException(status_code=404, detail="evento não encontrado")
    if not event_flags(old)["editable"]:
        raise HTTPException(
            status_code=409,
            detail="só é possível editar eventos aguardando assinatura ou assinados que ainda "
            "não entraram em lote",
        )
    model = EDIT_MODELS.get(old.event_type)
    if model is None:
        raise HTTPException(status_code=409, detail=f"edição do {old.event_type} não disponível")
    try:
        request = model.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False)) from exc
    old_xml_id = old.event_xml_id
    previous = [
        (row.action, row.detail, row.user_id, row.created_at)
        for row in session.scalars(
            select(EventHistory)
            .where(EventHistory.event_id == old.id)
            .order_by(EventHistory.created_at)
        )
    ]
    try:
        for row in session.scalars(select(EventHistory).where(EventHistory.event_id == old.id)):
            session.delete(row)
        session.delete(old)
        session.flush()
        new = create_event(session, old.event_type, request, None)
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception:
        session.rollback()
        raise
    for action, detail, user_id, created_at in previous:
        session.add(
            EventHistory(
                event_id=new.id,
                company_id=new.company_id,
                action=action,
                detail=detail,
                user_id=user_id,
                created_at=created_at,
            )
        )
    replaced = f" (Id anterior: {old_xml_id})" if old_xml_id != new.event_xml_id else ""
    record_event_history(
        session, new, "edited", f"Nova versão gerada pela edição{replaced}. Assine novamente."
    )
    session.commit()
    return to_event_response(new)


@app.post("/api/v1/events/{event_id}/correction", response_model=EventResponse)
def correct_event(event_id: UUID, payload: dict, session: SessionDep) -> EventResponse:
    """Gera um novo evento a partir de um rejeitado; o rejeitado fica no histórico."""
    original = session.get(Event, event_id)
    if not original:
        raise HTTPException(status_code=404, detail="evento não encontrado")
    if original.status not in {EventStatus.REJECTED.value, EventStatus.TECHNICAL_ERROR.value}:
        raise HTTPException(status_code=409, detail="só eventos com erro podem ser corrigidos")
    model = EDIT_MODELS.get(original.event_type)
    if model is None:
        raise HTTPException(
            status_code=409, detail=f"correção do {original.event_type} não disponível"
        )
    try:
        request = model.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False)) from exc
    if request.external_id and request.external_id == original.external_id:
        raise HTTPException(
            status_code=422,
            detail="use um identificador interno diferente do evento rejeitado",
        )
    try:
        new = create_event(session, original.event_type, request, None)
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    record_event_history(session, original, "corrected", f"Nova versão: {new.event_xml_id}")
    record_event_history(
        session, new, "edited", f"Correção do evento rejeitado {original.event_xml_id}"
    )
    session.commit()
    return to_event_response(new)


@app.post("/api/v1/exclusions")
def post_exclusions(payload: ExclusionCreateRequest, session: SessionDep) -> dict:
    try:
        return request_exclusions(session, payload.event_ids)
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/v1/monitor")
def read_monitor(session: SessionDep) -> dict:
    return monitor_summary(session)


@app.get("/api/v1/events/{event_id}/xml")
def get_event_xml(
    event_id: UUID,
    session: SessionDep,
    signed: bool = True,
) -> Response:
    event = session.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=404, detail="event not found")
    xml = event.signed_xml if signed else event.unsigned_xml
    if not xml:
        raise HTTPException(status_code=409, detail="requested XML is not available")
    return Response(content=xml, media_type="application/xml")


@app.post("/api/v1/events/{event_id}/sign", response_model=EventResponse)
def sign_event(event_id: UUID, request: Request, session: SessionDep) -> EventResponse:
    request_certificate = active_certificate(session, request)
    event = session.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=404, detail="event not found")
    if not event.unsigned_xml:
        raise HTTPException(status_code=409, detail="event has no unsigned XML")
    signed = sign_event_xml(event.unsigned_xml, request_certificate)
    import hashlib

    event.signed_xml = signed.decode("utf-8")
    selection = get_schema_catalog().select(event.event_type, event.environment)
    validate_xml(signed, selection.path)
    event.content_hash = hashlib.sha256(signed).hexdigest()
    event.status = EventStatus.SIGNED.value
    record_event_history(session, event, "signed")
    session.commit()
    return to_event_response(event)


@app.post("/api/v1/batches", response_model=BatchResponse, status_code=status.HTTP_201_CREATED)
def post_batch(payload: BatchCreateRequest, session: SessionDep) -> BatchResponse:
    try:
        batch = create_batch_record(session, payload.event_ids)
        batch = get_batch(session, batch.id)
        return to_batch_response(batch)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SchemaReleaseUnavailable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/v1/batches/{batch_id}/transmit", response_model=BatchResponse)
def transmit_batch(
    batch_id: UUID,
    payload: BatchTransmitRequest,
    request: Request,
    session: SessionDep,
) -> BatchResponse:
    request_certificate = active_certificate(session, request)
    batch = get_batch(session, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="batch not found")
    expected_confirmation = "restricted" if batch.environment == 2 else "production"
    if payload.confirmation != expected_confirmation:
        raise HTTPException(
            status_code=422,
            detail=f"confirmation must be {expected_confirmation} for this batch",
        )
    terminal = {
        BatchStatus.PROCESSED.value,
        BatchStatus.PARTIAL.value,
        BatchStatus.REJECTED.value,
        BatchStatus.TECHNICAL_ERROR.value,
    }
    if batch.status in terminal:
        return to_batch_response(batch)
    if batch.status not in {
        BatchStatus.QUEUED.value,
        BatchStatus.SUBMITTED.value,
        BatchStatus.PROCESSING.value,
    }:
        raise HTTPException(status_code=409, detail=f"batch cannot be transmitted: {batch.status}")

    service = WorkerService(session, ReinfClient(settings.base_url, request_certificate))
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        batch = get_batch(session, batch_id)
        if batch.status in terminal:
            return to_batch_response(batch)
        job = session.scalar(
            select(Job)
            .where(
                Job.aggregate_id == batch_id,
                Job.status == JobStatus.PENDING.value,
                Job.run_after <= datetime.now(UTC),
            )
            .order_by(Job.run_after, Job.created_at)
            .limit(1)
        )
        if job is None:
            time.sleep(0.5)
            continue
        job.status = JobStatus.RUNNING.value
        job.locked_at = datetime.now(UTC)
        job.attempts += 1
        session.commit()
        try:
            service.process(job)
        except (httpx.HTTPError, RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    batch = get_batch(session, batch_id)
    return to_batch_response(batch)


@app.get("/api/v1/pipeline")
def read_pipeline(session: SessionDep) -> dict:
    return build_summary(session)


@app.post("/api/v1/pipeline/sign")
def pipeline_sign(payload: PipelineGroupRequest, request: Request, session: SessionDep) -> dict:
    request_certificate = active_certificate(session, request)

    def schema_path_for(event_type: str, environment: int):
        return get_schema_catalog().select(event_type, environment).path

    try:
        signed = sign_group(
            session,
            request_certificate,
            schema_path_for,
            payload.event_type,
            payload.taxpayer_number,
            payload.period,
            payload.environment,
        )
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SchemaReleaseUnavailable as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"signed": signed}


@app.post("/api/v1/pipeline/batch")
def pipeline_batch(payload: PipelineGroupRequest, session: SessionDep) -> dict:
    try:
        batches = batch_group(
            session,
            payload.event_type,
            payload.taxpayer_number,
            payload.period,
            payload.environment,
        )
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SchemaReleaseUnavailable as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"batches": [str(batch.id) for batch in batches]}


@app.post("/api/v1/preflight/r1000", response_model=R1000PreflightResponse)
def post_r1000_preflight(
    payload: R1000PreflightRequest,
    request: Request,
    session: SessionDep,
) -> R1000PreflightResponse:
    client = ReinfClient(settings.base_url, active_certificate(session, request))
    try:
        result = refresh_r1000_preflight(
            session,
            client,
            payload.registration_type,
            payload.registration_number,
            payload.period,
            settings.tp_amb,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"R-1000 query failed: {exc}") from exc
    return R1000PreflightResponse.model_validate(result, from_attributes=True)


@app.get("/api/v1/batches", response_model=list[BatchResponse])
def list_batches(
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[BatchResponse]:
    rows = session.scalars(
        select(Batch)
        .options(
            selectinload(Batch.events).selectinload(BatchEvent.event).selectinload(Event.receipts)
        )
        .order_by(Batch.created_at.desc())
        .limit(limit)
    )
    return [to_batch_response(batch) for batch in rows]


@app.get("/api/v1/exports/batches.xlsx")
def export_batches_xlsx(
    session: SessionDep,
    _local_access: Annotated[None, Depends(require_local_request)],
    event_type: Annotated[str | None, Query(pattern=r"^R-(1000|2010|2020|4010|4020|4099|9000)$")] = None,
    batch_status: Annotated[str | None, Query(alias="status")] = None,
    period: Annotated[str | None, Query(pattern=r"^20[1-9][0-9]-(0[1-9]|1[0-2])$")] = None,
    receipt: Annotated[str | None, Query(pattern=r"^(with|without)$")] = None,
) -> Response:
    batches = list(
        session.scalars(
            select(Batch)
            .options(
                selectinload(Batch.events)
                .selectinload(BatchEvent.event)
                .selectinload(Event.receipts)
            )
            .order_by(Batch.created_at.desc())
        )
    )
    workbook = build_batches_workbook(
        batches,
        event_type=event_type,
        batch_status=batch_status,
        period=period,
        receipt_mode=receipt,
    )
    filename = f"efd-reinf-lotes-recibos-{datetime.now(UTC):%Y%m%d-%H%M%S}.xlsx"
    return Response(
        content=workbook,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/v1/batches/{batch_id}", response_model=BatchResponse)
def read_batch(batch_id: UUID, session: SessionDep) -> BatchResponse:
    batch = get_batch(session, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="batch not found")
    return to_batch_response(batch)


@app.get("/api/v1/batches/{batch_id}/details")
def read_batch_details(
    batch_id: UUID,
    session: SessionDep,
    _local_access: Annotated[None, Depends(require_local_request)],
) -> dict:
    batch = get_batch(session, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="batch not found")
    event_details = []
    for link in sorted(batch.events, key=lambda item: item.position):
        event = session.get(Event, link.event_id)
        if event is None:
            continue
        receipts = session.scalars(
            select(Receipt).where(Receipt.event_id == event.id).order_by(Receipt.created_at.desc())
        )
        event_details.append(
            {
                "id": event.id,
                "event_xml_id": event.event_xml_id,
                "event_type": event.event_type,
                "period": event.period,
                "status": event.status,
                "error_code": event.error_code,
                "error_message": event.error_message,
                "receipts": [
                    {
                        "receipt_number": receipt.receipt_number,
                        "event_xml_id": receipt.event_xml_id,
                        "status": receipt.status,
                        "received_at": receipt.received_at or receipt.created_at,
                    }
                    for receipt in receipts
                ],
            }
        )
    return {
        "id": batch.id,
        "taxpayer_number": batch.taxpayer_number,
        "environment": batch.environment,
        "status": batch.status,
        "protocol": batch.protocol,
        "created_at": batch.created_at,
        "updated_at": batch.updated_at,
        "request_xml_available": bool(batch.request_xml),
        "response_xml_available": bool(batch.response_xml),
        "events": event_details,
    }


@app.get("/api/v1/batches/{batch_id}/xml")
def read_batch_xml(
    batch_id: UUID,
    session: SessionDep,
    _local_access: Annotated[None, Depends(require_local_request)],
    kind: Annotated[str, Query(pattern=r"^(request|response)$")] = "response",
    download: bool = False,
) -> Response:
    batch = get_batch(session, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="batch not found")
    xml = batch.request_xml if kind == "request" else batch.response_xml
    if not xml:
        raise HTTPException(status_code=409, detail=f"batch {kind} XML is not available")
    suffix = "envio" if kind == "request" else "retorno"
    disposition = "attachment" if download else "inline"
    return Response(
        content=xml,
        media_type="application/xml",
        headers={"Content-Disposition": f'{disposition}; filename="lote-{batch.id}-{suffix}.xml"'},
    )


@app.get("/api/v1/events/{event_id}/receipts")
def read_receipts(event_id: UUID, session: SessionDep) -> list[dict]:
    receipts = session.scalars(
        select(Receipt).where(Receipt.event_id == event_id).order_by(Receipt.created_at.desc())
    )
    return [
        {
            "receipt_number": receipt.receipt_number,
            "event_xml_id": receipt.event_xml_id,
            "status": receipt.status,
            "received_at": receipt.received_at,
        }
        for receipt in receipts
    ]


@app.get("/api/v1/reference-codes", response_model=list[ReferenceLookupResponse])
def reference_codes(
    event_type: Annotated[str, Query(pattern=r"^R-(4010|4020)$")],
    nature_code: Annotated[str, Query(pattern=r"^[0-9]{5}$")],
    effective_date: Annotated[date, Query()],
    session: SessionDep,
    resident_abroad: Annotated[bool | None, Query()] = None,
) -> list[ReferenceLookupResponse]:
    rows = lookup_reference_codes(session, event_type, nature_code, effective_date, resident_abroad)
    return [ReferenceLookupResponse.model_validate(row, from_attributes=True) for row in rows]


@app.get("/api/v1/reference-rules", response_model=list[RuleOverlayResponse])
def reference_rules(
    event_type: Annotated[str, Query(pattern=r"^R-(4010|4020)$")],
    nature_code: Annotated[str, Query(pattern=r"^[0-9]{5}$")],
    effective_date: Annotated[date, Query()],
    context: Annotated[str, Query(pattern=r"^(payment|rra)$")] = "payment",
) -> list[RuleOverlayResponse]:
    rules = get_rule_engine().applicable_rules(event_type, nature_code, effective_date, context)
    return [RuleOverlayResponse.model_validate(rule) for rule in rules]


def run() -> None:
    uvicorn.run("reinf_service.main:app", host="0.0.0.0", port=8000, reload=False)
