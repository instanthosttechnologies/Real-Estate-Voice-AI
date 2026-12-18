"""Explicit read-only voice recall; never store preferences from model output."""
import re
from fastapi import HTTPException
from app.models import Customer
from app.schemas.agent_tools import AgentToolResponse
from app.api.v1.company_search_memory import recall_current
TOOL_NAME='recall_company_search_preferences'

def tool_spec():
    return {'toolSpec':{'name':TOOL_NAME,'description':'Recall customer-owned saved search preferences and current results only if the customer explicitly says Use my saved search preferences. No arguments. Never infer consent, save filters or book anything.','inputSchema':{'json':{'type':'object','properties':{},'required':[]}}}}

def rejected():
    return AgentToolResponse(tool_name=TOOL_NAME,success=False,error_message='No saved search was recalled. Use the exact explicit request and save preferences first.',anti_hallucination_guidance='Do not claim that preferences or property results were restored.')

def explicit_recall(text):
    return isinstance(text,str) and bool(re.fullmatch(r'(?:please )?use my saved search preferences[.!]?',text.strip(),re.IGNORECASE))

def lookup(db,*,user_id,customer_id,company_id,verified,text):
    if (not verified or not user_id or not customer_id or not company_id or not explicit_recall(text)): return rejected()
    customer=db.get(Customer,customer_id,populate_existing=True)
    if customer is None: return rejected()
    try: result=recall_current(db,customer,expected_scope=(company_id,user_id,customer_id))
    except HTTPException: return rejected()
    return AgentToolResponse(tool_name=TOOL_NAME,success=True,data=result,anti_hallucination_guidance='Use only current returned records. Saved preferences were explicitly recalled, not a booking or CRM action.')
