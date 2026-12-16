"""Add separately scoped company visit requests; no legacy booking data migration."""
import sqlalchemy as sa
from alembic import op
from app.db.types import GUID

revision = '0008_company_visit_requests'
down_revision = '0007_universal_dataset_isolation'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('company_visit_requests',
        sa.Column('id', GUID(), primary_key=True),
        sa.Column('company_id', GUID(), sa.ForeignKey('companies.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('requester_user_id', GUID(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('customer_id', GUID(), sa.ForeignKey('customers.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('client_request_id', GUID(), nullable=False),
        sa.Column('dataset_id', GUID(), nullable=False),
        sa.Column('record_id', GUID(), nullable=False),
        sa.Column('property_identifier', sa.String(255), nullable=False),
        sa.Column('preferred_date', sa.Date(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('cancelled_at', sa.DateTime(timezone=True)),
        sa.UniqueConstraint('company_id', 'requester_user_id', 'client_request_id', name='uq_company_visit_idempotency'),
        sa.CheckConstraint("status IN ('requested', 'cancelled')", name='ck_company_visit_status'))
    op.create_index('ix_company_visit_scope', 'company_visit_requests', ['company_id', 'created_at'])


def downgrade():
    # Refuse destructive rollback while business requests exist.
    count = op.get_bind().execute(sa.text('SELECT COUNT(*) FROM company_visit_requests')).scalar_one()
    if count:
        raise RuntimeError('Company visit requests exist; preserve records before downgrade.')
    op.drop_index('ix_company_visit_scope', table_name='company_visit_requests')
    op.drop_table('company_visit_requests')
