"""Payload-free daily company model metrics."""
from alembic import op
import sqlalchemy as sa
from app.db.types import GUID
revision='0016_company_ai_daily_metrics'
down_revision='0015_company_search_memory'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('company_ai_daily_metrics',
        sa.Column('company_id',GUID(),sa.ForeignKey('companies.id',ondelete='CASCADE'),primary_key=True),
        sa.Column('utc_day',sa.Integer(),primary_key=True),sa.Column('channel',sa.String(8),primary_key=True),
        sa.Column('outcome',sa.String(16),primary_key=True),sa.Column('count',sa.BigInteger(),nullable=False),
        sa.Column('total_ms',sa.BigInteger(),nullable=False),sa.Column('max_ms',sa.BigInteger(),nullable=False))
    op.create_index('ix_company_ai_daily_metrics_utc_day','company_ai_daily_metrics',['utc_day'])

def downgrade():
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM company_ai_daily_metrics')).scalar():
        raise RuntimeError('Explicitly remove aggregate metrics before downgrade.')
    op.drop_index('ix_company_ai_daily_metrics_utc_day',table_name='company_ai_daily_metrics')
    op.drop_table('company_ai_daily_metrics')
