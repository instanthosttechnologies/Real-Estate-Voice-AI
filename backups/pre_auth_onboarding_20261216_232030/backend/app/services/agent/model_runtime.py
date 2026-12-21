"""Process-local capacity and bounded, payload-free operational metrics.
Not a distributed quota or persistent monitoring service. Tenant counters are
isolated and evicted at a fixed cap; no query, identity, or result text is retained.
"""
from collections import OrderedDict
from threading import BoundedSemaphore, Lock
from time import monotonic

CAPACITY = BoundedSemaphore(2)
OUTCOMES = ('succeeded','rejected','busy','timeout','cancelled')
CHANNELS = ('rest','voice')
MAX_COMPANIES = 128
_LOCK = Lock()
_STATS = OrderedDict()

def _empty():
    return {channel:{'counts':dict.fromkeys(OUTCOMES,0),'total_ms':0.0,'max_ms':0.0} for channel in CHANNELS}

def record(company,channel,outcome,started,*,bind=None):
    if channel not in CHANNELS or outcome not in OUTCOMES: raise ValueError('Invalid metric.')
    elapsed=max(0.0,(monotonic()-started)*1000)
    with _LOCK:
        data=_STATS.pop(company,None) or _empty()
        target=data[channel];target['counts'][outcome]+=1
        target['total_ms']+=elapsed;target['max_ms']=max(target['max_ms'],elapsed)
        _STATS[company]=data
        while len(_STATS)>MAX_COMPANIES: _STATS.popitem(last=False)

    if bind is not None:
        from app.services.agent.durable_metrics import persist
        persist(bind,company,channel,outcome,elapsed)

def snapshot(company):
    with _LOCK:
        data=_STATS.get(company) or _empty()
        return {'scope':'current_company_current_worker','persistent':False,'capacity_per_worker':2,
            'channels':{k:{'counts':dict(v['counts']),'mean_ms':round(v['total_ms']/max(1,sum(v['counts'].values())),2),
                'max_ms':round(v['max_ms'],2)} for k,v in data.items()}}
