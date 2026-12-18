import logging
import math
import re
import uuid
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Set, Tuple
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.dataset import DynamicDataset, DynamicDatasetRecord
from app.services.dataset.manager import get_active_dataset, build_domain_neutral_voice_summary

logger = logging.getLogger("dataset_retrieval")

# Location synonyms mapping for Indian real estate markets (Legacy compatibility)
LOCATION_SYNONYMS: Dict[str, List[str]] = {
    "gurugram": ["gurgaon", "gurugram", "gurgram", "golf course road", "sohna", "sohna road"],
    "bengaluru": ["bangalore", "bengaluru", "whitefield", "electronic city", "sarjapur"],
    "mumbai": ["mumbai", "bombay", "thane", "navi mumbai", "worli", "bandra", "andheri"],
    "chennai": ["chennai", "madras", "omr", "ecr", "porur"],
    "noida": ["noida", "greater noida", "yamuna expressway"],
    "pune": ["pune", "poona", "hinjewadi", "kharadi", "wakad"],
    "delhi": ["delhi", "new delhi", "south delhi", "dwarka"],
    "hyderabad": ["hyderabad", "cyberabad", "gachibowli", "hitec city"],
    "kolkata": ["kolkata", "calcutta", "new town", "rajarhat"],
    "kochi": ["kochi", "cochin", "marine drive"],
}

STOP_WORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "by", "from", "up", "about", "into", "through", "after",
    "is", "are", "was", "were", "be", "been", "being", "have", "has", "had",
    "do", "does", "did", "tell", "me", "show", "what", "which", "who", "whom",
    "where", "when", "why", "how", "can", "could", "would", "should", "looking",
    "want", "need", "give", "some", "any", "please", "help", "item", "items",
    "there", "their"
}


def _tokenize_text(text: str) -> List[str]:
    """Extracts non-stopword content tokens from search input."""
    if not text:
        return []
    raw = [w.lower() for w in re.findall(r"\b[A-Za-z0-9\-\_]{2,}\b", text)]
    filtered = [w for w in raw if w not in STOP_WORDS]
    return filtered if filtered else raw


def _is_public_actual_project(attributes: Dict[str, Any]) -> bool:
    """Honor workbook publication flags whenever a result carries verification metadata."""
    row = attributes or {}
    record_type = str(row.get("Record_Type") or "").strip().lower()
    if record_type in {"portfolio_summary", "duplicate_alias"}:
        return False
    if record_type == "actual_project" or "Verification_Status" in row or "Publish_To_AI" in row:
        verification = str(row.get("Verification_Status") or "").strip().lower()
        publish = row.get("Publish_To_AI")
        return verification == "verified" and publish in (True, "true", 1)
    return True


def _parse_numeric_value(val: Any) -> Optional[float]:
    """
    Safely parses float/int from strings, currency symbols, commas, and scientific notations.
    Handles multipliers (k, m, lakh, cr) gracefully.
    """
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        num = float(val)
        return num if math.isfinite(num) else None
    # Require a complete numeric value: never interpret a project ID,
    # model name, ISO date, or number embedded in descriptive text as a price.
    clean = re.sub(r"[\s,]", "", str(val).strip()).lower()
    match = re.fullmatch(
        r"(?:inr|usd|eur|gbp|rs\.?|[₹$€£])?"
        r"([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?)"
        r"(crores?|cr|lakhs?|lacs?|k|m)?", clean,
    )
    if not match:
        return None
    suffix = match.group(2) or ""
    factor = (10_000_000 if suffix.startswith("crore") or suffix == "cr"
              else 100_000 if suffix.startswith(("lac", "lakh"))
              else 1_000 if suffix == "k"
              else 1_000_000 if suffix == "m" else 1)
    try:
        num = float(match.group(1)) * factor
        return num if math.isfinite(num) else None
    except (ValueError, OverflowError):
        return None


