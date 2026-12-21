"""Optional approved company catalogue embedding storage."""
import sqlalchemy as sa
from alembic import op
from app.db.types import GUID, JSONCompat
revision='0014_company_semantic_vectors'
down_revision='0013_voice_read_checkpoint'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('company_semantic_vectors',
        sa.Column('record_id',GUID(),sa.ForeignKey('dynamic_dataset_records.id',ondelete='CASCADE'),primary_key=True),
        sa.Column('dataset_id',GUID(),sa.ForeignKey('dynamic_datasets.id',ondelete='CASCADE'),nullable=False),
        sa.Column('company_id',GUID(),sa.ForeignKey('companies.id',ondelete='CASCADE'),nullable=False),
        sa.Column('dataset_version',sa.Integer(),nullable=False),
        sa.Column('model_revision',sa.String(64),nullable=False),
        sa.Column('source_digest',sa.String(64),nullable=False),
        sa.Column('embedding',JSONCompat(),nullable=False))
    op.create_index('ix_company_semantic_vector_scope','company_semantic_vectors',['company_id','dataset_id','dataset_version','model_revision'])

def downgrade():
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM company_semantic_vectors')).scalar():
        raise RuntimeError('Semantic vectors must be explicitly removed before downgrade.')
    op.drop_index('ix_company_semantic_vector_scope',table_name='company_semantic_vectors')
    op.drop_table('company_semantic_vectors')
