"""Private authenticated gallery; no arbitrary URLs, filesystem access or public assets."""
import hashlib
import uuid
from datetime import datetime
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, func, update
from sqlalchemy.exc import SQLAlchemyError, IntegrityError
from sqlalchemy.orm import Session
from app.api.deps import get_current_customer, require_role
from app.api.v1.company_visits import customer_scope, current_staff_scope, published_record
from app.core.config import settings
from app.db.base import utc_now
from app.db.session import get_db
from app.models import CompanyGalleryImage as Image, User, DynamicDataset, Company
from app.services.company_gallery_png import normalize_png, MAX_BYTES

router=APIRouter(prefix='/company-gallery',tags=['Company property gallery'])
Category=Literal['exterior','interior','floor_plan','amenity','other']
MAX_IMAGES=8
MAX_COMPANY_IMAGES=512
MAX_COMPANY_BYTES=128*1024*1024
NO_CACHE={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'}

class GalleryItem(BaseModel):
    model_config=ConfigDict(from_attributes=True)
    id: uuid.UUID
    property_identifier: str
    category: Category
    created_at: datetime
    withdrawn_at: datetime|None


def identifier(value):
    if not value or len(value)>255 or value.strip()!=value or not value.isprintable():
        raise HTTPException(422,'Exact published property identifier required.')
    return value


def check_write():
    if settings.DRY_RUN_TEST_MODE: raise HTTPException(409,'Dry-run mode: no gallery changes.')


def scope_query(company,dataset,record,prop):
    return select(Image).where(Image.company_id==company,Image.dataset_id==dataset,Image.record_id==record,Image.property_identifier==prop)


def list_images(db,company,prop,staff):
    prop=identifier(prop); dataset,record=published_record(db,company,prop,lock=False)
    stmt=scope_query(company,dataset,record,prop)
    if not staff: stmt=stmt.where(Image.withdrawn_at.is_(None))
    return db.scalars(stmt.order_by(Image.created_at,Image.id).limit(MAX_IMAGES)).all()


@router.get('',response_model=list[GalleryItem])
def customer_gallery(response:Response,property_identifier:str=Query(min_length=1,max_length=255),customer=Depends(get_current_customer),db:Session=Depends(get_db)):
    response.headers.update(NO_CACHE)
    return list_images(db,customer_scope(db,customer)[1],property_identifier,False)


@router.get('/staff',response_model=list[GalleryItem])
def staff_gallery(response:Response,property_identifier:str=Query(min_length=1,max_length=255),user:User=Depends(require_role(['admin','super_owner'])),db:Session=Depends(get_db)):
    response.headers.update(NO_CACHE)
    return list_images(db,current_staff_scope(db,user),property_identifier,True)


def image_response(db,company,image_id):
    row=db.scalar(select(Image).where(Image.id==image_id,Image.company_id==company,Image.withdrawn_at.is_(None)))
    if row is None: raise HTTPException(404,'Published image not found.')
    dataset,record=published_record(db,company,row.property_identifier,lock=False)
    if (dataset,record)!=(row.dataset_id,row.record_id): raise HTTPException(404,'Published image not found.')
    content=row.content
    if hashlib.sha256(content).hexdigest()!=row.sha256: raise HTTPException(503,'Image unavailable.')
    return Response(content,media_type='image/png',headers=NO_CACHE|{'Content-Security-Policy':"default-src 'none'; sandbox",'Content-Disposition':'inline; filename="property.png"'})


@router.get('/staff/{image_id}/image')
def staff_image(image_id:uuid.UUID,user:User=Depends(require_role(['admin','super_owner'])),db:Session=Depends(get_db)):
    return image_response(db,current_staff_scope(db,user),image_id)


@router.get('/{image_id}/image')
def customer_image(image_id:uuid.UUID,customer=Depends(get_current_customer),db:Session=Depends(get_db)):
    return image_response(db,customer_scope(db,customer)[1],image_id)


@router.post('/staff',response_model=GalleryItem)
async def publish_image(request:Request,response:Response,property_identifier:str=Query(min_length=1,max_length=255),category:Category=Query(),confirmed_publication:Literal['true']=Query(),user:User=Depends(require_role(['admin','super_owner'])),db:Session=Depends(get_db)):
    check_write(); prop=identifier(property_identifier)
    company=current_staff_scope(db,user)
    if request.headers.get('content-type','').lower()!='image/png': raise HTTPException(415,'Only image/png is accepted.')
    data=bytearray()
    async for block in request.stream():
        if len(data)+len(block)>MAX_BYTES: raise HTTPException(413,'PNG exceeds 2 MiB.')
        data.extend(block)
    try: content=normalize_png(bytes(data))
    except ValueError as exc: raise HTTPException(422,str(exc)) from exc
    sha=hashlib.sha256(content).hexdigest()
    try:
        # Acquire a write lock on the catalogue row on SQLite as well as PostgreSQL;
        # re-check the current authorization and exact record after acquiring it.
        current=current_staff_scope(db,user,lock=True)
        if current!=company: raise HTTPException(403,'Company membership changed.')
        # Serialize publications across every catalogue version for the company.
        if db.execute(update(Company).where(Company.id==company).values(name=Company.name,updated_at=Company.updated_at)).rowcount!=1:
            raise HTTPException(403,'Company unavailable.')
        dataset,record=published_record(db,company,prop)
        locked=db.execute(update(DynamicDataset).where(DynamicDataset.id==dataset,DynamicDataset.company_id==company,DynamicDataset.is_active.is_(True),DynamicDataset.status=='active').values(status='active'))
        if locked.rowcount!=1 or published_record(db,company,prop)!=(dataset,record): raise HTTPException(409,'Catalogue changed.')
        query=scope_query(company,dataset,record,prop)
        existing=db.scalar(query.where(Image.sha256==sha))
        if existing is not None:
            if existing.withdrawn_at is not None or existing.category!=category: raise HTTPException(409,'Image already registered with different publication state or category.')
            db.commit(); response.headers.update(NO_CACHE); return existing
        if db.scalar(select(func.count()).select_from(query.subquery()))>=MAX_IMAGES: raise HTTPException(409,'Gallery version limit reached (including withdrawn images).')
        count,total=db.execute(select(func.count(Image.id),func.coalesce(func.sum(func.length(Image.content)),0)).where(Image.company_id==company)).one()
        if count>=MAX_COMPANY_IMAGES or total+len(content)>MAX_COMPANY_BYTES:
            raise HTTPException(409,'Company gallery storage limit reached (including withdrawn images).')
        row=Image(company_id=company,dataset_id=dataset,record_id=record,property_identifier=prop,category=category,sha256=sha,content=content,published_by=user.id)
        db.add(row); db.commit(); db.refresh(row); response.headers.update(NO_CACHE); return row
    except HTTPException:
        db.rollback(); raise
    except IntegrityError as exc:
        db.rollback(); raise HTTPException(409,'Image publication conflict; refresh gallery.') from exc
    except SQLAlchemyError as exc:
        db.rollback(); raise HTTPException(503,'Gallery storage unavailable.') from exc


@router.post('/staff/{image_id}/withdraw',response_model=GalleryItem)
def withdraw_image(image_id:uuid.UUID,response:Response,confirmed_withdrawal:Literal['true']=Query(),user:User=Depends(require_role(['admin','super_owner'])),db:Session=Depends(get_db)):
    check_write()
    try:
        company=current_staff_scope(db,user,lock=True)
        row=db.scalar(select(Image).where(Image.id==image_id,Image.company_id==company).with_for_update())
        if row is None: raise HTTPException(404,'Image not found.')
        db.execute(update(Image).where(Image.id==image_id,Image.company_id==company,Image.withdrawn_at.is_(None)).values(withdrawn_at=utc_now()))
        db.commit(); db.refresh(row); response.headers.update(NO_CACHE); return row
    except HTTPException:
        db.rollback(); raise
    except SQLAlchemyError as exc:
        db.rollback(); raise HTTPException(503,'Gallery withdrawal unavailable.') from exc
