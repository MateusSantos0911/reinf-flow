"""Initial EFD-Reinf event, batch, queue, receipt and reference tables."""

from alembic import op

from reinf_service.db import Base
from reinf_service.models import (
    Batch,
    BatchEvent,
    Event,
    Job,
    Receipt,
    ReferenceCode,
)

INITIAL_TABLES = (
    Event.__table__,
    Batch.__table__,
    BatchEvent.__table__,
    Receipt.__table__,
    Job.__table__,
    ReferenceCode.__table__,
)

revision = "20260807_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind(), tables=INITIAL_TABLES)


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind(), tables=INITIAL_TABLES)