def _parse_date_value(val: Any) -> Optional[datetime]:
    """Parses date or datetime from ISO or standard date formats."""
    if val is None:
        return None
    if isinstance(val, datetime):
        return val
    if isinstance(val, date):
        return datetime.combine(val, datetime.min.time())
    s = str(val).strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%d-%m-%Y", "%m/%d/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    return None


def _evaluate_filter_condition(cell_val: Any, condition: Any) -> bool:
    """
    Evaluates whether a row's cell value satisfies a filter condition.
    Supports:
    - Direct scalar values (equality, substring)
    - Sets / Lists (in)
    - Operator dicts: {'==', '!=', 'contains', '>', '<', '>=', '<=', 'between', 'in'}
    """
    if condition is None:
        return True

    if cell_val is None:
        # Missing values cannot satisfy an unrelated comparison or a range.
        return (isinstance(condition, dict) and bool(condition)
                and all(str(op).strip().lower() in ("==", "eq", "is")
                        and target in (None, "", "null")
                        for op, target in condition.items()))

    # Normalize string operators like '<= 2000000', '>= 50000', etc.
    if isinstance(condition, str):
        cond_str = condition.strip()
        m = re.match(r"^(<=|>=|<|>|!=|==)\s*([0-9\.\,]+.*)$", cond_str)
        if m:
            op_sym, rest = m.groups()
            condition = {op_sym: rest.strip()}

    # 1. Operator dictionary
    if isinstance(condition, dict):
        if not condition:
            return False
        for op, target in condition.items():
            op_norm = str(op).strip().lower()

            if op_norm in ("==", "eq", "is"):
                cell_num = _parse_numeric_value(cell_val)
                target_num = _parse_numeric_value(target)
                if cell_num is not None and target_num is not None:
                    if cell_num != target_num:
                        return False
                else:
                    if str(cell_val).strip().lower() != str(target).strip().lower():
                        return False

            elif op_norm in ("!=", "ne", "is_not"):
                cell_num = _parse_numeric_value(cell_val)
                target_num = _parse_numeric_value(target)
                if cell_num is not None and target_num is not None:
                    if cell_num == target_num:
                        return False
                else:
                    if str(cell_val).strip().lower() == str(target).strip().lower():
                        return False

            elif op_norm in ("contains", "like"):
                if str(target).strip().lower() not in str(cell_val).strip().lower():
                    return False

            elif op_norm in (">=", "gte", "<=", "lte", ">", "gt", "<", "lt"):
                cell_num = _parse_numeric_value(cell_val)
                target_num = _parse_numeric_value(target)
                if cell_num is not None and target_num is not None:
                    if op_norm in (">=", "gte") and not (cell_num >= target_num):
                        return False
                    elif op_norm in ("<=", "lte") and not (cell_num <= target_num):
                        return False
                    elif op_norm in (">", "gt") and not (cell_num > target_num):
                        return False
                    elif op_norm in ("<", "lt") and not (cell_num < target_num):
                        return False
                else:
                    cell_date = _parse_date_value(cell_val)
                    target_date = _parse_date_value(target)
                    if cell_date and target_date:
                        if op_norm in (">=", "gte") and not (cell_date >= target_date):
                            return False
                        elif op_norm in ("<=", "lte") and not (cell_date <= target_date):
                            return False
                        elif op_norm in (">", "gt") and not (cell_date > target_date):
                            return False
                        elif op_norm in ("<", "lt") and not (cell_date < target_date):
                            return False
                    else:
                        return False

            elif op_norm in ("between", "range"):
                if not isinstance(target, (list, tuple)) or len(target) != 2:
                    return False
                if isinstance(target, (list, tuple)) and len(target) == 2:
                    low_num = _parse_numeric_value(target[0])
                    high_num = _parse_numeric_value(target[1])
                    cell_num = _parse_numeric_value(cell_val)
                    if cell_num is not None and low_num is not None and high_num is not None:
                        if not (low_num <= cell_num <= high_num):
                            return False
                    else:
                        low_date = _parse_date_value(target[0])
                        high_date = _parse_date_value(target[1])
                        cell_date = _parse_date_value(cell_val)
                        if cell_date and low_date and high_date:
                            if not (low_date <= cell_date <= high_date):
                                return False
                        else:
                            return False

            elif op_norm in ("in", "any_of"):
                if not isinstance(target, (list, tuple, set)):
                    return False
                target_strs = [str(t).strip().lower() for t in target]
                if str(cell_val).strip().lower() not in target_strs:
                    return False
            else:
                # Unsupported operators must never silently broaden results.
                return False
        return True

    # 2. List or set (in)
    if isinstance(condition, (list, tuple, set)):
        target_strs = [str(t).strip().lower() for t in condition]
        return str(cell_val).strip().lower() in target_strs

    # 3. Scalar primitive
    cell_num = _parse_numeric_value(cell_val)
    target_num = _parse_numeric_value(condition)
    if cell_num is not None and target_num is not None:
        # If numbers match, consider equal
        return cell_num == target_num

    cell_str = str(cell_val).strip().lower()
    target_str = str(condition).strip().lower()
    return bool(cell_str and target_str) and target_str in cell_str


