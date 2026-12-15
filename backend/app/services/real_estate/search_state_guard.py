
"""Phase 10: protect authoritative requirements for list searches."""

import re
from typing import Any, Dict, Optional


def build_authoritative_list_arguments(
    requirements: Any,
    arguments: Dict[str, Any],
    utterance: str,
) -> Optional[Dict[str, Any]]:

    low = str(utterance or "").strip().lower()

    budget_reset_requested = bool(
        re.search(
            r"\b(?:"
            r"(?:without|no|don['\u2019]?t\s+have|remove|clear|drop|ignore)\s+(?:any\s+)?budget(?:\s+(?:limits?|restrictions?|caps?|constraints?))?|"
            r"budget\s+(?:doesn['\u2019]?t|does\s+not)\s+matter|"
            r"any\s+budget"
            r")\b",
            low,
        )
    )

    reset_requested = bool(
        re.search(
            r"\b(?:"
            r"(?:don['\u2019]?t|do\s+not)\s+"
            r"(?:apply|use|make|keep)\s+(?:any\s+)?filters?|"
            r"(?:clear|remove|reset|drop)\s+all\s+"
            r"(?:search\s+)?(?:filters|restrictions)|"
            r"without\s+(?:any\s+)?(?:filters|restrictions)|"
            r"no\s+(?:search\s+)?filters"
            r")\b",
            low,
        )
    )

    list_requested = bool(
        re.search(
            r"\b(?:show|list|display|see)\s+"
            r"(?:me\s+)?all\s+"
            r"(?:(?:available|matching|the|of)\s+)*"
            r"(?:residential\s+|commercial\s+|industrial\s+)?"
            r"(?:properties|apartments?|villas?|plots?|"
            r"offices?|warehouses?|listings?|"
            r"results?|options?|them|those)\b",
            low,
        )
    )

    if not reset_requested and not list_requested:
        return None

    req = requirements

    if not (
        req.preferred_city
        or req.preferred_location
        or req.property_type
        or req.property_category
        or reset_requested
    ):
        return None

    result = dict(arguments)

    controlled = {
        "city",
        "location_query",
        "property_category",
        "property_type",
        "configuration_type",
        "allowed_bhks",
        "min_budget",
        "max_budget",
        "min_carpet_area",
        "max_carpet_area",
        "property_status",
        "furnishing",
        "required_amenities",
        "nearby_facilities",
        "exclude_project_ids",
        "project_name",
    }

    for key in controlled:
        result.pop(key, None)

    no_pref = set(req.no_preference_fields or [])

    def add(key, value, field):
        if field not in no_pref and value not in (
            None, "", [], {}
        ):
            result[key] = value

    add("city", req.preferred_city, "preferred_city")

    add(
        "location_query",
        req.preferred_location,
        "preferred_location",
    )

    add(
        "property_category",
        req.property_category,
        "property_category",
    )

    add(
        "property_type",
        req.property_type,
        "property_type",
    )

    if req.allowed_bhks:
        add(
            "allowed_bhks",
            list(req.allowed_bhks),
            "configuration_type",
        )
    else:
        add(
            "configuration_type",
            req.configuration_type,
            "configuration_type",
        )

    if not budget_reset_requested:
        add(
            "max_budget",
            float(req.budget_max)
            if req.budget_max is not None else None,
            "budget_max",
        )

        add(
            "min_budget",
            float(req.budget_min)
            if req.budget_min is not None else None,
            "budget_min",
        )

    add(
        "min_carpet_area",
        req.min_area_sqft,
        "min_area_sqft",
    )

    add(
        "max_carpet_area",
        req.max_area_sqft,
        "max_area_sqft",
    )

    add(
        "property_status",
        req.property_status,
        "property_status",
    )

    add(
        "furnishing",
        req.furnishing,
        "furnishing",
    )

    add(
        "required_amenities",
        list(req.desired_amenities),
        "desired_amenities",
    )

    add(
        "nearby_facilities",
        list(req.desired_nearby_facilities),
        "desired_nearby_facilities",
    )

    result["show_all"] = True

    return result
