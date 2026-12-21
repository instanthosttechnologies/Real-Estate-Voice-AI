"""Bounded exact-value property relationship retrieval; not inferred knowledge.
A graph path is a seed record -> approved categorical value -> related record.
Only explicit current published facts are exposed. No LLM, embeddings or writes.
"""
import re
from sqlalchemy import select
from app.models import DynamicDataset, DynamicDatasetRecord
from app.services.dataset.read_plan import _catalogue, _review
from app.services.dataset.retrieval import _is_public_actual_project, _evaluate_filter_condition

RELATIONS = {'city','location','locality','propertytype','propertycategory','configuration','configurationtype','bhk','propertystatus'}

def _norm(value):
    return ' '.join(value.casefold().split()) if isinstance(value,str) and 0<len(value)<=160 and value.isprintable() else None

def related_properties(db,company,seed,fields,filters,limit):
    from app.api.v1.company_search_memory import _filters
    identity=_catalogue(db,company)
    ds=db.get(DynamicDataset,identity[0],populate_existing=True)
    if ds.domain_name.strip().casefold().replace(' ','') not in ('realestate','properties'): raise ValueError('Real estate catalogue required.')
    if not isinstance(seed,str) or not seed or seed!=seed.strip() or not seed.isprintable() or len(seed)>255: raise ValueError('Exact seed required.')
    if type(limit) is not int or not 1<=limit<=10 or not isinstance(fields,list) or not 1<=len(fields)<=3 or len(set(fields))!=len(fields): raise ValueError('Bounded unique relationship fields required.')
    if any(f not in identity[2] or re.sub(r'[^a-z]','',f.casefold()) not in RELATIONS for f in fields): raise ValueError('Relationship field not approved.')
    if filters: _filters(filters,identity[2])
    elif not isinstance(filters,dict): raise ValueError('Invalid filters.')
    rows=db.scalars(select(DynamicDatasetRecord).where(DynamicDatasetRecord.dataset_id==identity[0],DynamicDatasetRecord.sheet_name==identity[4]).limit(5001).execution_options(populate_existing=True)).all()
    if len(rows)>5000: raise ValueError('Catalogue exceeds graph bound.')
    rows=[r for r in rows if _is_public_actual_project(r.raw_data or {})]
    identities={}
    for row in rows:
        key=str(row.record_identifier).strip().casefold()
        identities[key]=identities.get(key,0)+1
    candidates=[r for r in rows if isinstance(r.record_identifier,str) and r.record_identifier.strip().casefold()==seed.casefold()]
    if len(candidates)!=1 or candidates[0].record_identifier!=seed: raise ValueError('Seed not uniquely identified.')
    origin=candidates[0]; raw=origin.raw_data or {}; anchors={f:_norm(raw.get(f)) for f in fields}
    if any(not x for x in anchors.values()): raise ValueError('Seed has no approved relationship value.')
    def project(r):return {'record_id':r.record_identifier,'raw_attributes':{k:v for k,v in (r.raw_data or {}).items() if k in identity[2]}}
    found=[]
    for r in rows:
        if r.id==origin.id:continue
        attrs=r.raw_data or {}
        if any(not _evaluate_filter_condition(attrs.get(k),v) for k,v in filters.items()):continue
        edges=[{'field':f,'value':attrs[f]} for f in fields if _norm(attrs.get(f))==anchors[f]]
        if not edges:continue
        if not isinstance(r.record_identifier,str) or not r.record_identifier.strip() or not r.record_identifier.isprintable() or identities[str(r.record_identifier).strip().casefold()]!=1:raise ValueError('Ambiguous related identifier.')
        found.append({'record':project(r),'shared_values':edges})
    found.sort(key=lambda x:(-len(x['shared_values']),x['record']['record_id']))
    returned=found[:limit]
    _review(db,identity,[project(origin)]+[x['record'] for x in returned])
    if _catalogue(db,company)!=identity:raise ValueError('Catalogue changed.')
    return {'seed':project(origin),'related':returned,'total_matches':len(found),'relationship_type':'exact_shared_approved_value','booking_confirmed':False,
        'guidance':'Shared values are catalogue facts, not evidence of physical proximity, availability or suitability. Only returned records may be described.'}
