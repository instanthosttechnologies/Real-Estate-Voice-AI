"""Amazon Nova embeddings and version-bound company vector retrieval.
Only approved published scalar values are sent for explicit index rebuilds.
No local neural model or automatic fallback. Stale indexes fail closed.
"""
import hashlib,json,math
from sqlalchemy import select,update,delete
from app.core.config import settings
from app.models import DynamicDataset,DynamicDatasetRecord,CompanySemanticVector
from app.services.dataset.vector_retrieval import embed,cosine
from app.services.agent.amazon_inference import embed_text,EMBEDDING_MODEL,EMBEDDING_DIMENSION,check_live

MAX_INDEX_ROWS=1000
MAX_DOCUMENT_CHARS=3000
MIN_SCORE=0.65

class AmazonProvider:
    revision=f"{EMBEDDING_MODEL}:{EMBEDDING_DIMENSION}:v1"
    def encode(self,texts,*,purpose="GENERIC_INDEX"):
        return [embed_text(text,purpose) for text in texts]


def get_provider():
    if not settings.COMPANY_SEMANTIC_SEARCH_ENABLED: raise ValueError('Amazon semantic search is disabled.')
    check_live()
    return AmazonProvider()


def document(row,fields):
    raw=row.raw_data or {}
    # Include only bounded scalar approved values. Hash the entire approved values
    # so any change invalidates the index, even beyond the text truncation limit.
    approved={f:raw[f] for f in fields if f in raw}
    canonical=json.dumps(approved,ensure_ascii=False,sort_keys=True,separators=(',',':'),default=str,allow_nan=False)
    digest=hashlib.sha256(canonical.encode()).hexdigest()
    body=' '.join(f'{f}: {str(v)[:512]}' for f,v in approved.items() if isinstance(v,(str,int,float)) and not isinstance(v,bool))[:MAX_DOCUMENT_CHARS]
    if not body.strip(): raise ValueError('An approved record has no indexable scalar content.')
    return body,digest


def unit(values):
    if not isinstance(values,(list,tuple)) or not 2<=len(values)<=2048 or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in values):
        raise ValueError('Invalid embedding vector.')
    norm=math.sqrt(sum(float(v)*float(v) for v in values))
    if not math.isfinite(norm) or norm<=0: raise ValueError('Invalid embedding magnitude.')
    return [float(v)/norm for v in values]


def current(db,company):
    datasets=db.scalars(select(DynamicDataset).where(DynamicDataset.company_id==company,DynamicDataset.is_active.is_(True),DynamicDataset.status=='active').limit(2).execution_options(populate_existing=True)).all()
    if len(datasets)!=1 or not datasets[0].approved_fields: raise ValueError('A unique approved published catalogue is required.')
    return datasets[0]


def source_rows(db,ds):
    from app.services.dataset.retrieval import _is_public_actual_project
    rows=db.scalars(select(DynamicDatasetRecord).where(DynamicDatasetRecord.dataset_id==ds.id,DynamicDatasetRecord.sheet_name==ds.primary_sheet).limit(MAX_INDEX_ROWS+1).execution_options(populate_existing=True)).all()
    if len(rows)>MAX_INDEX_ROWS: raise ValueError('Catalogue exceeds the semantic index row limit.')
    return [r for r in rows if _is_public_actual_project(r.raw_data or {})]


def build_index(db,company,staff):
    from app.api.v1.company_visits import current_staff_scope
    if settings.DRY_RUN_TEST_MODE: raise ValueError('Dry-run mode: no semantic index changed.')
    if company is None or current_staff_scope(db,staff)!=company: raise ValueError('Company staff required.')
    provider=get_provider(); ds=current(db,company)
    ident=(ds.id,ds.version,tuple(ds.approved_fields),ds.primary_sheet)
    rows=source_rows(db,ds)
    entries={r.id:document(r,ident[2]) for r in rows}
    if not entries: raise ValueError('No published indexable records.')
    vectors=provider.encode([v[0] for v in entries.values()])
    if len(vectors)!=len(entries): raise ValueError('Incomplete embedding output.')
    normalized=[unit(v) for v in vectors]
    if len({len(v) for v in normalized})!=1: raise ValueError('Inconsistent embedding dimensions.')
    try:
        if current_staff_scope(db,staff,lock=True)!=company: raise ValueError('Staff scope changed.')
        changed=db.execute(update(DynamicDataset).where(DynamicDataset.id==ident[0],DynamicDataset.company_id==company,
            DynamicDataset.is_active.is_(True),DynamicDataset.status=='active').values(status='active'))
        if changed.rowcount!=1: raise ValueError('Catalogue changed.')
        latest=current(db,company)
        if (latest.id,latest.version,tuple(latest.approved_fields),latest.primary_sheet)!=ident: raise ValueError('Catalogue changed.')
        if {r.id:document(r,ident[2]) for r in source_rows(db,latest)}!=entries: raise ValueError('Catalogue records changed.')
        db.execute(delete(CompanySemanticVector).where(CompanySemanticVector.company_id==company,CompanySemanticVector.dataset_id==ident[0]))
        db.add_all([CompanySemanticVector(record_id=rid,company_id=company,dataset_id=ident[0],dataset_version=ident[1],
            model_revision=provider.revision,source_digest=entry[1],embedding=vec) for (rid,entry),vec in zip(entries.items(),normalized)])
        db.commit()
        return {'indexed_records':len(entries),'model_revision':provider.revision,'dataset_version':ident[1]}
    except Exception:
        db.rollback();raise


def rank_semantic(db,dataset,plan,rows,mode):
    if dataset.company_id is None: raise ValueError('Semantic retrieval requires a company-scoped catalogue.')
    if len(rows)>MAX_INDEX_ROWS: raise ValueError('Catalogue exceeds the semantic index row limit.')
    provider=get_provider()
    # Verify complete current index for all filtered records before embedding query.
    vectors=db.scalars(select(CompanySemanticVector).where(CompanySemanticVector.company_id==dataset.company_id,
        CompanySemanticVector.dataset_id==dataset.id,CompanySemanticVector.dataset_version==dataset.version,
        CompanySemanticVector.model_revision==provider.revision)).all()
    by_id={v.record_id:v for v in vectors}
    checked=[]
    for row in rows:
        body,digest=document(row,plan.fields); stored=by_id.get(row.id)
        if stored is None or stored.source_digest!=digest: raise ValueError('Semantic index missing or stale; request an administrator rebuild.')
        checked.append((row,body,unit(stored.embedding)))
    if not checked: return []
    raw=provider.encode([plan.query],purpose="TEXT_RETRIEVAL")
    if len(raw)!=1: raise ValueError('Invalid query embedding output.')
    q=unit(raw[0]); results=[]; lexical=embed(plan.query)
    for row,body,vector in checked:
        if len(vector)!=len(q): raise ValueError('Embedding dimensions changed; rebuild semantic index.')
        score=max(-1.0,min(1.0,sum(a*b for a,b in zip(q,vector))))
        if score<MIN_SCORE: continue
        if mode=='hybrid': score=0.8*score+0.2*cosine(lexical,embed(body))
        results.append((round(score,6),row))
    return sorted(results,key=lambda item:(-item[0],str(item[1].id)))
