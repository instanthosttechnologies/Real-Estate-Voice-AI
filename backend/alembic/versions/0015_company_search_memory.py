"""Opt-in customer search preference memory."""
import sqlalchemy as sa
from alembic import op
from app.db.types import GUID
revision='0015_company_search_memory'
down_revision='0014_company_semantic_vectors'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('company_search_memories',
        sa.Column('company_id',GUID(),sa.ForeignKey('companies.id',ondelete='CASCADE'),primary_key=True),
        sa.Column('user_id',GUID(),sa.ForeignKey('users.id',ondelete='CASCADE'),primary_key=True),
        sa.Column('customer_id',GUID(),sa.ForeignKey('customers.id',ondelete='CASCADE'),primary_key=True),
        sa.Column('dataset_id',GUID(),sa.ForeignKey('dynamic_datasets.id',ondelete='CASCADE'),nullable=False),
        sa.Column('dataset_version',sa.Integer(),nullable=False),
        sa.Column('expires_at',sa.BigInteger(),nullable=False),
        sa.Column('ciphertext',sa.Text(),nullable=False))
    op.create_index('ix_company_search_memories_expires_at','company_search_memories',['expires_at'])

def downgrade():
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM company_search_memories')).scalar():
        raise RuntimeError('Explicitly remove customer search memory before downgrade.')
    op.drop_index('ix_company_search_memories_expires_at',table_name='company_search_memories')
    op.drop_table('company_search_memories')
