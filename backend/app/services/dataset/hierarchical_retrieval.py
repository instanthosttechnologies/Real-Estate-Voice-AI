"""Bounded parent/child catalogue drill-down, not general document GraphRAG."""
import re
from collections import Counter
from sqlalchemy import select
from app.models import DynamicDataset, DynamicDatasetRecord
from app.services.dataset.read_plan import _catalogue, _review
from app.services.dataset.retrieval import _is_public_actual_project, _evaluate_filter_condition
from app.services.dataset.relationship_graph import RELATIONS


def _value(value):
    return isinstance(value, str) and 0 < len(value) <= 160 and value == value.strip() and value.isprintable()


def browse(db, company, levels, path, filters, limit):
    from app.api.v1.company_search_memory import _filters
    identity = _catalogue(db, company)
    ds = db.get(DynamicDataset, identity[0], populate_existing=True)
    if ds.domain_name.strip().casefold().replace(' ', '') not in ('realestate', 'properties'):
        raise ValueError('Real estate catalogue required.')
    if (not isinstance(levels, list) or not 1 <= len(levels) <= 3 or
        any(not isinstance(x, str) or x not in identity[2] or re.sub(r'[^a-z]', '', x.casefold()) not in RELATIONS for x in levels) or
        len(set(levels)) != len(levels) or not isinstance(path, list) or len(path) > len(levels) or
        any(not _value(x) for x in path) or type(limit) is not int or not 1 <= limit <= 10):
        raise ValueError('Invalid approved hierarchy or path.')
    if not isinstance(filters, dict): raise ValueError('Invalid filters.')
    if filters: _filters(filters, identity[2])

    def snapshot():
        if _catalogue(db, company) != identity: raise ValueError('Catalogue changed.')
        rows = db.scalars(select(DynamicDatasetRecord).where(DynamicDatasetRecord.dataset_id == identity[0],
            DynamicDatasetRecord.sheet_name == identity[4]).limit(5001).execution_options(populate_existing=True)).all()
        if len(rows) > 5000: raise ValueError('Catalogue exceeds bound.')
        public = [r for r in rows if _is_public_actual_project(r.raw_data or {})]
        keys = Counter(str(r.record_identifier).strip().casefold() for r in public)
        result = {}
        for r in public:
            attrs = r.raw_data or {}
            if not all(_evaluate_filter_condition(attrs.get(k), v) for k, v in filters.items()): continue
            if any(attrs.get(k) != v for k, v in zip(levels, path)): continue
            ident = r.record_identifier
            if not isinstance(ident, str) or not ident or ident != ident.strip() or not ident.isprintable() or len(ident) > 255 or keys[ident.casefold()] != 1:
                raise ValueError('Ambiguous catalogue record.')
            result[ident] = {k: v for k, v in attrs.items() if k in identity[2]}
        return result

    records = snapshot()
    result = {'levels': levels, 'path': path, 'total_matches': len(records), 'booking_confirmed': False}
    if len(path) < len(levels):
        field = levels[len(path)]
        groups = Counter(row[field] for row in records.values() if _value(row.get(field)))
        if len(groups) > 100: raise ValueError('Too many categories; refine filters.')
        result.update(next_field=field, groups=[{'value': k, 'count': groups[k]} for k in sorted(groups)],
                      unclassified_count=len(records)-sum(groups.values()), records=[])
    else:
        leaves = [{'record_id': k, 'raw_attributes': records[k]} for k in sorted(records)[:limit]]
        _review(db, identity, leaves)
        result.update(next_field=None, groups=[], unclassified_count=0, records=leaves)
    if snapshot() != records or _catalogue(db, company) != identity: raise ValueError('Hierarchy evidence changed.')
    result['guidance'] = 'Counts cover the exact approved path and filters, not availability or eligibility. Only returned leaf records may be described.'
    return result


def approved_options(db, company):
    """Discover only approved filter and hierarchy field names, never private schema."""
    from app.api.v1.company_search_memory import FIELDS
    identity = _catalogue(db, company)
    ds = db.get(DynamicDataset, identity[0], populate_existing=True)
    if ds is None or ds.domain_name.strip().casefold().replace(' ', '') not in ('realestate', 'properties'):
        raise ValueError('Real estate catalogue required.')
    def fields(allowed):
        return [f for f in identity[2] if _value(f) and re.sub(r'[^a-z]', '', f.casefold()) in allowed]
    result = {'hierarchy_fields': fields(RELATIONS), 'filter_fields': fields(FIELDS)}
    if any(len(v) > 64 or len(v) != len(set(v)) for v in result.values()):
        raise ValueError('Invalid approved fields.')
    if _catalogue(db, company) != identity:
        raise ValueError('Catalogue changed.')
    return result
