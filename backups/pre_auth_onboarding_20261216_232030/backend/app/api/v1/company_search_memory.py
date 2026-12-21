"""Customer-controlled opt-in durable structured search preferences.
No automatic restoration, contact data, transcript, booking, or external model call.
"""
import json
import math
import re
import time
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import select, delete
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from app.api.deps import get_current_customer
from app.api.v1.company_visits import customer_scope, require_write
from app.core.security import encrypt_transcript,decrypt_transcript
from app.db.session import get_db
from app.models import CompanySearchMemory as Memory
from app.services.dataset.read_plan import _catalogue, _review
from app.services.dataset.retrieval import query_universal_dataset

router=APIRouter(prefix='/company-search-memory',tags=['Customer search preference memory'])
TTL=30*24*60*60
# Retain only explicitly approved real estate preference fields, not arbitrary catalogue data.
FIELDS={'city','location','locality','preferredcity','preferredlocation','propertytype','propertycategory',
        'configuration','configurationtype','bhk','price','budget','priceinr','carpetarea','carpetareasqft',
        'area','areasqft','propertystatus','furnishing','amenities','nearbyfacilities'}

class SaveMemory(BaseModel):
    model_config={'extra':'forbid'}
    confirmed_save: StrictBool
    filters: dict[str,Any]=Field(min_length=1,max_length=8)

class ConfirmRecall(BaseModel):
    model_config={'extra':'forbid'}
    confirmed_recall: StrictBool

class ConfirmDelete(BaseModel):
    model_config={'extra':'forbid'}
    confirmed_delete: StrictBool


def _scalar(value):
    if type(value) in (int,float): return math.isfinite(value) and 0<=value<=10**12
    # No free-form transcript, email, URLs, control sequences or instructions.
    return isinstance(value,str) and 1<=len(value)<=80 and value==value.strip() and bool(re.fullmatch(r'[\w .,&()/+-]+',value)) and any(c.isalnum() for c in value)


def _filters(value,approved):
    if not isinstance(value,dict) or not 1<=len(value)<=8: raise ValueError('Invalid preference fields.')
    for field,cond in value.items():
        if field not in approved or re.sub(r'[^a-z]','',field.casefold()) not in FIELDS: raise ValueError('Preference field not approved.')
        if not isinstance(cond,dict) or not 1<=len(cond)<=2: raise ValueError('Explicit filter operators required.')
        for op,target in cond.items():
            if op in ('==','contains') and _scalar(target): continue
            if op in ('>=','<=') and type(target) in (int,float) and _scalar(target): continue
            if op=='in' and isinstance(target,list) and 1<=len(target)<=5 and all(_scalar(x) for x in target): continue
            raise ValueError('Unsupported preference condition.')
    if len(json.dumps(value,ensure_ascii=False,allow_nan=False).encode())>2048: raise ValueError('Preferences too large.')
    return value


def _key(db,customer,lock=False):
    user,company=customer_scope(db,customer,lock=lock)
    return company,user,customer.id


def _identity(db,company):
    try: return _catalogue(db,company)
    except ValueError: raise HTTPException(409,'Current approved catalogue unavailable.')


def _load(db,customer,*,expected_scope=None):
    key=_key(db,customer)
    if expected_scope is not None and key!=expected_scope: raise HTTPException(403,'Current customer scope changed.')
    row=db.get(Memory,key,populate_existing=True)
    if row is None or row.expires_at<=int(time.time()): raise HTTPException(404,'No current saved preferences.')
    identity=_identity(db,key[0])
    if (row.dataset_id,row.dataset_version)!=identity[:2]: raise HTTPException(409,'Saved catalogue version is no longer current. Delete and save new preferences.')
    try:
        payload=json.loads(decrypt_transcript(row.ciphertext))
        if payload['scope']!=[str(x) for x in key] or payload['dataset']!=str(identity[0]) or payload['version']!=identity[1] or payload['fields']!=list(identity[2]) or payload['expires_at']!=row.expires_at:
            raise ValueError('Memory binding mismatch.')
        filters=_filters(payload['filters'],identity[2])
    except (ValueError,KeyError,TypeError,OverflowError): raise HTTPException(409,'Saved preferences unavailable.')
    if _key(db,customer)!=key: raise HTTPException(403,'Current customer scope changed.')
    return key,identity,filters,row.expires_at

