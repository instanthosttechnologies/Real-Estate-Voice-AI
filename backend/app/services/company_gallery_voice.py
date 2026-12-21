"""Read-only company gallery lookup from an explicit finalized utterance."""
import re
import unicodedata
from sqlalchemy import select
from fastapi import HTTPException
from sqlalchemy.orm import Session
from app.models import Customer, DynamicDataset, DynamicDatasetRecord
from app.api.v1.company_visits import customer_scope, published_record
from app.services.dataset.retrieval import _is_public_actual_project
from app.api.v1.company_gallery import list_images
from app.schemas.agent_tools import AgentToolResponse

TOOL_NAME = 'show_company_property_images'

def parse_request(text):
    if not isinstance(text,str) or len(text)>240: return None
    m=re.fullmatch(r'(?:please )?show(?: me)? (?:the )?(?:property )?(?:images|photos|pictures) (?:for|of) property ([A-Za-z0-9](?:[A-Za-z0-9._-]{0,126}[A-Za-z0-9])?)[.!?]?',text.strip(),re.IGNORECASE|re.ASCII)
    # Conservative voice identifier grammar; use the manual gallery for other identifiers.
    return m.group(1) if m else None

def parse_named_request(text):
    if not isinstance(text,str) or len(text)>240: return None
    match=re.fullmatch(r'(?:please )?show(?: me)? (?:the )?(?:property )?(?:images|photos|pictures) (?:for|of) (?:project|property named) ([^;!?\r\n]+?)[.!?]?',text.strip(),re.IGNORECASE)
    if not match: return None
    name=match.group(1).strip()
    if not 2<=len(name)<=160 or not all(c.isalnum() or c in " .&'_-" for c in name): return None
    return name


def is_gallery_request(text):
    return parse_request(text) is not None or parse_named_request(text) is not None


def _name_key(value):
    return ' '.join(unicodedata.normalize('NFKC',value).casefold().split())


def _resolve_name(db,company,name):
    """Unique exact normalized name, from approved public name fields only."""
    datasets=db.scalars(select(DynamicDataset).where(DynamicDataset.company_id==company,
        DynamicDataset.is_active.is_(True),DynamicDataset.status=='active').limit(2)).all()
    if len(datasets)!=1: return None
    dataset=datasets[0]
    if ' '.join((dataset.domain_name or '').casefold().replace('-',' ').split()) not in {'real estate','property','real estate property'}: return None
    approved=dataset.approved_fields or []
    key=dataset.display_identifier
    if not key or key not in approved: return None
    fields=[field for field in approved if re.sub(r'[^a-z]','',field.casefold()) in {'name','projectname','propertyname','buildingname','developmentname'}]
    if not fields: return None
    rows=db.scalars(select(DynamicDatasetRecord).where(DynamicDatasetRecord.dataset_id==dataset.id,
        DynamicDatasetRecord.sheet_name==dataset.primary_sheet).limit(5001)).all()
    if len(rows)>5000: return None
    matches=[]
    for row in rows:
        raw=row.raw_data or {}
        if not _is_public_actual_project(raw): continue
        if any(isinstance(raw.get(f),str) and _name_key(raw[f])==_name_key(name) for f in fields): matches.append(row)
    if len(matches)!=1: return None
    row=matches[0]; identifier=row.record_identifier
    if not isinstance(identifier,str) or not identifier: return None
    if published_record(db,company,identifier,lock=False)!=(dataset.id,row.id): return None
    return identifier,dataset.id,row.id


def tool_spec():
    return {'toolSpec':{'name':TOOL_NAME,'description':'Find published property images only when the customer explicitly says Show me images for property IDENTIFIER or Show me photos of project NAME (or property named NAME). Ask for the exact identifier if the approved name is ambiguous. No model arguments. The browser separately authenticates the image download.','inputSchema':{'json':{'type':'object','properties':{},'required':[]}}}}

def rejected():
    return AgentToolResponse(tool_name=TOOL_NAME,success=False,error_message='No company gallery was retrieved. Please say Show me images for property IDENTIFIER or Show me photos of project NAME, using the exact published identifier or name.',anti_hallucination_guidance='Do not claim any image was retrieved or displayed.')

def lookup(db, *, user_id, customer_id, company_id, verified, text):
    prop=parse_request(text)
    name=parse_named_request(text) if prop is None else None
    if not (prop or name) or not isinstance(db,Session) or verified is not True: return rejected()
    try:
        customer=db.get(Customer,customer_id)
        if customer is None or customer_scope(db,customer)!=(user_id,company_id): return rejected()
        resolved=None
        if name is not None:
            resolved=_resolve_name(db,company_id,name)
            if resolved is None: return rejected()
            prop=resolved[0]
        rows=list_images(db,company_id,prop,False)
        if resolved and published_record(db,company_id,prop,lock=False)!=resolved[1:]: return rejected()
        # The browser receives only a property identifier, never image bytes or storage URLs.
        return AgentToolResponse(tool_name=TOOL_NAME,success=True,data={'property_identifier':prop,'image_count':len(rows),'customer_message': 'Published property images are available in the gallery panel. Open a preview to see them.' if rows else 'No published images are available for that property.'},anti_hallucination_guidance='Report only the current count and direct the customer to the gallery panel. Never claim the browser has displayed an image or describe unseen image contents.')
    except HTTPException:
        return rejected()
    except Exception:
        db.rollback(); return rejected()
