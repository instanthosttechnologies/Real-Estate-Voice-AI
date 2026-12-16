"""Read-only company gallery lookup from an explicit finalized utterance."""
import re
from fastapi import HTTPException
from sqlalchemy.orm import Session
from app.models import Customer
from app.api.v1.company_visits import customer_scope
from app.api.v1.company_gallery import list_images
from app.schemas.agent_tools import AgentToolResponse

TOOL_NAME = 'show_company_property_images'

def parse_request(text):
    if not isinstance(text,str) or len(text)>240: return None
    m=re.fullmatch(r'(?:please )?show(?: me)? (?:the )?(?:property )?(?:images|photos|pictures) (?:for|of) property ([A-Za-z0-9](?:[A-Za-z0-9._-]{0,126}[A-Za-z0-9])?)[.!?]?',text.strip(),re.IGNORECASE|re.ASCII)
    # Conservative voice identifier grammar; use the manual gallery for other identifiers.
    return m.group(1) if m else None

def tool_spec():
    return {'toolSpec':{'name':TOOL_NAME,'description':'Find published property images only when the customer explicitly says Show me images for property IDENTIFIER. Ask for the exact identifier. No model arguments. The browser separately authenticates the image download.','inputSchema':{'json':{'type':'object','properties':{},'required':[]}}}}

def rejected():
    return AgentToolResponse(tool_name=TOOL_NAME,success=False,error_message='No company gallery was retrieved. Please say Show me images for property IDENTIFIER, using the exact published property identifier.',anti_hallucination_guidance='Do not claim any image was retrieved or displayed.')

def lookup(db, *, user_id, customer_id, company_id, verified, text):
    prop=parse_request(text)
    if not prop or not isinstance(db,Session) or verified is not True: return rejected()
    try:
        customer=db.get(Customer,customer_id)
        if customer is None or customer_scope(db,customer)!=(user_id,company_id): return rejected()
        rows=list_images(db,company_id,prop,False)
        # The browser receives only a property identifier, never image bytes or storage URLs.
        return AgentToolResponse(tool_name=TOOL_NAME,success=True,data={'property_identifier':prop,'image_count':len(rows),'customer_message': 'Published property images are available in the gallery panel. Open a preview to see them.' if rows else 'No published images are available for that property.'},anti_hallucination_guidance='Report only the current count and direct the customer to the gallery panel. Never claim the browser has displayed an image or describe unseen image contents.')
    except HTTPException:
        return rejected()
    except Exception:
        db.rollback(); return rejected()
