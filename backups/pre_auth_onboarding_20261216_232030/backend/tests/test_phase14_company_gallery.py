"""Synthetic company gallery API and bounded PNG validation."""
import importlib.util
import struct
import uuid
import zlib
from pathlib import Path
import pytest
from sqlalchemy import select, create_engine, inspect
from sqlalchemy.exc import OperationalError
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.models import Base, CompanyGalleryImage
from app.api.v1 import company_gallery as api
from app.services.company_gallery_png import SIGNATURE, chunk, normalize_png, MAX_BYTES
from app.core.config import settings
from test_phase14_company_advisor import accounts
from test_phase14_company_visits import visit_portal
from test_phase14_legacy_rest_boundary import staff_headers, customer_headers
ROOT='/api/v1/company-gallery'

def png(value=1, *, metadata=False):
    return SIGNATURE+chunk(b'IHDR',struct.pack('>IIBBBBB',1,1,8,2,0,0,0))+(chunk(b'tEXt',b'Comment\0private metadata') if metadata else b'')+chunk(b'IDAT',zlib.compress(bytes([0,value,2,3])))+chunk(b'IEND',b'')

@pytest.fixture
def gallery(visit_portal):
    client,datasets=visit_portal
    client.app.include_router(api.router,prefix='/api/v1')
    return client,datasets

def upload(client,user,body=None,**params):
    return client.post(ROOT+'/staff',params=dict(property_identifier='Alpha-101',category='exterior',confirmed_publication='true')|params,headers=staff_headers(user)|{'Content-Type':'image/png'},content=png() if body is None else body)

def listing(client,headers,prop='Alpha-101',staff=False):
    return client.get(ROOT+('/staff' if staff else ''),params={'property_identifier':prop},headers=headers)

def test_publication_retrieval_and_withdrawal(accounts,gallery):
    db,_,users,customers=accounts; client,_=gallery
    r=upload(client,users[2],png(metadata=True)); assert r.status_code==200,r.text
    item=r.json(); id=item['id']; assert set(item)=={'id','property_identifier','category','created_at','withdrawn_at'}
    assert upload(client,users[2]).json()==item
    h=customer_headers(customers[0]); assert listing(client,h).json()==[item]
    result=client.get(f'{ROOT}/{id}/image',headers=h); assert result.content==normalize_png(png()); assert result.headers['content-type']=='image/png' and 'no-store' in result.headers['cache-control']
    assert client.get(f'{ROOT}/staff/{id}/image',headers=staff_headers(users[2])).content==result.content
    assert client.get(f'{ROOT}/{id}/image',headers=customer_headers(customers[1])).status_code==404
    assert client.get(f'{ROOT}/staff/{id}/image',headers=staff_headers(users[3])).status_code==404
    assert client.post(f'{ROOT}/staff/{id}/withdraw',params={'confirmed_withdrawal':'true'},headers=staff_headers(users[3])).status_code==404
    w=client.post(f'{ROOT}/staff/{id}/withdraw',params={'confirmed_withdrawal':'true'},headers=staff_headers(users[2])); assert w.status_code==200 and w.json()['withdrawn_at']
    assert listing(client,h).json()==[] and client.get(f'{ROOT}/{id}/image',headers=h).status_code==404
    assert listing(client,staff_headers(users[2]),staff=True).json()==[w.json()]
    assert upload(client,users[2]).status_code==409

@pytest.mark.parametrize('mode,status',[('other_company',404),('platform',403),('customer',403),('inactive',403),('unconfirmed',422),('wrong_type',415),('bad_png',422),('oversize',413),('dry_run',409),('unpublished',404),('private_identifier',409),('wrong_domain',409)])
def test_publication_rejections(accounts,gallery,monkeypatch,mode,status):
    db,_,users,_=accounts; client,datasets=gallery; actor=users[2]; params=dict(property_identifier='Alpha-101',category='exterior',confirmed_publication='true'); body=png(); mime='image/png'
    if mode=='other_company': actor=users[3]
    elif mode=='platform': actor=users[4]
    elif mode=='customer': actor=users[0]
    elif mode=='inactive': actor.is_active=False
    elif mode=='unconfirmed': params['confirmed_publication']='false'
    elif mode=='wrong_type': mime='image/svg+xml'
    elif mode=='bad_png': body=b'<svg/>'
    elif mode=='oversize': body=b'0'*(MAX_BYTES+1)
    elif mode=='dry_run': monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',True)
    elif mode=='unpublished': datasets[0][1].raw_data=datasets[0][1].raw_data|{'Publish_To_AI':False}
    elif mode=='private_identifier': datasets[0][0].approved_fields=[]
    elif mode=='wrong_domain': datasets[0][0].domain_name='automotive'
    db.commit(); r=client.post(ROOT+'/staff',params=params,headers=staff_headers(actor)|{'Content-Type':mime},content=body); assert r.status_code==status,r.text
    assert db.scalars(select(CompanyGalleryImage)).all()==[]

