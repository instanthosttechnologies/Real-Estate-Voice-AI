"""Opt-in periodic physical expiry, bounded and transactionally rechecked.
Never deletes an active session claim, audit event, customer or booking.
"""
import time
from sqlalchemy import select,delete,update,tuple_
from app.core.config import settings
from app.models import CompanySearchMemory as Memory, CompanyAIMetric as Metric, VoiceReadCheckpoint as Checkpoint
from app.services.agent.durable_metrics import RETENTION_DAYS

BATCH=200

def enabled():
    return settings.COMPANY_AI_RETENTION_ENABLED and settings.ENVIRONMENT.casefold()=='development' and not settings.DRY_RUN_TEST_MODE

def purge(db,*,now=None):
    if not enabled():return {'enabled':False,'memory':0,'metrics':0,'ready_checkpoints':0,'active_payloads_cleared':0}
    now=int(time.time() if now is None else now);day=now//86400
    result={'enabled':True}
    try:
        for label,model,keys,condition in (
            ('memory',Memory,(Memory.company_id,Memory.user_id,Memory.customer_id),Memory.expires_at<=now),
            ('metrics',Metric,(Metric.company_id,Metric.utc_day,Metric.channel,Metric.outcome),Metric.utc_day<day-RETENTION_DAYS+1),
            ('ready_checkpoints',Checkpoint,(Checkpoint.session_key,), (Checkpoint.state=='ready') & (Checkpoint.expires_at<=now))):
            selected=select(*keys).where(condition).order_by(*keys).limit(BATCH)
            selector=tuple_(*keys).in_(selected) if len(keys)>1 else keys[0].in_(selected)
            result[label]=db.execute(delete(model).where(condition,selector).execution_options(synchronize_session=False)).rowcount
        expired=(Checkpoint.state=='active') & (Checkpoint.expires_at>0) & (Checkpoint.expires_at<=now)
        selected=select(Checkpoint.session_key).where(expired).order_by(Checkpoint.session_key).limit(BATCH)
        result['active_payloads_cleared']=db.execute(update(Checkpoint).where(expired,Checkpoint.session_key.in_(selected)).values(ciphertext='',expires_at=0).execution_options(synchronize_session=False)).rowcount
        db.commit();return result
    except Exception:
        db.rollback();raise
