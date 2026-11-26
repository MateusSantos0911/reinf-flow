"""Add persistent authentication throttling."""

from alembic import op

from reinf_service.db import Base
from reinf_service.models import AuthThrottle

revision = "20260807_0004"
down_revision = "20260807_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind(), tables=[AuthThrottle.__table__])


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind(), tables=[AuthThrottle.__table__])

