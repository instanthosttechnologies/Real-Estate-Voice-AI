"""Add tenant company isolation and universal dataset field approval columns.

Revision ID: 0007_universal_dataset_isolation
Revises: 0006_dynamic_dataset_grounding

Adds:
- company_id to users (tenant assignment for Admin accounts)
- company_id to dynamic_datasets (strict tenant boundary for datasets)
- approved_fields, field_labels, display_identifier, domain_name, welcome_greeting
  to dynamic_datasets for Admin schema approval and custom domain configuration.
"""

from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op
from app.db.types import GUID, JSONCompat

revision: str = "0007_universal_dataset_isolation"
down_revision: str | None = "0006_dynamic_dataset_grounding"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Add company_id to users table for Admin tenant association (SQLite batch-safe)
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(sa.Column("company_id", GUID(), nullable=True))
        batch_op.create_foreign_key(
            "fk_users_company_id_companies",
            "companies",
            ["company_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index("ix_users_company_id", ["company_id"])

    # 2. Add company_id and schema approval columns to dynamic_datasets (SQLite batch-safe)
    with op.batch_alter_table("dynamic_datasets", schema=None) as batch_op:
        batch_op.add_column(sa.Column("company_id", GUID(), nullable=True))
        batch_op.create_foreign_key(
            "fk_dynamic_datasets_company_id_companies",
            "companies",
            ["company_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_index("ix_dynamic_datasets_company_id", ["company_id"])
        batch_op.add_column(sa.Column("approved_fields", JSONCompat(), nullable=True))
        batch_op.add_column(sa.Column("field_labels", JSONCompat(), nullable=True))
        batch_op.add_column(sa.Column("display_identifier", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("domain_name", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("welcome_greeting", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("dynamic_datasets", schema=None) as batch_op:
        batch_op.drop_column("welcome_greeting")
        batch_op.drop_column("domain_name")
        batch_op.drop_column("display_identifier")
        batch_op.drop_column("field_labels")
        batch_op.drop_column("approved_fields")
        batch_op.drop_index("ix_dynamic_datasets_company_id")
        batch_op.drop_constraint("fk_dynamic_datasets_company_id_companies", type_="foreignkey")
        batch_op.drop_column("company_id")

    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_index("ix_users_company_id")
        batch_op.drop_constraint("fk_users_company_id_companies", type_="foreignkey")
        batch_op.drop_column("company_id")
