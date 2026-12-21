"""Opt-in, loopback-only descriptive voice search. No writes or implicit consent.
A bounded worker owns its own DB session. Timeout/cancellation stops delivery and
prevents later model calls at authorization boundaries; an in-flight HTTP call may
finish, so capacity is released only when the actual worker exits.
"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import re
from threading import Event
from time import monotonic
from fastapi import HTTPException
from sqlalchemy.orm import Session
from app.core.config import settings
from app.models import Customer
from app.schemas.agent_tools import AgentToolResponse
from app.api.v1.company_visits import customer_scope
from app.services.agent import model_review, model_runtime

TOOL_NAME='search_with_amazon_ai_agents'
PREFIX='Use Amazon AI for a new descriptive search for '
_PATTERN=re.compile(r'(?:please )?use Amazon AI for a new descriptive search for ([\w ,.&()/+-]{1,160})[.!]?',re.I)
_CAPACITY=model_runtime.CAPACITY
_POOL=ThreadPoolExecutor(max_workers=2,thread_name_prefix='company-ai-read')


def enabled(loopback):
    return (loopback is True and settings.ENVIRONMENT.casefold()=='development'
        and settings.COMPANY_AWS_MODEL_AGENTS_ENABLED and settings.COMPANY_AWS_VOICE_AGENTS_ENABLED
        and not settings.DRY_RUN_TEST_MODE and not settings.DIAGNOSTIC_MINIMAL_VOICE_MODE
        and all(model_review.approved_reasoning_model(x) for x in
            (settings.COMPANY_AWS_PLANNER_MODEL,settings.COMPANY_AWS_REVIEWER_MODEL))
        )


def explicit_query(text):
    if not isinstance(text,str): return None
    match=_PATTERN.fullmatch(text.strip())
    if not match: return None
    query=match[1].rstrip('.').strip()
    # This route is a fresh descriptive search, never a filtered search or action.
    # Reuse the same bounded constraint validator before any model call.
    try: model_review._validate_query(query,('description',))
    except ValueError: return None
    return query


def tool_spec():
    return {'toolSpec':{'name':TOOL_NAME,'description':
        'Only after the exact explicit customer request '+PREFIX+'DESCRIPTIVE TERMS. '
        'Starts a fresh descriptive search without previous preferences using the approved Amazon planner and reviewer. '
        'No budget, numeric, exclusion or comparison constraints; use ordinary catalogue search for those. No arguments or writes.',
        'inputSchema':{'json':{'type':'object','properties':{},'required':[],'additionalProperties':False}}}}


def rejected():
    return AgentToolResponse(tool_name=TOOL_NAME,success=False,
        error_message='Amazon AI search unavailable, cancelled or not verified. Use ordinary catalogue search for explicit filters.',
        anti_hallucination_guidance='Do not claim a model-reviewed result or business action occurred.')


def _read(bind,scope,query,stop,planner,reviewer):
    with Session(bind) as db:
        def authorize():
            if stop.is_set() or not enabled(True): raise ValueError('Amazon search cancelled or disabled.')
            if (planner,reviewer)!=(settings.COMPANY_AWS_PLANNER_MODEL,settings.COMPANY_AWS_REVIEWER_MODEL):
                raise ValueError('Amazon model configuration changed.')
            customer=db.get(Customer,scope[2],populate_existing=True)
            if customer is None or customer_scope(db,customer)!=scope[:2]: raise ValueError('Scope changed.')
        try:
            authorize()
            result=model_review.collaborate(db,scope[1],query,{},planner=planner,reviewer=reviewer,
                mode='vector',limit=4,provider=model_review.amazon_model,authorize=authorize)
            authorize()
            return AgentToolResponse(tool_name=TOOL_NAME,success=True,data=result)
        except (ValueError,TypeError,KeyError,HTTPException):
            return rejected()


async def _metric(bind,company,outcome,started):
    # DB I/O, when explicitly enabled, must not block the voice event loop.
    from app.services.agent.durable_metrics import enabled as durable_enabled
    if durable_enabled():
        await asyncio.to_thread(model_runtime.record,company,'voice',outcome,started,bind=bind)
    else:model_runtime.record(company,'voice',outcome,started)

async def search(bind,scope,query,*,loopback,current,timeout=25.0):
    started=monotonic()
    capacity=_CAPACITY
    outcome='rejected'
    if not enabled(loopback) or not current(): return rejected()
    if not capacity.acquire(blocking=False):
        await _metric(bind,scope[1],'busy',started)
        return rejected()
    stop=Event()
    try:
        future=_POOL.submit(_read,bind,scope,query,stop,settings.COMPANY_AWS_PLANNER_MODEL,settings.COMPANY_AWS_REVIEWER_MODEL)
    except Exception:
        capacity.release();await _metric(bind,scope[1],outcome,started);return rejected()
    future.add_done_callback(lambda _: capacity.release())
    wrapped=asyncio.wrap_future(future)
    deadline=asyncio.get_running_loop().time()+timeout
    try:
        while current() and enabled(loopback):
            remaining=deadline-asyncio.get_running_loop().time()
            if remaining<=0:
                outcome='timeout';return rejected()
            done,_=await asyncio.wait({wrapped},timeout=min(.1,remaining))
            if done:
                if not current() or not enabled(loopback):
                    outcome='cancelled';return rejected()
                try:
                    result=wrapped.result()
                    outcome='succeeded' if result.success else 'rejected'
                    return result
                except Exception: return rejected()
        outcome='cancelled';return rejected()
    except asyncio.CancelledError:
        outcome='cancelled';raise
    finally:
        stop.set()
        await _metric(bind,scope[1],outcome,started)
        if not wrapped.done():
            # Consume a late exception; never deliver the late result to the model.
            def discard(f):
                if not f.cancelled(): f.exception()
            wrapped.add_done_callback(discard)
        elif not wrapped.cancelled(): wrapped.exception()
