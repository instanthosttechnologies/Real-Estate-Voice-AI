"""Explicitly enabled loopback-only read gateway for local MCP clients."""
from typing import Optional
from time import monotonic
from fastapi import APIRouter,Depends,HTTPException,Request
from pydantic import BaseModel,Field
from sqlalchemy.orm import Session
from app.api.deps import get_current_customer, require_role
from app.api.v1.company_visits import customer_scope, current_staff_scope
from app.core.config import settings
from app.db.session import get_db
from app.schemas.agent_tools import DatasetReadStep
from app.services.agent.dispatcher import dispatch_agent_tool
from app.services.agent import model_runtime

router=APIRouter(prefix='/company-ai',tags=['Local company AI read gateway'])

class ReadRequest(BaseModel):
    model_config={'extra':'forbid'}
    step: Optional[DatasetReadStep]=None
    read_plan: Optional[list[DatasetReadStep]]=Field(None,min_length=2,max_length=3)

@router.post('/read')
def catalogue_read(payload:ReadRequest,request:Request,customer=Depends(get_current_customer),db:Session=Depends(get_db)):
    if (not settings.COMPANY_MCP_BRIDGE_ENABLED or settings.ENVIRONMENT.casefold()!='development' or
        request.client is None or request.client.host not in ('127.0.0.1','::1')):
        raise HTTPException(404,'Local read gateway unavailable.')
    if (payload.step is None)==(payload.read_plan is None): raise HTTPException(422,'Provide exactly one read step or one bounded read plan.')
    _,company=customer_scope(db,customer)
    if payload.step is not None:
        step=payload.step
        if step.use_records_from_step is not None or step.query_alternatives is not None: raise HTTPException(422,'Use a bounded read plan for dependencies or alternatives.')
        if step.intent not in ('search','count','aggregate','compare','details'): raise HTTPException(422,'Read-only operation required.')
        if step.intent in ('compare','details') and not step.record_identifiers: raise HTTPException(422,'Exact record identifiers required.')
        arguments=step.model_dump(exclude_none=True)
    else:
        arguments={'read_plan':[step.model_dump(exclude_none=True) for step in payload.read_plan]}
    # No caller-supplied tenant or dataset identity is accepted.
    arguments['company_id']=str(company)
    response=dispatch_agent_tool(db,'query_business_dataset',arguments)
    if not response.success: raise HTTPException(409,'Approved catalogue query could not be completed. Clarify or retry.')
    data=dict(response.data or {})
    for key in ('dataset_id','dataset_name','dataset_version','total_rows'): data.pop(key,None)
    return {'data':data,'guidance':'Use only current approved returned facts. No writes, notifications or reservations were made.'}


class CollaborateRequest(BaseModel):
    model_config={'extra':'forbid'}
    query: str=Field(min_length=1,max_length=160)
    filters: dict=Field(default_factory=dict,max_length=8)
    retrieval_mode: str='vector'
    limit: int=Field(4,ge=1,le=10,strict=True)
    confirmed_aws_model: bool=Field(strict=True)

@router.post('/collaborate')
def collaborate_read(payload:CollaborateRequest,request:Request,customer=Depends(get_current_customer),db:Session=Depends(get_db)):
    if (not settings.COMPANY_AWS_MODEL_AGENTS_ENABLED or settings.DRY_RUN_TEST_MODE or settings.ENVIRONMENT.casefold()!='development' or
        request.client is None or request.client.host not in ('127.0.0.1','::1')):
        raise HTTPException(404,'Amazon model collaboration unavailable.')
    if not payload.confirmed_aws_model: raise HTTPException(422,'Explicit Amazon model consent required.')
    from app.services.agent import model_review
    scope=customer_scope(db,customer)
    started=monotonic()
    capacity=model_runtime.CAPACITY
    if not capacity.acquire(blocking=False):
        model_runtime.record(scope[1],'rest','busy',started,bind=db.get_bind())
        raise HTTPException(503,'Amazon model capacity is busy. Use ordinary catalogue search or retry.')
    outcome='rejected'
    models=(settings.COMPANY_AWS_PLANNER_MODEL,settings.COMPANY_AWS_REVIEWER_MODEL)
    def authorize():
        if not settings.COMPANY_AWS_MODEL_AGENTS_ENABLED or settings.DRY_RUN_TEST_MODE or settings.ENVIRONMENT.casefold()!='development' or models!=(settings.COMPANY_AWS_PLANNER_MODEL,settings.COMPANY_AWS_REVIEWER_MODEL):
            raise HTTPException(409,'Amazon model configuration changed.')
        if customer_scope(db,customer)!=scope: raise HTTPException(403,'Customer scope changed.')
    try:
        result=model_review.collaborate(db,scope[1],payload.query,payload.filters,planner=models[0],
            reviewer=models[1],mode=payload.retrieval_mode,limit=payload.limit,
            provider=model_review.amazon_model,authorize=authorize)
        outcome='succeeded';return result
    except (ValueError,TypeError,KeyError): raise HTTPException(409,'Amazon model plan could not be verified. Use ordinary catalogue search or clarify.')
    finally:
        capacity.release();model_runtime.record(scope[1],'rest',outcome,started,bind=db.get_bind())

