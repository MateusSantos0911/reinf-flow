from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from .event_schemas import StrictModel


class EventResponse(StrictModel):
    id: UUID
    event_xml_id: str
    event_type: str
    period: str
    status: str
    content_hash: str | None
    created_at: datetime


class EventListResponse(EventResponse):
    external_id: str | None
    taxpayer_number: str
    environment: int
    error_code: str | None
    error_message: str | None
    validated: bool = False
    has_receipt: bool = False
    excluded: bool = False
    receipt_number: str | None = None
    editable: bool = False
    document: str | None = None


class BatchCreateRequest(StrictModel):
    event_ids: list[UUID] = Field(min_length=1, max_length=50)


class PipelineGroupRequest(StrictModel):
    event_type: Literal["R-1000", "R-2010", "R-2020", "R-4010", "R-4020", "R-4099", "R-9000"]
    taxpayer_number: str = Field(pattern=r"^[0-9A-Z]{8,14}$")
    period: str = Field(pattern=r"^20[1-9][0-9]-(0[1-9]|1[0-2])$")
    environment: Literal[1, 2]


class ExclusionCreateRequest(StrictModel):
    event_ids: list[UUID] = Field(min_length=1, max_length=500)


class BatchEventSummary(StrictModel):
    id: UUID
    event_xml_id: str
    event_type: str
    period: str
    status: str
    receipt_number: str | None
    receipt_status: str | None


class BatchResponse(StrictModel):
    id: UUID
    taxpayer_number: str
    environment: int
    status: str
    protocol: str | None
    event_ids: list[UUID]
    events: list[BatchEventSummary]
    created_at: datetime


class BatchTransmitRequest(StrictModel):
    confirmation: Literal["restricted", "production"]


class ReferenceLookupResponse(StrictModel):
    event_type: str
    nature_code: str
    description: str
    resident_abroad: bool
    tax: str
    tax_classification: str | None
    revenue_code: str
    assessment_period: str
    valid_from: date
    valid_to: date | None


class R1000PreflightRequest(StrictModel):
    registration_type: Literal[1, 2]
    registration_number: str = Field(min_length=8, max_length=14, pattern=r"^[0-9A-Z]+$")
    period: str = Field(pattern=r"^20[1-9][0-9]-(0[1-9]|1[0-2])$")


class R1000PreflightResponse(StrictModel):
    registration_type: int
    taxpayer_number: str
    environment: int
    period: str
    status: str
    active: bool
    receipt_number: str | None
    event_status: str | None
    valid_from: str | None
    valid_to: str | None
    response_code: str | None
    response_description: str | None
    http_status: int | None
    checked_at: datetime


class RuleOverlayResponse(StrictModel):
    id: str
    source: str
    event_type: str
    valid_from: date
    valid_to: date | None = None
    nature_codes: list[str]
    context: str
    field: str
    effect: str
    values: list[int]
    description: str


class ImportResult(StrictModel):
    imported: int
    failed: int
    event_ids: list[UUID]
    errors: list[dict]
    existing: list[dict] = Field(default_factory=list)
    rows_read: int | None = None
    filename: str | None = None


class ImportReportRequest(StrictModel):
    filename: str | None = Field(default=None, max_length=255)
    rows_read: int | None = None
    imported: int = 0
    failed: int = 0
    event_ids: list[UUID] = Field(default_factory=list)
    errors: list[dict] = Field(default_factory=list, max_length=20000)
    existing: list[dict] = Field(default_factory=list, max_length=20000)


class ImportPrepareRequest(StrictModel):
    event_ids: list[UUID] = Field(min_length=1, max_length=5000)
