
import copy
import re


FILTER_ARGUMENTS = {
    "preferred_city": ("city",),
    "preferred_location": ("location_query",),
    "property_category": ("property_category",),
    "property_type": ("property_type",),
    "configuration_type": (
        "configuration_type",
        "allowed_bhks",
    ),
    "budget_min": ("min_budget",),
    "budget_max": ("max_budget",),
    "min_area_sqft": ("min_carpet_area",),
    "max_area_sqft": ("max_carpet_area",),
    "property_status": ("property_status",),
    "furnishing": ("furnishing",),
    "desired_amenities": ("required_amenities",),
    "desired_nearby_facilities": ("nearby_facilities",),
}


def is_readonly_customer_question(text):
    low = str(text or "").strip().lower()

    low = re.sub(
        r"^\s*(?:(?:okay|ok|actually|now|please|well)[,\s]+)*",
        "",
        low,
    )

    if re.search(
        r"\b(?:repeat|say\s+that\s+again|didn'?t\s+get\s+your\s+voice|couldn'?t\s+hear\s+you|"
        r"what\s+did\s+you\s+just\s+say|original\s+budget|initial\s+(?:budget|preference)|"
        r"current\s+search\s+preferences|what\s+happens\s+during\s+a\s+site\s+visit|"
        r"receive\s+a\s+reminder|visit\s+slots\s+are\s+available|nearby\s+hospitals)\b",
        low,
    ):
        return True

    if re.search(
        r"\b(?:i\s+(?:only\s+)?(?:want|need|prefer|require)|"
        r"looking\s+for|must\s+have|mandatory|"
        r"forget|remove|reset|clear|"
        r"increase\s+my|decrease\s+my|change\s+my|"
        r"don't\s+apply|do\s+not\s+apply)\b",
        low,
    ):
        return False

    if re.search(
        r"^(?:which|what|how|is|are|does|do|has|have|tell\s+me)\b",
        low,
    ) and re.search(
        r"\b(?:fully[\s-]+furnished|"
        r"semi[\s-]+furnished|unfurnished|"
        r"ready[\s-]+to[\s-]+move|"
        r"under[\s-]+construction|"
        r"price\s+per|square\s+feet|sqft|"
        r"cheapest|largest|most\s+expensive|"
        r"swimming\s+pool|gym|clubhouse|"
        r"negotiable|advantages|disadvantages|"
        r"original\s+requirement|initial\s+budget|"
        r"site\s+visit|what\s+happens|"
        r"nearby\s+hospitals?|nearby\s+schools?|public\s+transport)\b",
        low,
    ):
        return True

    if re.search(
        r"^(?:show|see|view|display|send|share)\b",
        low,
    ) and re.search(
        r"\b(?:pictures?|photos?|images?|pics?|"
        r"front\s+elevations?|interiors?|exteriors?)\b",
        low,
    ) and not re.search(
        r"\b(?:properties|apartments?|villas?)\s+with\b",
        low,
    ):
        return True

    if re.search(
        r"\b(?:which|what|how|is|are|does|do|has|have|tell\s+me|can\s+you|could\s+you)\b",
        low,
    ):
        from app.services.real_estate.semantic_nlu import analyze_customer_turn
        if analyze_customer_turn(text).is_readonly:
            return True

    return False


def protect_search_arguments(requirements, arguments):
    no_pref = set(requirements.no_preference_fields or [])

    for field, keys in FILTER_ARGUMENTS.items():
        if field in no_pref:
            for key in keys:
                arguments.pop(key, None)

    return arguments


def restore_cleared_requirements(current, previous, updated_fields=None):
    updated = set(updated_fields or [])
    for field in previous.no_preference_fields or []:
        if field in updated:
            continue
        if hasattr(previous, field):
            setattr(
                current,
                field,
                copy.deepcopy(getattr(previous, field)),
            )

        if field == "configuration_type":
            current.allowed_bhks = copy.deepcopy(
                previous.allowed_bhks
            )

    current.no_preference_fields = [
        f for f in dict.fromkeys(
            list(previous.no_preference_fields or [])
            + list(current.no_preference_fields or [])
        )
        if f not in updated
    ]


def explicit_visit_query(text):
    raw = str(text or "").strip()

    pattern = (
        r"^\s*"
        r"(?:(?:okay|ok|please|now|actually)[,\s]+)*"
        r"(?:before\s+(?:making\s+a\s+decision|deciding)[,\s]+)?"
        r"(?:i\s+(?:would\s+like|want|wish|need)\s+to\s+|"
        r"i'd\s+like\s+to\s+|"
        r"can\s+i\s+|could\s+i\s+|"
        r"please\s+)?"
        r"(?:visit\s+|"
        r"(?:book|schedule|arrange)\s+"
        r"(?:a\s+)?(?:site\s+)?visit\s+(?:to|for|at)\s+)"
        r"(.+?)\s*[.?!]*$"
    )

    match = re.match(pattern, raw, re.IGNORECASE)

    if not match:
        return None

    query = match.group(1).strip(" ,.!?")

    query = re.split(
        r"\s+(?:tomorrow|today|day\s+after\s+tomorrow|"
        r"on\s+\d|at\s+\d)\b",
        query,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0].strip(" ,.!?")

    if not query or len(query) < 4:
        return None

    if re.search(
        r"\b(?:and|or|instead|rather|not|but)\b",
        query,
        re.IGNORECASE,
    ):
        return None

    if query.lower() in {
        "this property", "that property", "the property",
        "this apartment", "that apartment",
        "this villa", "that villa",
    }:
        return None

    return query


def verified_global_property(dataset, query):
    if not query:
        return None

    resolution = dataset.resolve_property_with_confidence(query)

    if resolution.get("status") != "resolved":
        return None

    if resolution.get("confidence", 0) != 1.0:
        return None

    project_id = resolution.get("project_id")

    if not project_id:
        return None

    detail = dataset.get_property_details(str(project_id))

    if not detail:
        return None

    if str(detail.get("verification_status") or "").lower() != "verified":
        return None

    if detail.get("publish_to_ai") is not True:
        return None

    return detail


def resolve_named_visit(dataset, text):
    direct = verified_global_property(
        dataset,
        explicit_visit_query(text),
    )
    if direct:
        return direct
    from app.services.real_estate.semantic_nlu import analyze_customer_turn
    sem = analyze_customer_turn(text, dataset=dataset)
    if sem.booking_intent == "visit_named" and sem.property_resolution.get("status") == "resolved":
        pid = sem.property_resolution.get("project_id")
        if pid:
            return verified_global_property(dataset, str(pid))
    return None