@router.post('',status_code=201)
def save(payload:SaveMemory,customer=Depends(get_current_customer),db:Session=Depends(get_db)):
    require_write()
    if not payload.confirmed_save: raise HTTPException(422,'Explicit preference storage consent required.')
    key=_key(db,customer,lock=True); identity=_identity(db,key[0]); expires=int(time.time())+TTL
    try: filters=_filters(payload.filters,identity[2])
    except (ValueError,TypeError,OverflowError): raise HTTPException(422,'Use bounded approved preference filters with explicit operators.')
    try:
        if db.get(Memory,key) is not None: raise HTTPException(409,'Delete existing preferences before saving replacements.')
        encrypted=encrypt_transcript(json.dumps({'scope':[str(x) for x in key],'dataset':str(identity[0]),'version':identity[1],
            'fields':list(identity[2]),'expires_at':expires,'filters':filters},ensure_ascii=False,allow_nan=False))
        db.add(Memory(company_id=key[0],user_id=key[1],customer_id=key[2],dataset_id=identity[0],dataset_version=identity[1],expires_at=expires,ciphertext=encrypted))
        if _identity(db,key[0])!=identity or _key(db,customer)!=key: raise HTTPException(409,'Scope changed.')
        db.commit()
    except HTTPException:
        db.rollback(); raise
    except (SQLAlchemyError,ValueError):
        db.rollback(); raise HTTPException(409,'Preferences could not be saved.')
    return {'saved':True,'expires_at':expires,'automatically_applied':False}

@router.get('')
def get(customer=Depends(get_current_customer),db:Session=Depends(get_db)):
    _,_,filters,expires=_load(db,customer)
    return {'filters':filters,'expires_at':expires,'automatically_applied':False}


def recall_current(db,customer,*,expected_scope=None):
    key,identity,filters,expires=_load(db,customer,expected_scope=expected_scope)
    try:
        data=query_universal_dataset(db,company_id=key[0],dataset_id=identity[0],filters=filters,limit=4)
        if data.get('requires_clarification') or _identity(db,key[0])!=identity: raise ValueError('Catalogue changed.')
        _review(db,identity,data.get('records',[]))
        # Re-read consent and current scope after retrieval. No automatic reactivation.
        if _load(db,customer,expected_scope=key)[1:]!=(identity,filters,expires): raise ValueError('Preference changed.')
    except (ValueError,TypeError,SQLAlchemyError): raise HTTPException(409,'Saved search could not be verified.')
    return {'found':bool(data['found']),'records':data['records'],'total_matches':data['total_matches'],
        'filters':filters,'saved_search_used':True,'booking_confirmed':False}

@router.post('/recall')
def recall(payload:ConfirmRecall,customer=Depends(get_current_customer),db:Session=Depends(get_db)):
    if not payload.confirmed_recall: raise HTTPException(422,'Explicit recall required.')
    return recall_current(db,customer)

@router.post('/delete')
def remove(payload:ConfirmDelete,customer=Depends(get_current_customer),db:Session=Depends(get_db)):
    require_write()
    if not payload.confirmed_delete: raise HTTPException(422,'Explicit deletion required.')
    key=_key(db,customer,lock=True)
    try:
        db.execute(delete(Memory).where(Memory.company_id==key[0],Memory.user_id==key[1],Memory.customer_id==key[2]))
        if _key(db,customer)!=key: raise HTTPException(403,'Scope changed.')
        db.commit()
    except HTTPException:
        db.rollback(); raise
    except SQLAlchemyError:
        db.rollback(); raise HTTPException(409,'Preferences could not be deleted.')
    return {'deleted':True}


@router.get('/fields')
def fields(customer=Depends(get_current_customer),db:Session=Depends(get_db)):
    key=_key(db,customer); identity=_identity(db,key[0])
    return {'fields':[field for field in identity[2] if re.sub(r'[^a-z]','',field.casefold()) in FIELDS]}

@router.post('/purge-expired')
def purge_expired(payload:ConfirmDelete,customer=Depends(get_current_customer),db:Session=Depends(get_db)):
    require_write()
    if not payload.confirmed_delete: raise HTTPException(422,'Explicit expiry deletion required.')
    key=_key(db,customer,lock=True)
    try:
        result=db.execute(delete(Memory).where(Memory.company_id==key[0],Memory.user_id==key[1],
            Memory.customer_id==key[2],Memory.expires_at<=int(time.time())))
        if _key(db,customer)!=key: raise HTTPException(403,'Scope changed.')
        db.commit()
    except HTTPException:
        db.rollback(); raise
    except SQLAlchemyError:
        db.rollback(); raise HTTPException(409,'Expired preference deletion unavailable.')
    return {'purged':result.rowcount==1}
