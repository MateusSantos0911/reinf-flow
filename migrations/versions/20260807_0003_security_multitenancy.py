"""Add users, companies, server-side sessions, audit and tenant ownership."""

import sqlalchemy as sa
from alembic import op

from reinf_service.db import Base
from reinf_service.models import (
    AuditLog,
    Company,
    CompanyCertificate,
    CompanyMembership,
    PasswordResetToken,
    User,
    UserSession,
)

revision = "20260807_0003"
down_revision = "20260807_0002"
branch_labels = None
depends_on = None

SECURITY_TABLES = (
    Company.__table__,
    User.__table__,
    CompanyMembership.__table__,
    UserSession.__table__,
    PasswordResetToken.__table__,
    CompanyCertificate.__table__,
    AuditLog.__table__,
)
TENANT_TABLES = ("events", "batches", "receipts", "jobs", "r1000_preflights")


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())
    Base.metadata.create_all(
        bind=bind,
        tables=[table for table in SECURITY_TABLES if table.name not in existing],
    )
    inspector = sa.inspect(bind)
    for table_name in TENANT_TABLES:
        columns = {item["name"] for item in inspector.get_columns(table_name)}
        if "company_id" not in columns:
            op.add_column(table_name, sa.Column("company_id", sa.Uuid(), nullable=True))
        indexes = {item["name"] for item in sa.inspect(bind).get_indexes(table_name)}
        index_name = f"ix_{table_name}_company_id"
        if index_name not in indexes:
            op.create_index(index_name, table_name, ["company_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table_name in reversed(TENANT_TABLES):
        columns = {item["name"] for item in inspector.get_columns(table_name)}
        if "company_id" in columns:
            index_name = f"ix_{table_name}_company_id"
            indexes = {item["name"] for item in inspector.get_indexes(table_name)}
            if index_name in indexes:
                op.drop_index(index_name, table_name=table_name)
            op.drop_column(table_name, "company_id")
    Base.metadata.drop_all(bind=bind, tables=list(reversed(SECURITY_TABLES)))

