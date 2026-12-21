"""Bounded Amazon Bedrock model collaboration. Models never see tenant data or execute tools.
Only a descriptive rewrite is proposed; the original query and user-approved hard
filters remain authoritative. A separate reviewer can veto, never authorize writes.
"""
import json
import re
import time
from app.services.dataset.vector_retrieval import VectorReadPlan, terms
from app.services.dataset.read_plan import _catalogue, _review
from app.services.dataset.retrieval import query_universal_dataset
from app.services.agent.amazon_inference import amazon_model, approved_reasoning_model


def _validate_query(query, fields):
    return VectorReadPlan.create(query=query, fields=fields, limit=10, intent='search', sort_by=None,
        aggregate_op=None, aggregate_field=None, record_identifiers=None, conversation_context=None)


def collaborate(db, company, query, filters, *, planner, reviewer, mode='vector', limit=4, provider=amazon_model, authorize=lambda: None):
    """Two separate model calls at most. No model-generated filters or identities.
    The rewrite is accepted only if it preserves the complete normalized lexical
    term set. It can improve ordering/known aliases; it cannot broaden constraints.
    Original and accepted rewrite are retrieved independently, reviewed and fused.
    """
    if not all(approved_reasoning_model(x) for x in (planner, reviewer)):
        raise ValueError('Approved Amazon Nova model IDs required.')
    if mode not in ('vector','semantic','hybrid') or type(limit) is not int or not 1<=limit<=10:
        raise ValueError('Unsupported descriptive retrieval mode.')
    identity = _catalogue(db, company)
    _validate_query(query, identity[2])
    if not isinstance(filters,dict) or len(filters)>8: raise ValueError('Explicit bounded filters required.')
    if filters:
        from app.api.v1.company_search_memory import _filters
        _filters(filters,identity[2])
    # The user-provided descriptive text alone is sent to the Amazon model.
    # No company IDs, prices, contact records, filters or retrieved data.
    if len(query)>160 or not re.fullmatch(r'[\w ,.&()/+-]+',query) or not query.strip():
        raise ValueError('Use short descriptive property terms only.')
    started=time.monotonic(); authorize()
    proposed=provider(planner,'Rewrite descriptive property keywords without changing meaning. Return only JSON {"query":"..."}. Preserve all terms and do not add conditions.',{'query':query})
    if set(proposed)!= {'query'} or not isinstance(proposed['query'],str): raise ValueError('Invalid planner output.')
    rewrite=proposed['query']
    _validate_query(rewrite,identity[2])
    if len(rewrite)>160 or not re.fullmatch(r'[\w ,.&()/+-]+',rewrite) or set(terms(rewrite))!=set(terms(query)):
        raise ValueError('Planner changed descriptive constraints.')
    authorize()
    verdict=provider(reviewer,'Independently check that the proposed property query has the same meaning. Return only JSON {"approved":true} or {"approved":false}. Do not execute tools.',{'original':query,'proposed':rewrite})
    if set(verdict)!= {'approved'} or verdict['approved'] is not True: raise ValueError('Independent reviewer did not approve the rewrite.')
    planning_ms=round((time.monotonic()-started)*1000,2)
    authorize()
    if _catalogue(db,company)!=identity: raise ValueError('Catalogue changed during planning.')
    start=time.monotonic(); evidence={}; scores={}
    branches=[query] if rewrite.strip().casefold()==query.strip().casefold() else [query,rewrite]
    for text in branches:
        result=query_universal_dataset(db,company_id=company,dataset_id=identity[0],query_text=text,filters=filters or None,limit=10,retrieval_mode=mode)
        records=result.get('records',[])
        if result.get('requires_clarification') or result.get('total_matches')!=len(records):
            raise ValueError('Retrieval exceeds bounded complete result set.')
        if result.get('dataset_id')!=str(identity[0]) or result.get('dataset_version')!=identity[1]: raise ValueError('Evidence provenance changed.')
        _review(db,identity,records)
        for rank,row in enumerate(records,1):
            key=row['record_id']
            if key in evidence and evidence[key]['raw_attributes']!=row['raw_attributes']: raise ValueError('Evidence conflict.')
            evidence[key]=row; scores[key]=scores.get(key,0)+1/(60+rank)
    rows=[evidence[k] for k in sorted(evidence,key=lambda k:(-scores[k],k))]
    _review(db,identity,rows); authorize()
    if _catalogue(db,company)!=identity: raise ValueError('Catalogue changed during retrieval.')
    return {'records':rows[:limit],'total_matches':len(rows),'found':bool(rows),'model_reviewed':True,
        'original_query_preserved':True,'branch_count':len(branches),'booking_confirmed':False,
        'timings_ms':{'planning':planning_ms,'retrieval':round((time.monotonic()-start)*1000,2)},
        'guidance':'Describe only returned approved records. No booking or notification was made.'}
