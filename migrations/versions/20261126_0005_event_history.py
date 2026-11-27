"""Add the event history timeline (Exc./Rec./Val. and Histórico do evento)."""

from alembic import op

from reinf_service.db import Base
from reinf_service.models import EventHistory

revision = "20261126_0005"
down_revision = "20260807_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind(), tables=[EventHistory.__table__])


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind(), tables=[EventHistory.__table__])
