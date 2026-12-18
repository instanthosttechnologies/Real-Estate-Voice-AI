"""Bounded read plans with exact dependencies, alternative retrieval and independent evidence review."""
from sqlalchemy import select
from app.models import DynamicDataset, DynamicDatasetRecord
from app.schemas.agent_tools import AgentToolResponse
from app.services.dataset.retrieval import query_universal_dataset, _is_public_actual_project


def _failure(message):
    return AgentToolResponse(tool_name='query_business_dataset',success=False,error_message=message,
        anti_hallucination_guidance='No complete read plan result was verified. Do not use partial results. Ask the customer to clarify, then submit a new read-only plan; do not relax constraints automatically.')


def _catalogue(db,company):
    rows=db.scalars(select(DynamicDataset).where(DynamicDataset.company_id==company,
        DynamicDataset.is_active.is_(True),DynamicDataset.status=='active').limit(2).execution_options(populate_existing=True)).all()
    if len(rows)!=1 or not rows[0].approved_fields: raise ValueError('A unique approved published catalogue is required.')
    ds=rows[0]
    return (ds.id, ds.version, tuple(ds.approved_fields), ds.display_identifier, ds.primary_sheet)


class EvidenceChanged(ValueError):
    """A retrieved record failed independent current-row validation."""


def _review(db,identity,records):
    """Independent fresh row check; never trust an earlier tool result as authority."""
    if not records: return
    identifiers=[r['record_id'] for r in records]
    if any(not isinstance(x,str) or not x.strip() or len(x)>255 for x in identifiers): raise ValueError('Invalid identifier.')
    if len(set(x.strip().casefold() for x in identifiers))!=len(identifiers): raise ValueError('Duplicate identifier.')
    # SQL lower() has dialect-specific Unicode behavior; scan a bounded current primary sheet.
    rows=db.scalars(select(DynamicDatasetRecord).where(DynamicDatasetRecord.dataset_id==identity[0],
        DynamicDatasetRecord.sheet_name==identity[4]).limit(5001).execution_options(populate_existing=True)).all()
    if len(rows)>5000: raise ValueError('Evidence review exceeds catalogue bound.')
    for record in records:
        ident=record['record_id']
        matches=[r for r in rows if str(r.record_identifier).strip().casefold()==ident.strip().casefold()
            and _is_public_actual_project(r.raw_data or {}) and str((r.raw_data or {}).get('Record_Type') or '').strip().lower() not in ('portfolio_summary','duplicate_alias')]
        if len(matches)!=1 or matches[0].record_identifier!=ident: raise EvidenceChanged('Evidence identity changed or ambiguous.')
        expected={k:v for k,v in (matches[0].raw_data or {}).items() if k in identity[2]}
        if record.get('raw_attributes')!=expected: raise EvidenceChanged('Evidence fields changed.')


def _run(db,company,identity,step,**override):
    if _catalogue(db,company)!=identity: raise ValueError('Catalogue changed during plan.')
    kwargs=dict(query_text=step.query,filters=step.filters,sort_by=step.sort_by,sort_order=step.sort_order,
        limit=step.limit,intent=step.intent,aggregate_field=step.aggregate_field,aggregate_op=step.aggregate_op,
        record_identifiers=step.record_identifiers,retrieval_mode=step.retrieval_mode)
    kwargs.update(override)
    data=query_universal_dataset(db,company_id=company,dataset_id=identity[0],**kwargs)
    if _catalogue(db,company)!=identity or data.get('requires_clarification'): raise ValueError('Catalogue changed or ambiguous.')
    if data.get('dataset_id') not in (None,str(identity[0])) or data.get('dataset_version') not in (None,identity[1]): raise ValueError('Provenance mismatch.')
    records=data.get('records',[]); count=data.get('total_matches')
    if not isinstance(records,list) or type(count) is not int or count<0 or len(records)>kwargs['limit'] or len(records)>count: raise ValueError('Count mismatch.')
    _review(db,identity,records)
    return data


def execute_read_plan(db,args):
    # Retry the original immutable plan once after a failed evidence review.
    # Never weaken its filters, replay writes or retry authorization/ambiguity errors.
    try:
        return _execute_read_plan(db,args,retry=True)
    except EvidenceChanged:
        return _execute_read_plan(db,args,retry=False)


