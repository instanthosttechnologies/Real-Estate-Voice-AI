"""Add an optimistic reservation revision for atomic rescheduling."""
import sqlalchemy as sa
from alembic import op

revision = '0010_visit_reschedule_revision'
down_revision = '0009_company_visit_reservations'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('company_visit_reservations', sa.Column('revision', sa.Integer(), nullable=False, server_default='0'))


def downgrade():
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM company_visit_reservations WHERE revision <> 0')).scalar_one():
        raise RuntimeError('Rescheduled reservations exist; preserve revision history before downgrade.')
    op.drop_column('company_visit_reservations', 'revision')
