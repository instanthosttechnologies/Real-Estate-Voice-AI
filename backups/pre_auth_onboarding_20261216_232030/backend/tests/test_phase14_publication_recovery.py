"""Publication rollback and single-worker connection ownership."""
import asyncio
import uuid
import pytest
from app.api.v1 import voice_ws
from app.schemas.dataset import DatasetApprovalRequest
from app.services.dataset.manager import (upload_and_import_dataset, approve_dataset_schema, activate_dataset, rollback_dataset, get_active_dataset)
from test_universal_dataset_phase2 import db_session, setup_tenants_and_datasets


def _upload(db, tenant, name, publish=False):
    d = upload_and_import_dataset(db, b'ID,Name\nR1,Item\n', name + '.csv', company_id=tenant)
    approve_dataset_schema(db, d.id, tenant, DatasetApprovalRequest(approved_fields=['ID', 'Name'], display_identifier='ID'))
    if publish:
        activate_dataset(db, d.id, tenant)
    return d


def test_rollback_inactive_version_rejected(db_session, setup_tenants_and_datasets):
    c = setup_tenants_and_datasets
    tenant = c['comp_auto'].id
    old = c['ds_auto']
    new = _upload(db_session, tenant, 'Replacement', True)
    with pytest.raises(ValueError, match='currently active'):
        rollback_dataset(db_session, old.id, tenant)
    assert get_active_dataset(db_session, tenant).id == new.id
    assert not old.is_active and new.is_active


def test_rollback_never_publishes_draft(db_session, setup_tenants_and_datasets):
    c = setup_tenants_and_datasets
    tenant = c['comp_auto'].id
    old = c['ds_auto']
    new = _upload(db_session, tenant, 'Published', True)
    draft = _upload(db_session, tenant, 'Published')
    result = rollback_dataset(db_session, new.id, tenant)
    assert result['reverted_to']['id'] == str(old.id)
    assert get_active_dataset(db_session, tenant).id == old.id
    assert draft.status == 'approved' and not draft.is_active
    assert get_active_dataset(db_session, c['comp_re'].id).id == c['ds_re'].id


def test_rollback_only_published_version(db_session, setup_tenants_and_datasets):
    c = setup_tenants_and_datasets
    tenant = c['comp_auto'].id
    draft = _upload(db_session, tenant, 'Draft')
    result = rollback_dataset(db_session, c['ds_auto'].id, tenant)
    assert result['reverted_to'] is None
    assert get_active_dataset(db_session, tenant) is None
    assert not draft.is_active


def test_rollback_uses_publication_order(db_session, setup_tenants_and_datasets):
    c = setup_tenants_and_datasets
    tenant = c['comp_auto'].id
    older = c['ds_auto']
    older.version = 99
    db_session.commit()
    previous = _upload(db_session, tenant, 'Previous', True)
    latest = _upload(db_session, tenant, 'Latest', True)
    assert rollback_dataset(db_session, latest.id, tenant)['reverted_to']['id'] == str(previous.id)
    assert not older.is_active


def test_join_waits_for_cancelled_task_cleanup():
    async def exercise():
        started = asyncio.Event()
        cleanup = []
        async def work():
            try:
                started.set()
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(0)
                cleanup.append('finished')
        task = asyncio.create_task(work())
        await started.wait()
        await voice_ws._cancel_and_join(task)
        assert task.done() and cleanup == ['finished']
    asyncio.run(exercise())


def test_session_lease_exclusive_and_reusable():
    sid = uuid.uuid4().hex
    other = uuid.uuid4().hex
    try:
        assert voice_ws._claim_voice_session(sid)
        assert not voice_ws._claim_voice_session(sid)
        assert voice_ws._claim_voice_session(other)
        voice_ws._release_voice_session(sid)
        assert voice_ws._claim_voice_session(sid)
    finally:
        voice_ws._release_voice_session(sid)
        voice_ws._release_voice_session(other)


def test_join_does_not_cancel_natural_cleanup():
    async def exercise():
        started = asyncio.Event()
        done = []
        async def work():
            started.set()
            await asyncio.sleep(0)
            done.append(True)
        task = asyncio.create_task(work())
        await started.wait()
        await voice_ws._cancel_and_join(task, cancel=False)
        assert done == [True]
    asyncio.run(exercise())
