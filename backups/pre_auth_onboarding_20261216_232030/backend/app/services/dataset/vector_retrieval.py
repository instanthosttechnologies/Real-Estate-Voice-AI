"""Bounded, local lexical feature-vector retrieval and grounded result validation.

This is not a pretrained semantic embedding model. Vectors are ephemeral and scoped
by the caller's already authorized, filtered catalogue rows. No cross-tenant cache,
remote embedding service, persistent vector database, or autonomous write actions.
"""
from collections import Counter
from dataclasses import dataclass
import math
import re
import unicodedata

MAX_ROWS = 5000
MAX_QUERY = 500
MAX_FIELD_TEXT = 512
MAX_FIELDS = 64
# Stable, explicit domain vocabulary. No model-generated synonyms.
_ALIASES = {"flat": "apartment", "flats": "apartment", "apartments": "apartment",
            "villa": "villa", "villas": "villa", "bangalore": "bengaluru",
            "gurgaon": "gurugram", "bombay": "mumbai", "madras": "chennai",
            "schools": "school", "hospitals": "hospital"}
_STOP = frozenset('a an the of in to for me show find please want need looking with and or is are'.split())


def terms(text):
    normalized = unicodedata.normalize('NFKC', text).casefold()
    return [_ALIASES.get(t,t) for t in re.findall(r'[^\W_]+',normalized) if t not in _STOP]


def embed(text):
    """Sparse unit-normalized word and character-trigram feature vector."""
    features = Counter()
    for word in terms(text):
        features['w:'+word] += 3
        if len(word) >= 4:
            padded = '^'+word+'$'
            for i in range(len(padded)-2): features['g:'+padded[i:i+3]] += 1
    norm = math.sqrt(sum(x*x for x in features.values()))
    return {key: value/norm for key,value in features.items()} if norm else {}


def cosine(left,right):
    return min(1.0, max(0.0,sum(value*right.get(key,0.0) for key,value in left.items())))


@dataclass(frozen=True)
class VectorReadPlan:
    query: str
    fields: tuple[str,...]
    limit: int

    @classmethod
    def create(cls, *, query, fields, limit, intent, sort_by, aggregate_op,
               aggregate_field, record_identifiers, conversation_context):
        if (intent != 'search' or sort_by or aggregate_op or aggregate_field or
                record_identifiers or conversation_context):
            raise ValueError('Vector mode is for descriptive search only; use keyword mode for exact, sorted, aggregate or contextual requests.')
        if not isinstance(query,str) or not query.strip() or len(query)>MAX_QUERY or not terms(query):
            raise ValueError('A bounded descriptive search query is required.')
        # Numeric and negative constraints must never be inferred by similarity.
        if re.search(r'\d|[<>≤≥]|\b(?:not|without|except|exclude|under|over|below|above|less|more|minimum|maximum|budget|between|within|or|either|neither|at least|at most)\b',query,re.I):
            raise ValueError('Use explicit approved filters for numeric, exclusion or comparison constraints; vector text must be descriptive only.')
        if not fields or len(fields)>MAX_FIELDS or not 1<=limit<=20:
            raise ValueError('Vector search exceeds the approved field or result limits.')
        return cls(query,tuple(fields),limit)

    def rank(self, rows):
        if len(rows)>MAX_ROWS: raise ValueError('Vector search exceeds the bounded catalogue size.')
        query_vector=embed(self.query)
        query_terms=set(terms(self.query))
        results=[]
        for row in rows:
            raw=row.raw_data or {}
            # Do not use normalized_search or cached voice_summary, which can contain
            # unapproved columns. Ignore complex values rather than serialize them.
            values=[str(raw[k])[:MAX_FIELD_TEXT] for k in self.fields if isinstance(raw.get(k),(str,int,float)) and not isinstance(raw.get(k),bool)]
            document=' '.join(values)
            # Require all descriptive terms or their declared aliases. Character
            # vectors rank candidates; they never authorize approximate identities.
            if not query_terms.issubset(set(terms(document))): continue
            score=cosine(query_vector,embed(document))
            if score>0: results.append((round(score,6),row))
        results.sort(key=lambda item:(-item[0],str(item[1].id)))
        return results

    def verify(self, ranked, result, dataset):
        """Deterministic evidence reflection before data is sent to the provider."""
        if result.get('dataset_id')!=str(dataset.id) or result.get('dataset_version')!=dataset.version:
            raise ValueError('Catalogue evidence version mismatch.')
        records=result.get('records')
        expected=ranked[:self.limit]
        if (not isinstance(records,list) or len(records)!=len(expected) or
                result.get('total_matches')!=len(ranked) or result.get('returned_matches')!=len(expected)):
            raise ValueError('Catalogue evidence count mismatch.')
        for (score,row),record in zip(expected,records):
            allowed={k:v for k,v in (row.raw_data or {}).items() if k in self.fields}
            if (row.dataset_id!=dataset.id or record.get('record_id')!=row.record_identifier or
                    record.get('raw_attributes')!=allowed or record.get('relevance_score')!=score):
                raise ValueError('Catalogue evidence mismatch.')
