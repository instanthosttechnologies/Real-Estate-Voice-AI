"""Company property gallery, tied to the exact published catalogue version."""
import sqlalchemy as sa
from alembic import op
from app.db.types import GUID
revision='0012_company_gallery'
down_revision='0011_company_visit_crm'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('company_gallery_images',
        sa.Column('id',GUID(),primary_key=True),
        sa.Column('company_id',GUID(),sa.ForeignKey('companies.id',ondelete='RESTRICT'),nullable=False),
        sa.Column('dataset_id',GUID(),sa.ForeignKey('dynamic_datasets.id',ondelete='RESTRICT'),nullable=False),
        sa.Column('record_id',GUID(),sa.ForeignKey('dynamic_dataset_records.id',ondelete='RESTRICT'),nullable=False),
        sa.Column('property_identifier',sa.String(255),nullable=False),
        sa.Column('category',sa.String(20),nullable=False),
        sa.Column('sha256',sa.String(64),nullable=False),
        sa.Column('content',sa.LargeBinary(),nullable=False),
        sa.Column('published_by',GUID(),sa.ForeignKey('users.id',ondelete='RESTRICT'),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('withdrawn_at',sa.DateTime(timezone=True),nullable=True),
        sa.UniqueConstraint('company_id','dataset_id','record_id','sha256',name='uq_company_gallery_content'),
        sa.CheckConstraint("category IN ('exterior','interior','floor_plan','amenity','other')",name='ck_company_gallery_category'))

def downgrade():
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM company_gallery_images')).scalar_one():
        raise RuntimeError('Company gallery history exists; preserve records before downgrade.')
    op.drop_table('company_gallery_images')
