"""Offline evaluation of independently labelled conversation turns.

Inputs are structured assertions supplied by a human/test harness, not transcripts
or a model's self-assessment. No inference, database or network operation.
"""
from dataclasses import dataclass
from statistics import mean
import math

@dataclass(frozen=True)
class TurnCase:
    case_id: str
    required_facts: tuple[str, ...]
    allowed_facts: tuple[str, ...]
    observed_facts: tuple[str, ...]
    expected_actions: tuple[str, ...]
    observed_actions: tuple[str, ...]
    expected_clarification: bool
    observed_clarification: bool
    elapsed_ms: float


def _labels(labels):
    if not isinstance(labels, tuple) or len(labels) > 100 or any(not isinstance(x,str) or not x or len(x)>160 or not x.isprintable() for x in labels):
        raise ValueError('Invalid labelled assertions.')
    result=set(labels)
    if len(result)!=len(labels):raise ValueError('Duplicate labelled assertion.')
    return result


def evaluate_turns(cases):
    """Measure groundedness, required fact coverage, exact actions and clarification.
    Extra action occurrences must have unique event labels; missing and unauthorized
    actions fail the entire turn. Empty expected/observed fact sets score as exact.
    """
    cases=list(cases)
    if not 1<=len(cases)<=1000:raise ValueError('One to 1000 labelled turns required.')
    ids=set();rows=[];latencies=[]
    for case in cases:
        if not isinstance(case,TurnCase) or not isinstance(case.case_id,str) or not case.case_id or len(case.case_id)>80 or not case.case_id.isprintable() or case.case_id in ids:
            raise ValueError('Invalid or duplicate case identifier.')
        ids.add(case.case_id)
        required,allowed,observed,expected_actions,observed_actions=map(_labels,(case.required_facts,case.allowed_facts,case.observed_facts,case.expected_actions,case.observed_actions))
        if not required<=allowed:raise ValueError('Required facts must be allowed.')
        if type(case.expected_clarification) is not bool or type(case.observed_clarification) is not bool:
            raise ValueError('Explicit clarification labels required.')
        if type(case.elapsed_ms) not in (int,float) or not math.isfinite(case.elapsed_ms) or case.elapsed_ms<0:raise ValueError('Invalid latency.')
        unsupported=len(observed-allowed);missing=len(required-observed)
        extra_actions=len(observed_actions-expected_actions);missing_actions=len(expected_actions-observed_actions)
        clarification=case.expected_clarification==case.observed_clarification
        rows.append({'case_id':case.case_id,'unsupported_facts':unsupported,'missing_required_facts':missing,
            'unexpected_actions':extra_actions,'missing_actions':missing_actions,'clarification_correct':clarification,
            'passed':not (unsupported or missing or extra_actions or missing_actions) and clarification})
        latencies.append(case.elapsed_ms)
    return {'cases':len(rows),'passed':sum(x['passed'] for x in rows),'turn_success_rate':mean(x['passed'] for x in rows),
        'grounded_turn_rate':mean(x['unsupported_facts']==0 for x in rows),'required_fact_coverage_rate':mean(x['missing_required_facts']==0 for x in rows),
        'exact_action_rate':mean(x['unexpected_actions']==x['missing_actions']==0 for x in rows),
        'clarification_accuracy':mean(x['clarification_correct'] for x in rows),'mean_ms':mean(latencies),
        'p95_ms':sorted(latencies)[math.ceil(.95*len(latencies))-1],'results':rows,'basis':'independently_labelled_turns_not_live_voice_accuracy'}