@pytest.mark.parametrize('mode',['archive','rename','unverify','reassign','customer_unverified','integrity'])
def test_recheck_on_each_download(accounts,gallery,mode):
    db,companies,users,customers=accounts; client,datasets=gallery; item=upload(client,users[2]).json(); h=customer_headers(customers[0]); d,r=datasets[0]; code=404
    if mode=='archive': d.status='archived'; d.is_active=False; code=409
    elif mode=='rename': r.raw_data=r.raw_data|{'Name':'Changed'}
    elif mode=='unverify': r.raw_data=r.raw_data|{'Verification_Status':'pending'}
    elif mode=='reassign': users[0].company_id=companies[1].id
    elif mode=='customer_unverified': customers[0].is_verified=False; code=403
    elif mode=='integrity': db.get(CompanyGalleryImage,uuid.UUID(item['id'])).content=b'bad'; code=503
    db.commit(); assert client.get(f"{ROOT}/{item['id']}/image",headers=h).status_code==code

def test_gallery_limit_and_category_conflict(accounts,gallery):
    db,_,users,_=accounts; client,_=gallery
    for i in range(8): assert upload(client,users[2],png(i)).status_code==200
    assert upload(client,users[2],png(8)).status_code==409
    assert upload(client,users[2],png(1),category='interior').status_code==409
    assert len(db.scalars(select(CompanyGalleryImage)).all())==8

def test_failed_commit(accounts,gallery,monkeypatch):
    db,_,users,_=accounts; client,_=gallery
    with monkeypatch.context() as m:
        def fail(): raise OperationalError('synthetic',{},Exception('synthetic'))
        m.setattr(db,'commit',fail); assert upload(client,users[2]).status_code==503
    assert not db.scalars(select(CompanyGalleryImage)).all()

@pytest.mark.parametrize('bad',[png()[:-1], png()+b'extra',SIGNATURE+chunk(b'IHDR',struct.pack('>IIBBBBB',999999,1,8,2,0,0,0))+chunk(b'IDAT',b'')+chunk(b'IEND',b''),SIGNATURE+chunk(b'IHDR',struct.pack('>IIBBBBB',1,1,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(b'\x00'*100000))+chunk(b'IEND',b''),SIGNATURE+chunk(b'IHDR',struct.pack('>IIBBBBB',1,1,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(b'\x05abc'))+chunk(b'IEND',b'')])
def test_bad_png(bad):
    with pytest.raises(ValueError): normalize_png(bad)

def test_migration_roundtrip():
    path=Path(__file__).resolve().parents[1]/'alembic/versions/0012_company_gallery.py'; spec=importlib.util.spec_from_file_location('synthetic_gallery_migration',path); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    engine=create_engine('sqlite:///:memory:'); Base.metadata.create_all(engine,tables=[t for t in Base.metadata.sorted_tables if t.name!='company_gallery_images'])
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            m.upgrade(); assert {c['name'] for c in inspect(conn).get_columns('company_gallery_images')}=={c.name for c in CompanyGalleryImage.__table__.columns}; m.downgrade(); assert 'company_gallery_images' not in inspect(conn).get_table_names()
    engine.dispose()


def test_new_version_does_not_inherit_old_images(accounts,gallery):
    from app.models import DynamicDataset, DynamicDatasetRecord
    db,companies,users,customers=accounts; client,datasets=gallery; d,r=datasets[0]
    old=upload(client,users[2]).json(); d.is_active=False; d.status='archived'
    new=DynamicDataset(company_id=companies[0].id,name='Version two',filename='synthetic2.csv',file_hash='1'*64,version=2,is_active=True,status='active',approved_fields=['Name'],display_identifier='Name',domain_name='Real Estate',metadata_registry={})
    db.add(new); db.flush(); db.add(DynamicDatasetRecord(dataset_id=new.id,sheet_name='Primary_Dataset',row_index=1,record_identifier='Alpha-101',raw_data=dict(r.raw_data),normalized_search={},voice_summary='synthetic')); db.commit()
    h=customer_headers(customers[0]); assert listing(client,h).json()==[]
    assert client.get(f"{ROOT}/{old['id']}/image",headers=h).status_code==404
    fresh=upload(client,users[2]).json(); assert fresh['id']!=old['id'] and listing(client,h).json()==[fresh]


def test_nonempty_downgrade_guard(accounts,gallery):
    db,_,users,_=accounts; client,_=gallery; assert upload(client,users[2]).status_code==200
    path=Path(__file__).resolve().parents[1]/'alembic/versions/0012_company_gallery.py'; spec=importlib.util.spec_from_file_location('synthetic_gallery_guard',path); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    with Operations.context(MigrationContext.configure(db.connection())):
        with pytest.raises(RuntimeError,match='preserve records'): m.downgrade()
    assert len(db.scalars(select(CompanyGalleryImage)).all())==1
