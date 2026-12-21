"""Add independent tenant slot reservations without altering existing request rows."""
import sqlalchemy as sa
from alembic import op
from app.db.types import GUID

revision = '0009_company_visit_reservations'
down_revision = '0008_company_visit_requests'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('company_visit_reservations',
        sa.Column('request_id', GUID(), sa.ForeignKey('company_visit_requests.id', ondelete='RESTRICT'), primary_key=True),
        sa.Column('company_id', GUID(), sa.ForeignKey('companies.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('confirmed_by', GUID(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('slot_date', sa.Date(), nullable=False),
        sa.Column('slot_minute', sa.Integer(), nullable=False),
        sa.Column('active_minute', sa.Integer()),
        sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('released_at', sa.DateTime(timezone=True)),
        sa.UniqueConstraint('company_id', 'slot_date', 'active_minute', name='uq_company_visit_active_slot'),
        sa.CheckConstraint('slot_minute >= 0 AND slot_minute < 1440 AND slot_minute % 30 = 0', name='ck_company_visit_slot_minute'),
        sa.CheckConstraint('(active_minute IS NOT NULL AND active_minute = slot_minute AND released_at IS NULL) OR (active_minute IS NULL AND released_at IS NOT NULL)', name='ck_company_visit_slot_release'))


def downgrade():
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM company_visit_reservations')).scalar_one():
        raise RuntimeError('Company visit reservations exist; preserve records before downgrade.')
    op.drop_table('company_visit_reservations')
