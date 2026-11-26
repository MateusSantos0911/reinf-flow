from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from lxml import etree
from sqlalchemy import select
from sqlalchemy.orm import Session

from .event_id import normalize_registration
from .models import R1000Preflight
from .reinf_client import ReinfClient, ReinfHttpResponse
from .xml_utils import parse_xml


@dataclass(frozen=True)
class ReceiptQueryOccurrence:
    occurrence_type: str | None
    location: str | None
    description: str | None


@dataclass(frozen=True)
class ReceiptQueryEvent:
    event_id: str | None
    receipt_number: str | None
    event_status: str | None
    valid_from: str | None
    valid_to: str | None

    def is_active_for(self, period: str) -> bool:
        # The restricted-environment receipt query currently omits
        # ``situacaoEvento`` for R-1000 even when it returns the matching
        # validity record. An explicit non-active status must still win, but
        # an omitted optional status is considered active when the validity
        # interval covers the requested period.
        return (
            self.event_status in (None, "1")
            and (self.valid_from is None or self.valid_from <= period)
            and (self.valid_to is None or self.valid_to >= period)
        )


@dataclass(frozen=True)
class ReceiptQueryResult:
    response_code: str | None
    description: str | None
    events: list[ReceiptQueryEvent] = field(default_factory=list)
    occurrences: list[ReceiptQueryOccurrence] = field(default_factory=list)


def _text(node: etree._Element, local_name: str) -> str | None:
    values = node.xpath(f".//*[local-name()='{local_name}']/text()")
    return str(values[0]).strip() if values else None


def parse_receipt_query_response(xml: str) -> ReceiptQueryResult:
    root = parse_xml(xml)
    events = [
        ReceiptQueryEvent(
            event_id=node.get("id"),
            receipt_number=_text(node, "nrRecibo"),
            event_status=_text(node, "situacaoEvento"),
            valid_from=_text(node, "iniValid"),
            valid_to=_text(node, "fimValid"),
        )
        for node in root.xpath(
            ".//*[local-name()='retornoEventos']/*[local-name()='evento']"
        )
    ]
    occurrences = [
        ReceiptQueryOccurrence(
            occurrence_type=_text(node, "tpOcorr"),
            location=_text(node, "localErroAviso"),
            description=_text(node, "dscResp"),
        )
        for node in root.xpath(".//*[local-name()='regOcorrs']")
    ]
    return ReceiptQueryResult(
        response_code=_text(root, "cdRetorno"),
        description=_text(root, "descRetorno"),
        events=events,
        occurrences=occurrences,
    )


def _save_result(
    session: Session,
    *,
    registration_type: int,
    taxpayer_number: str,
    environment: int,
    period: str,
    response: ReinfHttpResponse,
    parsed: ReceiptQueryResult | None,
    status: str,
    active_event: ReceiptQueryEvent | None = None,
) -> R1000Preflight:
    row = session.scalar(
        select(R1000Preflight).where(
            R1000Preflight.registration_type == registration_type,
            R1000Preflight.taxpayer_number == taxpayer_number,
            R1000Preflight.environment == environment,
            R1000Preflight.period == period,
        )
    )
    if row is None:
        row = R1000Preflight(
            registration_type=registration_type,
            taxpayer_number=taxpayer_number,
            environment=environment,
            period=period,
        )
        session.add(row)
    row.status = status
    row.active = status == "active"
    row.receipt_number = active_event.receipt_number if active_event else None
    row.event_status = active_event.event_status if active_event else None
    row.valid_from = active_event.valid_from if active_event else None
    row.valid_to = active_event.valid_to if active_event else None
    row.response_code = parsed.response_code if parsed else None
    row.response_description = parsed.description if parsed else None
    row.response_xml = response.body
    row.http_status = response.status_code
    row.checked_at = datetime.now(UTC)
    session.commit()
    session.refresh(row)
    return row


def refresh_r1000_preflight(
    session: Session,
    client: ReinfClient,
    registration_type: int,
    registration_number: str,
    period: str,
    environment: int,
) -> R1000Preflight:
    number = normalize_registration(registration_number)
    response = client.query_receipt(f"R1000/{registration_type}/{number}")
    if response.status_code == 404:
        return _save_result(
            session,
            registration_type=registration_type,
            taxpayer_number=number,
            environment=environment,
            period=period,
            response=response,
            parsed=None,
            status="missing",
        )
    if response.status_code != 200:
        return _save_result(
            session,
            registration_type=registration_type,
            taxpayer_number=number,
            environment=environment,
            period=period,
            response=response,
            parsed=None,
            status="error",
        )
    try:
        parsed = parse_receipt_query_response(response.body)
    except (ValueError, etree.XMLSyntaxError):
        return _save_result(
            session,
            registration_type=registration_type,
            taxpayer_number=number,
            environment=environment,
            period=period,
            response=response,
            parsed=None,
            status="error",
        )
    active_event = next((event for event in parsed.events if event.is_active_for(period)), None)
    status = "active" if active_event else ("missing" if parsed.response_code == "0" else "inactive")
    if parsed.response_code == "3":
        status = "error"
    return _save_result(
        session,
        registration_type=registration_type,
        taxpayer_number=number,
        environment=environment,
        period=period,
        response=response,
        parsed=parsed,
        status=status,
        active_event=active_event,
    )