@router.get('/model-metrics')
def model_metrics(request:Request,user=Depends(require_role(['admin','super_owner'])),db:Session=Depends(get_db)):
    if (not settings.COMPANY_AWS_MODEL_AGENTS_ENABLED or settings.ENVIRONMENT.casefold()!='development' or
        request.client is None or request.client.host not in ('127.0.0.1','::1')):
        raise HTTPException(404,'Amazon model metrics unavailable.')
    return model_runtime.snapshot(current_staff_scope(db,user))

class RelatedRequest(BaseModel):
    model_config={'extra':'forbid'}
    seed: str=Field(min_length=1,max_length=255)
    fields: list[str]=Field(min_length=1,max_length=3)
    filters: dict=Field(default_factory=dict,max_length=8)
    limit: int=Field(4,ge=1,le=10,strict=True)

@router.post('/related-properties')
def related_properties(payload:RelatedRequest,customer=Depends(get_current_customer),db:Session=Depends(get_db)):
    from app.services.dataset.relationship_graph import related_properties as read
    scope=customer_scope(db,customer)
    try:result=read(db,scope[1],payload.seed,payload.fields,payload.filters,payload.limit)
    except (ValueError,TypeError,KeyError):raise HTTPException(409,'Current relationship query could not be verified.')
    if customer_scope(db,customer)!=scope:raise HTTPException(403,'Customer scope changed.')
    return result

@router.get('/durable-model-metrics')
def durable_model_metrics(request:Request,user=Depends(require_role(['admin','super_owner'])),db:Session=Depends(get_db)):
    from app.services.agent import durable_metrics
    if not durable_metrics.enabled() or request.client is None or request.client.host not in ('127.0.0.1','::1'):
        raise HTTPException(404,'Durable model metrics unavailable.')
    scope=current_staff_scope(db,user)
    result=durable_metrics.snapshot(db,scope)
    if current_staff_scope(db,user)!=scope:raise HTTPException(403,'Staff scope changed.')
    return result


class HierarchyRequest(BaseModel):
    model_config={'extra':'forbid'}
    levels: list[str]=Field(min_length=1,max_length=3)
    path: list[str]=Field(default_factory=list,max_length=3)
    filters: dict=Field(default_factory=dict,max_length=8)
    limit: int=Field(4,ge=1,le=10,strict=True)

@router.post('/catalogue-hierarchy')
def catalogue_hierarchy(payload:HierarchyRequest,customer=Depends(get_current_customer),db:Session=Depends(get_db)):
    from app.services.dataset.hierarchical_retrieval import browse
    scope=customer_scope(db,customer)
    try:result=browse(db,scope[1],payload.levels,payload.path,payload.filters,payload.limit)
    except (ValueError,TypeError,KeyError):raise HTTPException(409,'Current catalogue hierarchy could not be verified.')
    if customer_scope(db,customer)!=scope:raise HTTPException(403,'Customer scope changed.')
    return result


@router.get('/catalogue-hierarchy/fields')
def catalogue_hierarchy_fields(customer=Depends(get_current_customer),db:Session=Depends(get_db)):
    from app.services.dataset.hierarchical_retrieval import approved_options
    scope=customer_scope(db,customer)
    try:result=approved_options(db,scope[1])
    except (ValueError,TypeError,KeyError):raise HTTPException(409,'Current catalogue hierarchy unavailable.')
    if customer_scope(db,customer)!=scope:raise HTTPException(403,'Customer scope changed.')
    return result
