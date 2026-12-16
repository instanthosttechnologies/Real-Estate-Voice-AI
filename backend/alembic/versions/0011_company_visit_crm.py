"""Add company-specific internal CRM tracking, separate from reservations."""
import sqlalchemy as sa
from alembic import op
from app.db.types import GUID

revision = '0011_company_visit_crm'
down_revision = '0010_visit_reschedule_revision'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('company_visit_crm',
        sa.Column('request_id', GUID(), sa.ForeignKey('company_visit_requests.id', ondelete='RESTRICT'), primary_key=True),
        sa.Column('company_id', GUID(), sa.ForeignKey('companies.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('stage', sa.String(20), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('updated_by', GUID(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("stage IN ('reviewed','follow_up','closed')", name='ck_company_visit_crm_stage'),
        sa.CheckConstraint('revision >= 1', name='ck_company_visit_crm_revision'))


def downgrade():
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM company_visit_crm')).scalar_one():
        raise RuntimeError('Company visit CRM history exists; preserve records before downgrade.')
    op.drop_table('company_visit_crm')
