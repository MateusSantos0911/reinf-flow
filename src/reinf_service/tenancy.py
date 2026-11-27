from __future__ import annotations

import uuid
from contextvars import ContextVar

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

current_company_id: ContextVar[uuid.UUID | None] = ContextVar(
    "reinf_current_company_id", default=None
)
current_user_id: ContextVar[uuid.UUID | None] = ContextVar("reinf_current_user_id", default=None)


class TenantScoped:
    """Marker/mixin for rows that must be isolated by company."""

    @declared_attr
    def company_id(cls) -> Mapped[uuid.UUID | None]:
        return mapped_column(
            ForeignKey("companies.id"), nullable=True, index=True
        )

