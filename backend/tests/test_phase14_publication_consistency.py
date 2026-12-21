"""Publication coherence and concurrent local database operations."""
import uuid
from contextlib import nullcontext
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
import pytest
from app.db.base import Base
from app.models.company import Company
from app.models.dataset import DynamicDataset, DynamicDatasetRecord
from app.schemas.dataset import DatasetApprovalRequest
from app.services.dataset import manager
from app.services.dataset.manager import upload_and_import_dataset, approve_dataset_schema, activate_dataset, rollback_dataset, get_active_dataset
from app.services.dataset.retrieval import query_universal_dataset
from test_universal_dataset_phase2 import db_session, setup_tenants_and_datasets


def test_active_reapproval_preserves_publication_and_removes_revoked_fields(db_session, setup_tenants_and_datasets):
    c = setup_tenants_and_datasets
    tenant, ds = c['comp_auto'].id, c['ds_auto']
    published = ds.activated_at
    approve_dataset_schema(db_session, ds.id, tenant, DatasetApprovalRequest(approved_fields=['Model', 'Make'], display_identifier='Model'))
    db_session.expire_all()
    assert ds.is_active and ds.status == 'active' and ds.activated_at == published
    assert ds.metadata_registry['approved_schema']['approved_fields'] == ['Model', 'Make']
    r = query_universal_dataset(db_session, company_id=tenant)
    assert r['found'] and r['records']
    assert 'Price_USD' not in str(r['records']) and 'VIN' not in str(r['records'])
    with pytest.raises(ValueError, match='not permitted'):
        query_universal_dataset(db_session, company_id=tenant, filters={'Price_USD': 26500})


def test_reapproval_of_archived_version_keeps_rollback_history(db_session, setup_tenants_and_datasets):
    c = setup_tenants_and_datasets
    tenant, old = c['comp_auto'].id, c['ds_auto']
    new = upload_and_import_dataset(db_session, b'ID,Name\nR1,Item\n', 'new.csv', company_id=tenant, auto_activate=True)
    assert old.status == 'archived' and not old.is_active
    approve_dataset_schema(db_session, old.id, tenant, DatasetApprovalRequest(approved_fields=['Model'], display_identifier='Model'))
    assert old.status == 'archived' and not old.is_active
    assert rollback_dataset(db_session, new.id, tenant)['reverted_to']['id'] == str(old.id)


def test_repeated_activation_preserves_publication_timestamp(db_session, setup_tenants_and_datasets):
    c = setup_tenants_and_datasets
    tenant, ds = c['comp_auto'].id, c['ds_auto']
    original = ds.activated_at
    activate_dataset(db_session, ds.id, tenant)
    assert ds.activated_at == original and ds.is_active


def test_missing_new_identifier_never_retains_old_confidential_identifier(db_session):
    ds = upload_and_import_dataset(db_session, b'PrivateID,Name\nSECRET-1,\nSECRET-2,Visible\n', 'ids.csv')
    approve_dataset_schema(db_session, ds.id, approval=DatasetApprovalRequest(approved_fields=['PrivateID'], display_identifier='PrivateID'))
    approve_dataset_schema(db_session, ds.id, approval=DatasetApprovalRequest(approved_fields=['Name'], display_identifier='Name'))
    rows = db_session.execute(select(DynamicDatasetRecord).where(DynamicDatasetRecord.dataset_id==ds.id)).scalars().all()
    assert all('SECRET' not in r.record_identifier for r in rows)
    assert any(r.record_identifier=='row_1' for r in rows)


@pytest.mark.parametrize('platform', [True, False])
@pytest.mark.parametrize('process_lock', [True, False])
def test_concurrent_activation_independent_sqlite_connections(tmp_path, monkeypatch, platform, process_lock):
    # Independent workers would not share the Python lock; disabling it in
    # this test exercises the database reservation across separate connections.
    if not process_lock:
        monkeypatch.setattr(manager, '_publication_lock', nullcontext())
    engine = create_engine('sqlite:///' + (tmp_path/'publication.sqlite3').as_posix(), connect_args={'timeout': 15})
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            company = Company(id=uuid.uuid4(), name='Publication company')
            other = Company(id=uuid.uuid4(), name='Other company')
            db.add_all([company, other]); db.commit()
            tenant = None if platform else company.id
            other_id = other.id
            other_ds = upload_and_import_dataset(db, b'ID,Name\nO1,Other\n', 'other.csv', company_id=other_id, auto_activate=True).id
            ids = []
            for n in range(3):
                d = upload_and_import_dataset(db, b'ID,Name\nR1,Item\n', f'v{n}.csv', company_id=tenant)
                approve_dataset_schema(db, d.id, tenant, DatasetApprovalRequest(approved_fields=['ID','Name'], display_identifier='ID'))
                ids.append(d.id)
        barrier = Barrier(len(ids))
        def publish(i):
            with Session(engine) as db:
                barrier.wait(timeout=10)
                return activate_dataset(db, i, tenant).id
        with ThreadPoolExecutor(max_workers=len(ids)) as pool:
            assert set(pool.map(publish, ids)) == set(ids)
        with Session(engine) as db:
            versions = db.execute(select(DynamicDataset).where(DynamicDataset.company_id==tenant)).scalars().all()
            active = [d for d in versions if d.is_active]
            assert len(active)==1 and active[0].status=='active'
            assert all(d.status=='archived' for d in versions if not d.is_active)
            assert get_active_dataset(db, other_id).id==other_ds
    finally:
        engine.dispose()
