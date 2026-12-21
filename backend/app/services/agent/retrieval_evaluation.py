"""Offline retrieval evaluation against an independently specified labelled set.
No live customer text, automatic labels, external judge, or claim about voice accuracy.
"""
from dataclasses import dataclass
from statistics import mean

@dataclass(frozen=True)
class RetrievalCase:
    expected_ids: tuple[str,...]
    returned_ids: tuple[str,...]
    elapsed_ms: float


def evaluate(cases):
    import math
    cases=list(cases)
    if not cases: raise ValueError('At least one labelled evaluation case required.')
    precision=[];recall=[];exact=[];unexpected=0;latency=[]
    for case in cases:
        expected=set(case.expected_ids); actual=set(case.returned_ids)
        if len(expected)!=len(case.expected_ids) or len(actual)!=len(case.returned_ids) or any(not isinstance(x,str) or not x for x in expected|actual):
            raise ValueError('Evaluation IDs must be distinct nonempty strings.')
        if not math.isfinite(case.elapsed_ms) or case.elapsed_ms<0: raise ValueError('Invalid latency.')
        hits=len(expected&actual); unexpected+=len(actual-expected)
        precision.append(hits/len(actual) if actual else float(not expected))
        recall.append(hits/len(expected) if expected else 1.0)
        exact.append(float(actual==expected));latency.append(case.elapsed_ms)
    return {'cases':len(cases),'macro_precision':mean(precision),'macro_recall':mean(recall),'exact_set_accuracy':mean(exact),
            'unexpected_records':unexpected,'mean_ms':mean(latency),'p95_ms':sorted(latency)[math.ceil(.95*len(latency))-1]}