def _score_universal_record(
    raw_data: Dict[str, Any],
    query_tokens: List[str],
    approved_fields: List[str],
    display_identifier: Optional[str] = None,
) -> float:
    """Computes search relevance score strictly across approved fields."""
    if not query_tokens:
        return 1.0

    score = 0.0
    matched_tokens = 0

    for token in query_tokens:
        token_clean = token.lower()
        token_found = False

        # Match on display identifier gets high priority
        if display_identifier and display_identifier in raw_data:
            id_val = str(raw_data.get(display_identifier, "")).lower()
            if token_clean in id_val:
                score += 15.0
                token_found = True

        # Match on other approved fields
        for field in approved_fields:
            if field == display_identifier:
                continue
            val_str = str(raw_data.get(field, "")).lower()
            field_name_clean = field.replace("_", " ").lower()
            if token_clean in val_str or token_clean in field_name_clean:
                score += 5.0
                token_found = True

        if token_found:
            matched_tokens += 1

    if matched_tokens == 0:
        return 0.0

    coverage = matched_tokens / len(query_tokens)
    return round(score * (1.0 + coverage), 2)


def query_universal_dataset(
    db: Session,
    query_text: Optional[str] = None,
    filters: Optional[Dict[str, Any]] = None,
    sort_by: Optional[str] = None,
    sort_order: str = "asc",
    limit: int = 4,
    intent: str = "search",
    aggregate_field: Optional[str] = None,
    aggregate_op: Optional[str] = None,
    record_identifiers: Optional[List[str]] = None,
    conversation_context: Optional[Dict[str, Any]] = None,
    company_id: Optional[uuid.UUID] = None,
    dataset_id: Optional[uuid.UUID] = None,
    *,
    allow_inactive_preview: bool = False,
    retrieval_mode: str = "keyword",
) -> Dict[str, Any]:
    """
    Universal, domain-independent query engine for any structured business dataset.
    
    SECURITY & DATA INTEGRITY GUARANTEES:
    - Strictly confines access to authorized company_id.
    - Fails if dataset is pending approval.
    - Validates all requested filters, sorts, and aggregations against the Admin-approved field whitelist.
    - Strictly prevents data leakage by filtering raw_attributes to approved_fields.
    - Safe parameterized querying; never generates or executes raw SQL from LLM input.
    """
    # 1. Resolve Target Dataset
    target_dataset: Optional[DynamicDataset] = None
    if dataset_id:
        target_dataset = db.execute(
            select(DynamicDataset).where(DynamicDataset.id == dataset_id)
        ).scalar_one_or_none()
        if target_dataset and target_dataset.company_id != company_id:
            raise ValueError("Access denied: Dataset does not belong to authorized company tenant.")
    else:
        target_dataset = get_active_dataset(db, company_id=company_id)

    if not target_dataset:
        return {
            "found": False,
            "message": "No active dataset is currently registered for this company.",
            "total_matches": 0,
            "records": [],
            "voice_grounding": "I can't find matching property information right now. Could you try a different location or property type?",
        }

    if retrieval_mode in {"vector", "semantic", "hybrid"} and not dataset_id:
        active_ids = db.scalars(select(DynamicDataset.id).where(
            DynamicDataset.company_id == company_id, DynamicDataset.is_active.is_(True),
            DynamicDataset.status == "active").limit(2)).all()
        if active_ids != [target_dataset.id]:
            raise ValueError("Vector search requires a unique published catalogue.")

    # 2. Schema Approval & Lifecycle Check
    if target_dataset.status == "pending_approval":
        raise ValueError(
            f"Dataset '{target_dataset.name}' is pending administrator schema approval and cannot be queried."
        )

    # Customer reads must use the currently published version; only the
    # authorized admin preview may inspect an approved draft.
    if not target_dataset.is_active or target_dataset.status != "active":
        if not (allow_inactive_preview and target_dataset.status == "approved"):
            raise ValueError("Dataset is not currently active for customer queries.")

    # Legacy real estate fallback mode
    is_legacy = (
        target_dataset.approved_fields is None
        and target_dataset.company_id is None
    )

    if not is_legacy and not target_dataset.approved_fields:
        raise ValueError(
            f"Dataset '{target_dataset.name}' has no approved fields. Schema approval is required."
        )

    # 3. Build Approved Fields Map (Strict Whitelist)
    approved_fields: List[str] = target_dataset.approved_fields or []
    field_labels: Dict[str, str] = target_dataset.field_labels or {}
    display_id: Optional[str] = target_dataset.display_identifier
    domain: str = target_dataset.domain_name or "properties"

    approved_map = {f.lower(): f for f in approved_fields}

    # Refuse unsupported operations instead of silently returning a search.
    if intent not in {"search", "count", "aggregate", "compare", "details"}:
        raise ValueError("Unsupported query intent.")
    if sort_order.lower() not in {"asc", "desc"}:
        raise ValueError("Unsupported sort order.")
    if aggregate_op is not None and aggregate_op.lower() not in {"count", "min", "max", "avg", "sum"}:
        raise ValueError("Unsupported aggregation operation.")
    if aggregate_op and aggregate_op.lower() != "count" and not aggregate_field:
        raise ValueError("Numeric aggregation requires an approved field.")
    if intent == "aggregate" and not aggregate_op:
        raise ValueError("Aggregation requires an operation.")

    # 4. Strict Whitelist Enforcement on Requested Inputs
    canonical_filters: Dict[str, Any] = {}
    if filters:
        for k, v in filters.items():
            k_lower = k.strip().lower()
            if not is_legacy:
                if k_lower not in approved_map:
                    raise ValueError(
                        f"Field '{k}' is not permitted. Only approved fields may be queried: {approved_fields}"
                    )
                canonical_filters[approved_map[k_lower]] = v
            else:
                canonical_filters[k] = v

    canonical_sort_by: Optional[str] = None
    if sort_by:
        s_lower = sort_by.strip().lower()
        if not is_legacy:
            if s_lower not in approved_map:
                raise ValueError(
                    f"Sort field '{sort_by}' is not in approved fields: {approved_fields}"
                )
            canonical_sort_by = approved_map[s_lower]
        else:
            canonical_sort_by = sort_by

    canonical_agg_field: Optional[str] = None
    if aggregate_field:
        a_lower = aggregate_field.strip().lower()
        if not is_legacy:
            if a_lower not in approved_map:
                raise ValueError(
                    f"Aggregate field '{aggregate_field}' is not in approved fields: {approved_fields}"
                )
            canonical_agg_field = approved_map[a_lower]
        else:
            canonical_agg_field = aggregate_field

    # Opt-in descriptive vector retrieval. Structured filters remain authoritative.
    from app.services.dataset.vector_retrieval import VectorReadPlan, MAX_ROWS
    vector_plan = None
    if retrieval_mode not in {"keyword", "vector", "semantic", "hybrid"}:
        raise ValueError("Unsupported retrieval mode.")
    if retrieval_mode in {"vector", "semantic", "hybrid"}:
        if is_legacy or allow_inactive_preview:
            raise ValueError("Vector mode requires an explicitly approved published catalogue.")
        vector_plan = VectorReadPlan.create(query=query_text, fields=approved_fields, limit=limit,
            intent=intent, sort_by=sort_by, aggregate_op=aggregate_op, aggregate_field=aggregate_field,
            record_identifiers=record_identifiers, conversation_context=conversation_context)

    # 5. Fetch Records for Primary Sheet
    records_query = select(DynamicDatasetRecord).where(
        DynamicDatasetRecord.dataset_id == target_dataset.id,
        DynamicDatasetRecord.sheet_name == target_dataset.primary_sheet,
    )
    if vector_plan:
        records_query = records_query.limit(MAX_ROWS + 1)
    raw_records = db.execute(records_query).scalars().all()
    if vector_plan and len(raw_records) > MAX_ROWS:
        raise ValueError("Vector search exceeds the bounded catalogue size.")

    if not raw_records:
        return {
            "found": False,
            "dataset_id": str(target_dataset.id),
            "dataset_name": target_dataset.name,
            "dataset_version": target_dataset.version,
            "total_matches": 0,
            "records": [],
            "voice_grounding": "I can't find matching property information right now. Could you try a different location or property type?",
        }

    # 6. Apply Conversation Context (Follow-up handling) & exclude non-saleable summary/alias records
    candidate_records = [
        r for r in raw_records
        if str((r.raw_data or {}).get("Record_Type") or "").strip().lower() not in ("portfolio_summary", "duplicate_alias")
        and _is_public_actual_project(r.raw_data or {})
    ]
    has_context_selection = False
    if not record_identifiers and conversation_context and conversation_context.get("selected_record_id"):
        ctx_id = str(conversation_context["selected_record_id"]).strip().lower()
        ctx_matches = [
            r for r in candidate_records if str(r.record_identifier).strip().lower() == ctx_id
        ]
        if len(ctx_matches) != 1:
            return {
                "found": False, "total_matches": 0, "records": [],
                "requires_clarification": True,
                "voice_grounding": "I cannot uniquely identify the previously selected item in the active dataset. Which item do you mean?",
            }
        candidate_records = ctx_matches
        has_context_selection = True

    # 7. Apply Specific Record Identifiers
    if record_identifiers:
        norm_ids = {str(i).strip().lower() for i in record_identifiers}
        candidate_records = [
            r for r in candidate_records if str(r.record_identifier).strip().lower() in norm_ids
        ]
        if not norm_ids or "" in norm_ids or len(candidate_records) != len(norm_ids) or {
            str(r.record_identifier).strip().lower() for r in candidate_records
        } != norm_ids:
            return {
                "found": False, "total_matches": 0, "records": [],
                "requires_clarification": True,
                "voice_grounding": "I cannot uniquely identify every requested item in the active dataset. Please confirm the item names.",
            }

    # 8. Apply Dynamic Multi-Field Filtering
    filtered_records: List[DynamicDatasetRecord] = []
    for rec in candidate_records:
        row = rec.raw_data or {}
        matches = True
        for col_name, condition in canonical_filters.items():
            cell_val = row.get(col_name)
            if not _evaluate_filter_condition(cell_val, condition):
                matches = False
                break
        if matches:
            filtered_records.append(rec)

    # 9. Free-Text Keyword Scoring (if query_text provided)
    query_tokens = _tokenize_text(query_text or "")
    scored_records: List[Tuple[float, DynamicDatasetRecord]] = []

    for rec in filtered_records:
        score = _score_universal_record(
            rec.raw_data or {},
            query_tokens,
            approved_fields if not is_legacy else list(rec.raw_data.keys()),
            display_identifier=display_id,
        )
        if score > 0 or not query_tokens or has_context_selection or record_identifiers:
            # Explicit identities are authoritative; free text describes what to
            # ask about those records, not an implicit identity filter.
            final_score = max(score, 10.0 if has_context_selection else 0.0)
            scored_records.append((final_score, rec))

    if vector_plan:
        if retrieval_mode == "vector":
            scored_records = vector_plan.rank(filtered_records)
        else:
            from app.services.dataset.semantic_vectors import rank_semantic
            scored_records = rank_semantic(db, target_dataset, vector_plan, filtered_records, retrieval_mode)

    # 10. Sorting
    if canonical_sort_by:
        reverse_order = (sort_order.lower() == "desc")

        def _sort_key(item: Tuple[float, DynamicDatasetRecord]):
            val = (item[1].raw_data or {}).get(canonical_sort_by)
            num = _parse_numeric_value(val)
            if num is not None:
                return (0, num)
            d = _parse_date_value(val)
            if d is not None:
                return (1, d.timestamp())
            return (2, str(val).lower() if val is not None else "")

        scored_records.sort(key=_sort_key, reverse=reverse_order)
    else:
        # Default: sort by relevance score descending
        scored_records.sort(key=lambda x: x[0], reverse=True)

    total_matches_count = len(scored_records)
    if intent == "compare" and record_identifiers and (
        total_matches_count != len(norm_ids) or limit < total_matches_count or total_matches_count < 2
    ):
        return {
            "found": False, "total_matches": 0, "records": [],
            "requires_clarification": True,
            "voice_grounding": "I cannot compare every requested item with these constraints. Please confirm which items to compare.",
        }

    # 11. Handle Aggregations & Counting Intent
    agg_result: Optional[Dict[str, Any]] = None
    if intent in ("count", "aggregate") or aggregate_op:
        op = (aggregate_op or "count").lower()
        if op == "count":
            agg_result = {"operation": "count", "value": total_matches_count}
            voice_summary = f"I found {total_matches_count} matching {domain} records."
            return {
                "found": total_matches_count > 0,
                "dataset_name": target_dataset.name,
                "dataset_version": target_dataset.version,
                "domain_name": domain,
                "total_matches": total_matches_count,
                "aggregation": agg_result,
                "records": [],
                "voice_grounding": voice_summary,
            }

        elif op in ("min", "max", "avg", "sum") and canonical_agg_field:
            numeric_vals: List[float] = []
            for _, rec in scored_records:
                val = _parse_numeric_value((rec.raw_data or {}).get(canonical_agg_field))
                if val is not None:
                    numeric_vals.append(val)

            computed_val = None
            if numeric_vals:
                if op == "min":
                    computed_val = min(numeric_vals)
                elif op == "max":
                    computed_val = max(numeric_vals)
                elif op == "avg":
                    computed_val = round(sum(numeric_vals) / len(numeric_vals), 2)
                elif op == "sum":
                    computed_val = round(sum(numeric_vals), 2)

            agg_label = field_labels.get(canonical_agg_field, canonical_agg_field.replace("_", " "))
            agg_result = {
                "operation": op,
                "field": canonical_agg_field,
                "value": computed_val,
                "sample_count": len(numeric_vals),
            }

            if computed_val is not None:
                voice_summary = (
                    f"The {op} {agg_label} across {len(numeric_vals)} matching {domain} records is {computed_val}."
                )
            else:
                voice_summary = f"No numeric values were found for {agg_label} to compute {op}."

            return {
                "found": computed_val is not None,
                "dataset_id": str(target_dataset.id),
                "dataset_name": target_dataset.name,
                "dataset_version": target_dataset.version,
                "domain_name": domain,
                "total_matches": total_matches_count,
                "aggregation": agg_result,
                "records": [],
                "voice_grounding": voice_summary,
            }

    # 12. Handle Zero Matches
    if not scored_records:
        query_desc = f" matching '{query_text}'" if query_text else ""
        dataset_label = str(target_dataset.name or "").strip()
        domain_lower = str(target_dataset.domain_name or "").lower()
        if domain_lower in {"properties", "real estate", "realestate"} or dataset_label == "Master Sheet":
            no_match_voice = f"I could not find properties{query_desc}."
        elif domain_lower in {"vehicles", "vehicle inventory", "automobile", "automobile inventory"}:
            no_match_voice = f"I could not find Vehicle Inventory{query_desc}."
        elif dataset_label:
            no_match_voice = f"I could not find {dataset_label}{query_desc}."
        else:
            no_match_voice = f"I could not find properties{query_desc}."
        return {
            "found": False,
            "dataset_id": str(target_dataset.id),
            "dataset_name": target_dataset.name,
            "dataset_version": target_dataset.version,
            "domain_name": domain,
            "total_matches": 0,
            "records": [],
            "voice_grounding": no_match_voice,
        }

    # 13. Build Output Records (Strict Data Leakage Protection)
    top_matches = scored_records[:limit]
    output_records: List[Dict[str, Any]] = []
    spoken_lines: List[str] = []

    for score, rec in top_matches:
        raw = rec.raw_data or {}
        if not is_legacy and approved_fields:
            clean_attrs = {k: v for k, v in raw.items() if k in approved_fields}
        else:
            clean_attrs = raw

        # Render display label
        disp_val = clean_attrs.get(display_id) if display_id else None
        item_label = str(disp_val) if disp_val else rec.record_identifier

        voice_summary = (rec.voice_summary if is_legacy else
                         build_domain_neutral_voice_summary(clean_attrs, approved_fields,
                                                            field_labels, display_id, domain))
        output_records.append({
            "record_id": rec.record_identifier,
            "display_identifier": item_label,
            "relevance_score": score,
            "voice_summary": voice_summary,
            "raw_attributes": clean_attrs,
        })
        spoken_lines.append(voice_summary)

    # 14. Handle Comparison Intent
    if intent == "compare" and len(output_records) >= 2:
        comp_parts: List[str] = []
        for out_rec in output_records[:3]:
            ident = out_rec.get("display_identifier", out_rec["record_id"])
            attrs = out_rec["raw_attributes"]
            key_details = [
                f"{field_labels.get(k, k)}: {v}"
                for k, v in attrs.items()
                if k != display_id and v is not None
            ]
            comp_parts.append(f"{ident} ({', '.join(key_details[:3])})")
        voice_grounding = f"Comparing {len(output_records)} {domain}: " + "; ".join(comp_parts) + "."
    else:
        # Standard voice response (up to 2 concise items)
        voice_grounding = " ".join(spoken_lines[:2])
        if total_matches_count > len(top_matches):
            voice_grounding += " There are more options if you'd like to see them."

    result = {
        "found": True,
        "dataset_id": str(target_dataset.id),
        "dataset_name": target_dataset.name,
        "dataset_version": target_dataset.version,
        "domain_name": domain,
        "total_matches": total_matches_count,
        "returned_matches": len(output_records),
        "records": output_records,
        "voice_grounding": voice_grounding,
    }
    if vector_plan:
        vector_plan.verify(scored_records, result, target_dataset)
        # A publication/schema switch must not make the earlier evidence current.
        fresh = db.scalars(select(DynamicDataset).where(DynamicDataset.company_id == company_id,
            DynamicDataset.is_active.is_(True), DynamicDataset.status == "active").limit(2)
            .execution_options(populate_existing=True)).all()
        if (len(fresh) != 1 or str(fresh[0].id) != result["dataset_id"] or
                fresh[0].version != result["dataset_version"] or tuple(fresh[0].approved_fields or []) != vector_plan.fields):
            raise ValueError("Published catalogue changed; retry the search.")
    return result


def query_dynamic_dataset(
    db: Session,
    query_text: str,
    filters: Optional[Dict[str, Any]] = None,
    dataset_id: Optional[uuid.UUID] = None,
    limit: int = 4,
    company_id: Optional[uuid.UUID] = None,
) -> Dict[str, Any]:
    """
    Backward-compatible wrapper for real estate inquiries and legacy tests.
    Delegates seamlessly to the universal query engine.
    """
    return query_universal_dataset(
        db=db,
        query_text=query_text,
        filters=filters,
        dataset_id=dataset_id,
        limit=limit,
        company_id=company_id,
    )