def _execute_read_plan(db,args,*,retry):
    if db is None or args.company_id is None or args.dataset_id is not None:
        return _failure('Multi-step plans require a company-scoped published catalogue.')
    if (args.query is not None or args.filters is not None or args.sort_by is not None or
            args.aggregate_field is not None or args.aggregate_op is not None or
            args.record_identifiers is not None or args.conversation_context is not None or
            args.intent not in ('search',None) or args.limit!=4 or args.sort_order not in ('asc',None) or
            args.retrieval_mode!='keyword'):
        return _failure('Do not mix a read plan with a separate top-level query.')
    try:
        identity=_catalogue(db,args.company_id)
        approved={k.casefold() for k in identity[2]}
        for number,step in enumerate(args.read_plan,1):
            if step.intent not in ('search','count','aggregate','compare','details') or step.retrieval_mode not in ('keyword','vector','semantic','hybrid'):
                raise ValueError('Unsupported read step.')
            if step.filters and (len(step.filters)>16 or any(k.strip().casefold() not in approved for k in step.filters)):
                raise ValueError('Unapproved read-plan filter.')
            if any(x is not None and x.strip().casefold() not in approved for x in (step.sort_by,step.aggregate_field)):
                raise ValueError('Unapproved read-plan field.')
            if step.record_identifiers and (len(step.record_identifiers)>10 or any(len(x)>255 for x in step.record_identifiers)):
                raise ValueError('Too many or oversized record identifiers.')
            ref=step.use_records_from_step
            if ref is not None:
                if (ref>=number or args.read_plan[ref-1].intent!='search' or step.intent not in ('compare','details') or
                    step.query is not None or step.filters is not None or step.record_identifiers is not None or
                    step.query_alternatives is not None or step.sort_by is not None or step.aggregate_field is not None or
                    step.aggregate_op is not None or step.retrieval_mode!='keyword'):
                    raise ValueError('Only exact details/comparison may depend on a prior search.')
            elif step.intent in ('compare','details'):
                if not step.record_identifiers or (step.intent=='compare' and len(step.record_identifiers)<2): raise ValueError('Exact identifiers required.')
            if step.query_alternatives is not None:
                from app.services.dataset.vector_retrieval import VectorReadPlan
                if (step.intent!='search' or step.retrieval_mode!='vector' or step.query is not None or step.sort_by is not None or
                    step.aggregate_op is not None or step.aggregate_field is not None or step.record_identifiers is not None):
                    raise ValueError('Alternatives require descriptive vector search only.')
                if len({q.strip().casefold() for q in step.query_alternatives})!=len(step.query_alternatives): raise ValueError('Duplicate alternatives.')
                for q in step.query_alternatives:
                    VectorReadPlan.create(query=q,fields=identity[2],limit=10,intent='search',sort_by=None,aggregate_op=None,aggregate_field=None,record_identifiers=None,conversation_context=None)
        results=[]
        for number,step in enumerate(args.read_plan,1):
            ref=step.use_records_from_step
            if ref is not None:
                source=results[ref-1]['records']
                if not source or len(source)>step.limit or (step.intent=='compare' and len(source)<2): raise ValueError('Insufficient dependent selection.')
                _review(db,identity,source)
                data=_run(db,args.company_id,identity,step,record_identifiers=[r['record_id'] for r in source])
                if {r['record_id']:r['raw_attributes'] for r in data['records']}!={r['record_id']:r['raw_attributes'] for r in source}: raise ValueError('Dependent evidence mismatch.')
            elif step.query_alternatives is not None:
                merged={}; support={}
                for q in step.query_alternatives:
                    branch=_run(db,args.company_id,identity,step,query_text=q,limit=10)
                    if branch['total_matches']!=len(branch['records']): raise ValueError('Alternative exceeds bounded complete union.')
                    for rank,row in enumerate(branch['records'],1):
                        key=row['record_id']; prior=merged.get(key)
                        if prior and prior['raw_attributes']!=row['raw_attributes']: raise ValueError('Conflicting alternative evidence.')
                        merged[key]=row; support[key]=support.get(key,0)+1/(60+rank)
                records=[merged[k] for k in sorted(merged,key=lambda k:(-support[k],k))]
                _review(db,identity,records)
                data={'found':bool(records),'total_matches':len(records),'records':records[:step.limit],
                    'voice_grounding':'Verified descriptive alternative matches. Only returned records may be described.'}
            else: data=_run(db,args.company_id,identity,step)
            result={'step':number,'intent':step.intent,'found':bool(data.get('found')),
                'total_matches':data['total_matches'],'records':data.get('records',[]),'aggregation':data.get('aggregation'),
                'voice_grounding':data.get('voice_grounding','')}
            if ref is not None: result['uses_returned_records_from_step']=ref
            if step.query_alternatives is not None: result['alternative_search_count']=len(step.query_alternatives)
            results.append(result)
        for result in results: _review(db,identity,result['records'])
        if _catalogue(db,args.company_id)!=identity: raise ValueError('Catalogue changed during plan.')
        return AgentToolResponse(tool_name='query_business_dataset',success=True,data={'read_plan_completed':True,'steps':results},
            anti_hallucination_guidance='Answer each verified step separately. Dependent steps cover only returned records, not all matches. Never invent facts, merge unrelated counts, or claim any write or notification.')
    except EvidenceChanged:
        if retry:
            try: current=_catalogue(db,args.company_id)
            except Exception: current=None
            if current==identity: raise
        return _failure('Evidence changed during review. Please repeat the question.')
    except (ValueError,TypeError,AttributeError,KeyError):
        return _failure('The read plan could not be validated against the current approved catalogue. Clarify the question or use separate exact queries.')
    except Exception:
        db.rollback()
        return _failure('The read plan could not be completed. Please retry or clarify the question.')
