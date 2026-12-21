"""Optional daily aggregate counts shared by workers on the same database.
No payloads. Best effort, no replay on uncertain commit. Separate DB transaction.
"""
import time
import math
from sqlalchemy import select,case,func
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
from app.models import CompanyAIMetric as Row, Company
from app.core.config import settings

RETENTION_DAYS=30

def enabled():
    return settings.COMPANY_DURABLE_AI_METRICS_ENABLED and settings.ENVIRONMENT.casefold()=='development' and not settings.DRY_RUN_TEST_MODE

def persist(bind,company,channel,outcome,elapsed_ms,*,now=None):
    from app.services.agent.model_runtime import CHANNELS,OUTCOMES
    if not enabled() or channel not in CHANNELS or outcome not in OUTCOMES or not math.isfinite(elapsed_ms):return False
    day=int((time.time() if now is None else now)//86400); ms=round(max(0,min(elapsed_ms,120000)))
    try:
        with Session(bind) as db:
            if db.get(Company,company) is None:return False
            dialect=db.get_bind().dialect.name
            if dialect=='sqlite':from sqlalchemy.dialects.sqlite import insert
            elif dialect=='postgresql':from sqlalchemy.dialects.postgresql import insert
            else:return False
            stmt=insert(Row).values(company_id=company,utc_day=day,channel=channel,outcome=outcome,count=1,total_ms=ms,max_ms=ms)
            db.execute(stmt.on_conflict_do_update(index_elements=['company_id','utc_day','channel','outcome'],set_={
                'count':Row.count+1,'total_ms':Row.total_ms+ms,'max_ms':case((Row.max_ms<ms,ms),else_=Row.max_ms)}))
            db.commit();return True
    except (SQLAlchemyError,ValueError,TypeError):return False

def snapshot(db,company,*,now=None):
    from app.services.agent.model_runtime import CHANNELS,OUTCOMES
    day=int((time.time() if now is None else now)//86400)
    rows=db.execute(select(Row.channel,Row.outcome,func.sum(Row.count),func.sum(Row.total_ms),func.max(Row.max_ms)).where(
        Row.company_id==company,Row.utc_day>=day-RETENTION_DAYS+1,Row.utc_day<=day).group_by(Row.channel,Row.outcome)).all()
    channels={c:{'counts':dict.fromkeys(OUTCOMES,0),'total_ms':0,'max_ms':0} for c in CHANNELS}
    for c,o,n,total,maximum in rows:
        if c not in CHANNELS or o not in OUTCOMES:continue
        target=channels[c];target['counts'][o]=int(n);target['total_ms']+=int(total);target['max_ms']=max(target['max_ms'],maximum)
    for target in channels.values():target['mean_ms']=round(target.pop('total_ms')/max(1,sum(target['counts'].values())),2)
    return {'scope':'current_company_shared_database','persistent':True,'window_days':RETENTION_DAYS,'channels':channels,'best_effort':True,'latency_capped_ms':120000}
