"""Add persisted R-1000 preflight results."""

import sqlalchemy as sa
from alembic import op

revision = "20260807_0002"
down_revision = "20260807_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "r1000_preflights" not in inspector.get_table_names():
        op.create_table(
            "r1000_preflights",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("registration_type", sa.Integer(), nullable=False),
            sa.Column("taxpayer_number", sa.String(length=14), nullable=False),
            sa.Column("environment", sa.Integer(), nullable=False),
            sa.Column("period", sa.String(length=7), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("active", sa.Boolean(), nullable=False),
            sa.Column("receipt_number", sa.String(length=52), nullable=True),
            sa.Column("event_status", sa.String(length=1), nullable=True),
            sa.Column("valid_from", sa.String(length=7), nullable=True),
            sa.Column("valid_to", sa.String(length=7), nullable=True),
            sa.Column("response_code", sa.String(length=5), nullable=True),
            sa.Column("response_description", sa.Text(), nullable=True),
            sa.Column("response_xml", sa.Text(), nullable=True),
            sa.Column("http_status", sa.Integer(), nullable=True),
            sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "registration_type",
                "taxpayer_number",
                "environment",
                "period",
                name="uq_r1000_preflight_key",
            ),
        )
        inspector = sa.inspect(bind)
    index_names = {
        item["name"] for item in inspector.get_indexes("r1000_preflights")
    }
    if "ix_r1000_preflight_lookup" not in index_names:
        op.create_index(
            "ix_r1000_preflight_lookup",
            "r1000_preflights",
            ["taxpayer_number", "environment", "period", "active", "checked_at"],
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "r1000_preflights" in inspector.get_table_names():
        op.drop_table("r1000_preflights")
