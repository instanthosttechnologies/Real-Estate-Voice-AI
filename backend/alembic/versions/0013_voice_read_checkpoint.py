"""Optional shared encrypted read-only voice recovery."""
import sqlalchemy as sa
from alembic import op
revision='0013_voice_read_checkpoint'
down_revision='0012_company_gallery'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('voice_read_checkpoints',sa.Column('session_key',sa.String(64),primary_key=True),sa.Column('scope_key',sa.String(64),nullable=False),sa.Column('owner',sa.String(32),nullable=False),sa.Column('state',sa.String(8),nullable=False),sa.Column('expires_at',sa.BigInteger(),nullable=False),sa.Column('ciphertext',sa.Text(),nullable=False))
    op.create_index('ix_voice_read_checkpoints_expires_at','voice_read_checkpoints',['expires_at'])
    op.create_index('ix_dynamic_records_dataset_identifier','dynamic_dataset_records',['dataset_id','record_identifier'])

def downgrade():
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM voice_read_checkpoints')).scalar():
        raise RuntimeError('Cannot downgrade voice recovery: preserve records and release claims first.')
    op.drop_index('ix_dynamic_records_dataset_identifier',table_name='dynamic_dataset_records')
    op.drop_index('ix_voice_read_checkpoints_expires_at',table_name='voice_read_checkpoints')
    op.drop_table('voice_read_checkpoints')
