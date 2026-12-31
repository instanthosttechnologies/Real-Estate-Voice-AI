import re
from decimal import Decimal
from typing import Any, Dict, List, Optional

from app.services.real_estate.requirements import parse_numeric_budget

RESIDENTIAL_SUBTYPES = {
    "apartment": "Apartment",
    "apartments": "Apartment",
    "flat": "Apartment",
    "flats": "Apartment",
    "villa": "Villa",
    "villas": "Villa",
    "villa plot": "Villa Plots",
    "villa plots": "Villa Plots",
    "residential plot": "Residential Plots",
    "residential plots": "Residential Plots",
    "plot": "Residential Plots",
    "plots": "Residential Plots",
    "independent floor": "Independent Floors",
    "independent floors": "Independent Floors",
    "integrated township": "Integrated Township",
    "township": "Integrated Township",
    "serviced apartment": "Serviced Apartments",
    "serviced apartments": "Serviced Apartments",
}

COMMERCIAL_SUBTYPES = {
    "office space": "Office Building",
    "office building": "Office Building",
    "office": "Office Building",
    "offices": "Office Building",
    "business centre": "Business Centre",
    "business center": "Business Centre",
    "retail space": "High-Street Retail",
    "high-street retail": "High-Street Retail",
    "high street retail": "High-Street Retail",
    "retail mall": "Retail Mall",
    "mall": "Retail Mall",
    "retail": "Retail",
    "mixed-use commercial": "Mixed-use Commercial",
    "mixed use commercial": "Mixed-use Commercial",
}

INDUSTRIAL_SUBTYPES = {
    "warehouse": "Warehouse Park",
    "warehouses": "Warehouse Park",
    "warehouse park": "Warehouse Park",
    "logistics hub": "Logistics Hub",
    "logistics": "Logistics Hub",
    "manufacturing facility": "Industrial Sheds",
    "manufacturing": "Industrial Sheds",
    "factory": "Industrial Sheds",
    "industrial shed": "Industrial Sheds",
    "industrial sheds": "Industrial Sheds",
    "shed": "Industrial Sheds",
    "sheds": "Industrial Sheds",
    "industrial plot": "Industrial Plots",
    "industrial plots": "Industrial Plots",
    "industrial business hub": "Industrial Business Hub",
}

CITY_ALIASES = {
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
    "blr": "Bengaluru",
    "chennai": "Chennai",
    "madras": "Chennai",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "new delhi": "New Delhi",
    "delhi": "New Delhi",
    "ncr": "New Delhi",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
    "pune": "Pune",
    "coimbatore": "Coimbatore",
    "gurgaon": "Gurugram",
    "gurugram": "Gurugram",
    "noida": "Noida",
    "kolkata": "Kolkata",
    "ahmedabad": "Ahmedabad",
}

KNOWN_LOCALITIES = (
    "whitefield",
    "sarjapur road",
    "sarjapur",
    "koramangala",
    "indiranagar",
    "electronic city",
    "yelahanka",
    "hebbal",
    "marathahalli",
    "bellandur",
    "hsr layout",
    "omr",
    "adyar",
    "anna nagar",
    "velachery",
    "guindy",
    "ambattur",
    "gachibowli",
    "hitec city",
    "madhapur",
    "banjara hills",
    "jubilee hills",
    "kondapur",
    "bandra",
    "andheri",
    "powai",
    "worli",
    "lower parel",
    "thane",
    "hinjewadi",
    "wakad",
    "baner",
    "kharadi",
    "viman nagar",
    "rs puram",
    "peelamedu",
    "race course",
    "saket",
    "vasant kunj",
    "dwarka",
    "connaught place",
    "rohini",
)

AMENITY_ALIASES = {
    "swimming pool": "Swimming Pool",
    "pool": "Swimming Pool",
    "gym": "Gym",
    "fitness": "Gym",
    "clubhouse": "Clubhouse",
    "jogging track": "Jogging Track",
    "yoga studio": "Yoga Studio",
    "yoga": "Yoga Studio",
    "landscaped garden": "Landscaped Garden",
    "garden": "Landscaped Garden",
    "children play area": "Children Play Area",
    "children's play area": "Children Play Area",
    "play area": "Children Play Area",
    "covered parking": "Covered Parking",
    "parking": "Covered Parking",
    "cctv security": "CCTV Security",
    "cctv": "CCTV Security",
    "co-working lounge": "Co-working Lounge",
    "coworking lounge": "Co-working Lounge",
    "co-working": "Co-working Lounge",
    "conference hall": "Conference Hall",
    "fire safety": "Fire Safety",
    "power backup": "Power Backup",
    "food court": "Food Court",
    "truck parking": "Truck Parking",
    "loading dock": "Loading Dock",
    "loading facilities": "Loading Dock",
    "green buffer": "Green Buffer",
}

RESIDENTIAL_ONLY_AMENITIES = {
    "Swimming Pool",
    "Gym",
    "Clubhouse",
    "Jogging Track",
    "Yoga Studio",
    "Children Play Area",
}

INDUSTRIAL_ONLY_AMENITIES = {
    "Truck Parking",
    "Loading Dock",
    "Green Buffer",
}

COMMERCIAL_ONLY_AMENITIES = {
    "Food Court",
}

PLOT_SUBTYPES = {"Residential Plots", "Villa Plots", "Industrial Plots"}


def _mark_unique(items: List[str], value: str) -> None:
    if value and value not in items:
        items.append(value)


def _infer_category_and_subtype(text_low: str) -> tuple[Optional[str], Optional[str]]:
    # Strip negated/replaced subtype phrases ("instead of an apartment", "not a villa", "rather than plots")
    cleaned_low = re.sub(
        r"\b(?:instead\s+of|rather\s+than|not)\s+(?:a|an|the)?\s*[a-z\s]+?(?=(?:,|;|\.|and|but|budget|for|with|near|in|$))",
        " ",
        text_low,
    )
    # Strip nearby-facility mentions so "residential ... with shopping mall nearby" never triggers Retail Mall
    cleaned_low = re.sub(
        r"\b(?:near(?:by)?|close\s+to)\s+(?:a|an|the)?\s*(?:shopping\s+malls?|malls?|schools?|hospitals?|colleges?|metro\s+stations?|railway\s+stations?|bus\s+stands?|supermarkets?|pharmacies|police\s+stations?|airports?)\b",
        " ",
        cleaned_low,
    )
    cleaned_low = re.sub(
        r"\bwith\s+(?:a\s+)?(?:shopping\s+malls?|malls?)\s+(?:nearby|near\s+by)\b",
        " ",
        cleaned_low,
    )
    # Check longest subtype keys first
    for key in sorted(INDUSTRIAL_SUBTYPES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", cleaned_low):
            return "industrial", INDUSTRIAL_SUBTYPES[key]
    for key in sorted(COMMERCIAL_SUBTYPES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", cleaned_low):
            return "commercial", COMMERCIAL_SUBTYPES[key]
    for key in sorted(RESIDENTIAL_SUBTYPES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", cleaned_low):
            return "residential", RESIDENTIAL_SUBTYPES[key]

    if re.search(r"\bindustrial\b", cleaned_low):
        return "industrial", None
    if re.search(r"\bcommercial\b", cleaned_low):
        return "commercial", None
    if re.search(r"\bresidential\b", cleaned_low):
        return "residential", None
    return None, None


def extract_multi_attribute_requirements(
    text: str,
    session_state: Any,
    booking_confirmation: Any = None,
) -> Dict[str, Any]:
    """Extract category, subtype, city, locality, BHK, budget, area, status, furnishing,
    and amenities from a customer utterance and update session_state.requirements in place."""
    raw = str(text or "").strip()
    if any("\u0900" <= ch <= "\u097F" for ch in raw):
        from app.services.real_estate.utterance import normalize_property_terms

        low = normalize_property_terms(raw).lower()
    else:
        low = raw.lower()
    req = session_state.requirements
    before_dump = req.model_dump() if hasattr(req, "model_dump") else {}
    result: Dict[str, Any] = {
        "category_switched": False,
        "immediate_search_requested": bool(
            re.search(
                r"\b(?:show all|show me the options|just show me|show options|show properties|find properties|search now|list everything)\b",
                low,
            )
        ),
        "updated_fields": [],
    }
    if not low:
        return result


    # PHASE10_CONTEXT_GUARD
    # A factual question about existing results is not
    # automatically a persistent search requirement.

    has_existing_context = (
        getattr(session_state, "selected_property", None)
        is not None
        or getattr(session_state, "last_search_criteria", None)
        is not None
    )

    explicit_requirement_change = bool(
        re.search(
            r"\b(?:i\s+(?:only\s+)?(?:want|need|prefer|require)|"
            r"looking\s+for|must\s+have|mandatory|"
            r"show\s+(?:me\s+)?|find\s+|search\s+for|"
            r"forget|remove|clear|reset|instead\s+of|"
            r"change\s+my|increase\s+my|decrease\s+my)\b",
            low,
        )
    )

    informational_question = bool(
        re.search(
            r"^\s*(?:which|what|how|is|are|does|do|has|have)\b",
            low,
        )
        and re.search(
            r"\b(?:ready[\s-]+to[\s-]+move|"
            r"under[\s-]+construction|"
            r"fully[\s-]+furnished|semi[\s-]+furnished|"
            r"unfurnished|furnishing|swimming\s+pool|"
            r"gym|clubhouse|parking|amenities|"
            r"cheapest|most\s+expensive|largest|"
            r"price\s+per|square\s+feet|sqft|"
            r"negotiable|hospital|school)\b",
            low,
        )
    )

    if (
        has_existing_context
        and informational_question
        and not explicit_requirement_change
    ):
        return result


    # PHASE10_FINAL_READONLY_GUARD
    from app.services.real_estate.phase10_final_guard import (
        is_readonly_customer_question,
    )

    if (
        (
            getattr(session_state, "selected_property", None) is not None
            or getattr(session_state, "last_search_criteria", None) is not None
        )
        and is_readonly_customer_question(raw)
    ):
        return result

    # 1. Category & subtype inference + category switch handling
    new_cat, new_sub = _infer_category_and_subtype(low)
    prev_cat = req.property_category
    if new_cat and prev_cat and new_cat != prev_cat:
        result["category_switched"] = True
        req.property_category = new_cat
        req.property_type = new_sub
        # Clear category-incompatible attributes
        if new_cat in {"commercial", "industrial"}:
            req.configuration_type = None
            req.desired_amenities = [
                a for a in req.desired_amenities
                if a not in RESIDENTIAL_ONLY_AMENITIES
            ]
            if new_cat == "industrial":
                req.desired_nearby_facilities = [
                    f for f in getattr(req, "desired_nearby_facilities", [])
                    if f not in {"School", "College"}
                ]
        if new_cat == "residential":
            req.desired_amenities = [
                a for a in req.desired_amenities
                if a not in INDUSTRIAL_ONLY_AMENITIES and a not in COMMERCIAL_ONLY_AMENITIES
            ]
            req.desired_nearby_facilities = [
                f for f in getattr(req, "desired_nearby_facilities", [])
                if f not in {"Industrial Transport Facility"}
            ]
        elif new_cat == "commercial":
            req.desired_amenities = [
                a for a in req.desired_amenities
                if a not in INDUSTRIAL_ONLY_AMENITIES
            ]
        req.asked_fields = [f for f in req.asked_fields if f in {"preferred_city", "budget_max"}]
        req.budget_min = None
        req.budget_max = None
        session_state.selected_property = None
        session_state.explicitly_selected_property_id = None
        if (
            booking_confirmation is not None
            and getattr(booking_confirmation, "state", "IDLE") not in {"CONFIRMED", "COMMITTING"}
        ):
            booking_confirmation.clear()
        _mark_unique(result["updated_fields"], "property_category")
    else:
        if new_cat and not req.property_category:
            req.property_category = new_cat
            _mark_unique(result["updated_fields"], "property_category")
        if new_sub:
            if req.property_type != new_sub:
                req.property_type = new_sub
                # Switching subtype (e.g. apartment -> villa or plot) clears stale BHK from prior subtype
                req.configuration_type = None
                req.allowed_bhks = []
                _mark_unique(result["updated_fields"], "property_type")
            if new_sub in PLOT_SUBTYPES:
                req.configuration_type = None
                req.allowed_bhks = []
        elif re.search(
            r"\b(?:any\s+(?:(?:residential|commercial|industrial)\s+)?propert(?:y|ies)|all\s+(?:(?:residential|commercial|industrial)\s+)?propert(?:y|ies)|all\s+types|propert(?:y|ies)\s+instead\s+of\s+(?:villas?|apartments?|plots?)|"
            r"show\s+(?:me\s+)?(?:all\s+)?available\s+properties|other\s+properties\s+instead)\b",
            low,
        ):
            if req.property_type is not None or req.configuration_type is not None or req.allowed_bhks:
                req.property_type = None
                req.configuration_type = None
                req.allowed_bhks = []
                _mark_unique(result["updated_fields"], "property_type")

    # 2. City & Locality
    if re.search(r"\b(?:any location|any city|anywhere|flexible on location|no location preference)\b", low):
        req.preferred_city = None
        req.preferred_location = None
        _mark_unique(req.no_preference_fields, "preferred_city")
        _mark_unique(req.no_preference_fields, "preferred_location")
    else:
        city_scan_low = re.sub(
            r"\b(?:instead\s+of|rather\s+than|not)\s+[a-z\s]+?(?=(?:,|;|\.|and|but|$))",
            " ",
            low,
        )
        matched_city_or_loc = False
        for alias, canonical in CITY_ALIASES.items():
            if re.search(rf"\b{re.escape(alias)}\b", city_scan_low):
                matched_city_or_loc = True
                if req.preferred_city != canonical:
                    req.preferred_city = canonical
                    # Clear old locality if city changed
                    req.preferred_location = None
                    _mark_unique(result["updated_fields"], "preferred_city")
                break
        for loc in KNOWN_LOCALITIES:
            if re.search(rf"\b{re.escape(loc)}\b", city_scan_low):
                matched_city_or_loc = True
                formatted_loc = loc.title()
                req.preferred_location = formatted_loc
                _mark_unique(result["updated_fields"], "preferred_location")
                break
        if not matched_city_or_loc:
            unk_city = re.search(r"\bin\s+([a-z][a-z\s]{2,25}\s+city)\b", city_scan_low)
            if unk_city:
                req.preferred_location = unk_city.group(1).strip().title()
                _mark_unique(result["updated_fields"], "preferred_location")

    # 3. BHK (only for non-plot residential)
    bhk_word_map = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5"}
    if re.search(
        r"\b(?:any|no|clear|remove|forget|drop|without|reset|ignore)\b[^.?!]{0,30}\b(?:bhk|bedrooms?|bedroom\s+configuration)\b|"
        r"\bflexible\s+on\s+bhk\b",
        low,
    ):
        if req.configuration_type is not None or req.allowed_bhks:
            req.configuration_type = None
            req.allowed_bhks = []
            _mark_unique(result["updated_fields"], "configuration_type")
        _mark_unique(req.no_preference_fields, "configuration_type")
        req.requirement_strength["configuration_type"] = "removed"
    else:
        multi_bhk_match = re.search(
            r"\b([1-5]|one|two|three|four|five)\s*(?:or|/|to)\s*([1-5]|one|two|three|four|five)\s*[- ]?(?:bhk|bedrooms?)\b",
            low,
        )
        if multi_bhk_match:
            b1 = int(bhk_word_map.get(multi_bhk_match.group(1), multi_bhk_match.group(1)))
            b2 = int(bhk_word_map.get(multi_bhk_match.group(2), multi_bhk_match.group(2)))
            if req.property_category in (None, "residential") and req.property_type not in PLOT_SUBTYPES:
                req.property_category = req.property_category or "residential"
                req.allowed_bhks = sorted({b1, b2})
                req.configuration_type = None
                _mark_unique(result["updated_fields"], "configuration_type")
        else:
            bhk_match = re.search(r"\b(\d+|one|two|three|four|five)\s*[- ]?(?:bhk|bedrooms?)\b", low)
            if bhk_match:
                bhk_digit = bhk_word_map.get(bhk_match.group(1), bhk_match.group(1))
                if req.property_category in (None, "residential") and req.property_type not in PLOT_SUBTYPES:
                    req.property_category = req.property_category or "residential"
                    req.configuration_type = f"{bhk_digit} BHK"
                    req.allowed_bhks = []
                    _mark_unique(result["updated_fields"], "configuration_type")

    # 4. Budget (explicit positive bounds vs compositional removal/flexibility)
    budget_probe = re.sub(r"\bcore\b", "crore", raw, flags=re.IGNORECASE)
    parsed_budget = parse_numeric_budget(budget_probe)
    has_positive_bound_cue = bool(
        parsed_budget is not None
        or re.search(
            r"\b(?:no\s+more\s+than|not\s+(?:above|more\s+than|over)|at\s+(?:most|least)|between\s+.*\band\b|"
            r"(?:under|below|within|up\s+to)\s+(?:rs|inr|₹|\d|one|two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred))\b",
            low,
        )
    )
    has_budget_removal_cue = bool(
        not has_positive_bound_cue
        and re.search(
            r"\b(?:without|remove|clear|forget|drop|reset|ignore|skip|no|any|flexible\s+on|"
            r"(?:don'?t|do\s+not)\s+(?:have|apply|restrict|use))\b[^.?!]{0,45}\b(?:budget|price)\b|"
            r"\b(?:budget|price)\b[^.?!]{0,30}\b(?:not\s+important|flexible|no\s+longer|doesn'?t\s+matter|is\s+fine)\b",
            low,
        )
    )
    if has_budget_removal_cue:
        if req.budget_min is not None:
            _mark_unique(result["updated_fields"], "budget_min")
        if req.budget_max is not None:
            _mark_unique(result["updated_fields"], "budget_max")
        req.budget_min = None
        req.budget_max = None
        _mark_unique(req.no_preference_fields, "budget_min")
        _mark_unique(req.no_preference_fields, "budget_max")
        req.requirement_strength["budget_max"] = "removed"
    else:
        if parsed_budget is not None and parsed_budget >= Decimal(100_000):
            req.budget_max = parsed_budget
            req.requirement_strength["budget_max"] = "mandatory"
            _mark_unique(result["updated_fields"], "budget_max")
        elif re.search(r"\b(?:cheaper|lower budget|less expensive|more affordable)\b", low):
            if req.budget_max is not None:
                req.budget_max = (req.budget_max * Decimal("0.85")).quantize(Decimal("100000"))
                _mark_unique(result["updated_fields"], "budget_max")
            elif getattr(session_state, "last_search_all_matches", None):
                prices = [
                    float(p.get("Indicative_Price_INR") or p.get("price") or 0)
                    for p in session_state.last_search_all_matches
                    if p.get("Indicative_Price_INR") or p.get("price")
                ]
                if prices:
                    max_seen = max(prices)
                    min_seen = min(prices)
                    if max_seen > min_seen:
                        req.budget_max = Decimal(int((min_seen + max_seen) / 2))
                        _mark_unique(result["updated_fields"], "budget_max")

    # 5. Area (sq ft)
    area_match = re.search(r"([\d,]+)\s*(?:sq\.?\s*ft|square\s*feet|sqft|sft)\b", low)
    if area_match:
        try:
            area_val = int(area_match.group(1).replace(",", ""))
            if area_val > 0:
                req.min_area_sqft = area_val
                _mark_unique(result["updated_fields"], "min_area_sqft")
        except ValueError:
            pass

    # 6. Property status & Furnishing (skip when customer asks a general knowledge / definitional question)
    is_general_knowledge_question = bool(
        re.search(
            r"^\s*(?:what\s+is\s+the\s+difference\s+between|what\s+is|explain|define|tell\s+me\s+about\s+the\s+difference)\b",
            low,
        )
        and not re.search(r"\b(?:show|find|search|need|want|looking\s+for|budget|bhk|book)\b|\b(?:under|below)\s+(?:\d|rs|inr|₹)", low)
    )
    if not is_general_knowledge_question:
        if re.search(
            r"\b(?:any|no|clear|remove|forget|drop|without|reset|ignore)\b[^.?!]{0,30}\b(?:construction\s+status|possession\s+status|property\s+status|status)\b",
            low,
        ):
            if req.property_status is not None:
                req.property_status = None
                _mark_unique(result["updated_fields"], "property_status")
            _mark_unique(req.no_preference_fields, "property_status")
            req.requirement_strength["property_status"] = "removed"
        elif re.search(r"\bready[\s-]+to[\s-]+move\b", low):
            req.property_status = "Ready to Move"
            _mark_unique(result["updated_fields"], "property_status")
        elif re.search(r"\bunder[\s-]+construction\b", low):
            req.property_status = "Under Construction"
            _mark_unique(result["updated_fields"], "property_status")

        if re.search(
            r"\b(?:any|no|clear|remove|forget|drop|without|reset|ignore|flexible\s+on)\b[^.?!]{0,30}\bfurnish(?:ing|ed)?\b",
            low,
        ):
            if req.furnishing is not None:
                req.furnishing = None
                _mark_unique(result["updated_fields"], "furnishing")
            _mark_unique(req.no_preference_fields, "furnishing")
            req.requirement_strength["furnishing"] = "removed"
        elif re.search(r"\bfully[\s-]+furnished\b", low):
            req.furnishing = "Fully furnished"
            _mark_unique(result["updated_fields"], "furnishing")
        elif re.search(r"\bsemi[\s-]+furnished\b", low):
            req.furnishing = "Semi-furnished"
            _mark_unique(result["updated_fields"], "furnishing")
        elif re.search(r"\bunfurnished\b", low):
            req.furnishing = "Unfurnished"
            _mark_unique(result["updated_fields"], "furnishing")
        elif re.search(r"\bfurnished\b", low):
            req.furnishing = "Furnished"
            _mark_unique(result["updated_fields"], "furnishing")

    # 7. Amenities add, remove & exclude (supports both SVO "remove pool" and Hindi SOV "pool remove")
    remove_match = re.search(r"\b(?:remove|without|drop|no|exclude)\s+(?:the\s+)?(.+?)(?:\s+requirement|\s+amenity|$)", low)
    if not remove_match:
        remove_match = re.search(r"(?:^|[\s,])(swimming\s+pool|gym|clubhouse|parking|garden|security)\s+(?:remove|drop|hatana|hatao)\b", low)
    if remove_match:
        removed_seg = remove_match.group(1)
        is_excl = "exclude" in low
        for alias, canonical in AMENITY_ALIASES.items():
            if alias in removed_seg:
                if canonical in req.desired_amenities:
                    req.desired_amenities.remove(canonical)
                    _mark_unique(result["updated_fields"], "desired_amenities")
                if is_excl and canonical not in req.excluded_amenities:
                    req.excluded_amenities.append(canonical)
                    req.requirement_strength["excluded_amenities"] = "exclude"

    for alias in sorted(AMENITY_ALIASES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", low):
            canonical = AMENITY_ALIASES[alias]
            if remove_match and alias in remove_match.group(1):
                continue
            if canonical not in req.desired_amenities:
                req.desired_amenities.append(canonical)
                _mark_unique(result["updated_fields"], "desired_amenities")

    # 7b. Budget removal / "any budget" support
    if re.search(r"\b(?:no\s+budget(?:\s+limit|\s+constraint)?|any\s+budget|remove\s+budget|budget\s+is\s+flexible)\b", low):
        if req.budget_max is not None or req.budget_min is not None:
            req.budget_max = None
            req.budget_min = None
            _mark_unique(result["updated_fields"], "budget_max")
        _mark_unique(req.no_preference_fields, "budget_max")

    # 7c. Nearby public facility preferences (distinguish search preferences from selected-property/general questions)
    NEARBY_FACILITY_ALIASES = {
        "schools": "School",
        "school": "School",
        "hospitals": "Hospital",
        "hospital": "Hospital",
        "colleges": "College",
        "college": "College",
        "bus stand": "Bus Stand",
        "bus stop": "Bus Stand",
        "railway station": "Railway Station",
        "train station": "Railway Station",
        "police station": "Police Station",
        "metro station": "Metro Station",
        "metro": "Metro Station",
        "shopping mall": "Shopping Mall",
        "mall": "Shopping Mall",
        "airport": "Airport",
        "pharmacy": "Pharmacy",
        "medical shop": "Pharmacy",
        "supermarket": "Supermarket",
        "grocery": "Supermarket",
        "business centre": "Business Centre",
        "business center": "Business Centre",
        "industrial transport facility": "Industrial Transport Facility",
        "industrial transport": "Industrial Transport Facility",
    }
    nf_remove_match = re.search(
        r"\b(?:forget|remove|without|no|don't\s+need|do\s+not\s+need|skip)\s+(?:my\s+)?([a-z\s]+?)(?:\s+preference|\s+requirement|\s+nearby|\s+needed|$)",
        low,
    )
    if nf_remove_match and req.desired_nearby_facilities:
        rem_seg = nf_remove_match.group(1)
        for alias, canonical_nf in NEARBY_FACILITY_ALIASES.items():
            if alias in rem_seg and canonical_nf in req.desired_nearby_facilities:
                req.desired_nearby_facilities.remove(canonical_nf)
                _mark_unique(result["updated_fields"], "desired_nearby_facilities")

    has_explicit_search_intent = bool(
        re.search(r"\b(?:need|want|prefer|looking\s+for|show\s+me|find|search|filter|with\s+a?\s*)\b", low)
        and not re.search(r"\b(?:first|second|third|this|that)\s+property\b", low)
    )
    is_selected_or_list_question = bool(
        re.search(
            r"\b(?:which\s+of\s+these|does\s+(?:this|that|the\s+(?:first|second|third))|closest\s+to|"
            r"what\s+(?:are|is)\s+the\s+nearby|what\s+about\s+nearby|is\s+there\s+(?:any|a)\b[^?]*\bnearby|"
            r"which\s+[a-z\s]+\s+is\s+near\b|how\s+far\s+is|any\s+nearby\s+facilities|difference\s+between)\b",
            low,
        )
        or (getattr(session_state, "selected_property", None) is not None and not has_explicit_search_intent)
    )
    is_prefer_nearby = bool(re.search(r"\b(?:preferabl(?:y|e)|nice\s+to\s+have|if\s+possible|ideally|optionally)\b", low))
    is_must_nearby = bool(re.search(r"\b(?:must|mandatory|required|essential)\b", low))
    keep_other_req = bool(re.search(r"\bkeep\s+(?:my\s+)?other\s+(?:requirements|preferences|filters)\b", low))

    if not is_selected_or_list_question:
        has_nearby_cue = bool(
            re.search(
                r"\b(?:near|nearby|close\s+to|around|with\s+.*\s+nearby|need|want|looking\s+for|prefer)\b",
                low,
            )
        )
        added_nf_this_turn = False
        if has_nearby_cue:
            for alias in sorted(NEARBY_FACILITY_ALIASES, key=len, reverse=True):
                if re.search(rf"\b{re.escape(alias)}\b", low):
                    canonical_nf = NEARBY_FACILITY_ALIASES[alias]
                    if nf_remove_match and alias in nf_remove_match.group(1):
                        continue
                    added_nf_this_turn = True
                    if canonical_nf not in req.desired_nearby_facilities:
                        req.desired_nearby_facilities.append(canonical_nf)
                        _mark_unique(result["updated_fields"], "desired_nearby_facilities")
                    if is_prefer_nearby and not is_must_nearby:
                        if canonical_nf not in req.optional_nearby_facilities:
                            req.optional_nearby_facilities.append(canonical_nf)
                        req.requirement_strength["desired_nearby_facilities"] = "prefer"
                    else:
                        if canonical_nf in req.optional_nearby_facilities:
                            req.optional_nearby_facilities.remove(canonical_nf)
                        req.requirement_strength["desired_nearby_facilities"] = "mandatory"

        # An optional ("preferably") nearby preference should not silently block a new city/category pivot
        if (
            not added_nf_this_turn
            and not keep_other_req
            and req.requirement_strength.get("desired_nearby_facilities") == "prefer"
            and any(f in result["updated_fields"] for f in ("preferred_city", "property_category", "property_type"))
            and req.desired_nearby_facilities
        ):
            req.desired_nearby_facilities = []
            _mark_unique(result["updated_fields"], "desired_nearby_facilities")


    # PHASE10_EXPLICIT_FILTER_RESET
    # Keep the requested city/category/type, but clear
    # additional restrictions when explicitly requested.

    reset_optional_filters = bool(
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

    if reset_optional_filters:
        optional_fields = {
            "preferred_location": None,
            "configuration_type": None,
            "allowed_bhks": [],
            "budget_min": None,
            "budget_max": None,
            "min_area_sqft": None,
            "max_area_sqft": None,
            "property_status": None,
            "furnishing": None,
            "desired_amenities": [],
            "desired_nearby_facilities": [],
            "purchase_timeline": None,
            "is_budget_scale_ambiguous": False,
            "ambiguous_budget_value": None,
            "clarification_prompt": None,
        }

        for field, value in optional_fields.items():
            if getattr(req, field) != value:
                setattr(req, field, value)
                _mark_unique(result["updated_fields"], field)

        for field in (
            "preferred_location",
            "configuration_type",
            "budget_min",
            "budget_max",
            "min_area_sqft",
            "max_area_sqft",
            "property_status",
            "furnishing",
            "desired_amenities",
            "desired_nearby_facilities",
            "purchase_timeline",
        ):
            _mark_unique(req.no_preference_fields, field)

        record_snapshot = getattr(session_state, "record_requirement_snapshot", None)
        if callable(record_snapshot):
            record_snapshot(
                turn_id=f"turn_{getattr(session_state, 'criteria_revision', 0) + 1}",
                evidence=raw,
                before_dump=before_dump,
                after_dump=req.model_dump() if hasattr(req, "model_dump") else {},
            )
        result["immediate_search_requested"] = True
        return result

    # A new explicit value supersedes an older no-preference
    # marker for that same requirement.
    for field in result["updated_fields"]:
        value = getattr(req, field, None)

        if field == "configuration_type":
            value = value or req.allowed_bhks

        if value not in (None, [], ""):
            if field in req.no_preference_fields:
                req.no_preference_fields.remove(field)

    # 8. Skip / Flexible markers
    if re.search(r"\b(?:skip|skip this|no preference|i'm flexible|im flexible|anything works)\b", low):
        if req.asked_fields:
            last_asked = req.asked_fields[-1]
            _mark_unique(req.skipped_fields, last_asked)
            _mark_unique(req.no_preference_fields, last_asked)

    if result["updated_fields"]:
        record_snapshot = getattr(session_state, "record_requirement_snapshot", None)
        if callable(record_snapshot):
            record_snapshot(
                turn_id=f"turn_{getattr(session_state, 'criteria_revision', 0) + 1}",
                evidence=raw,
                before_dump=before_dump,
                after_dump=req.model_dump() if hasattr(req, "model_dump") else {},
            )

    return result


def select_next_question(
    session_state: Any,
    immediate_search_requested: bool = False,
) -> Optional[Dict[str, str]]:
    """Dynamically select the single next relevant question for the active category/subtype,
    never repeating answered/asked/skipped fields and never asking irrelevant questions."""
    if immediate_search_requested:
        return None

    req = session_state.requirements
    skip_or_done = set(req.asked_fields) | set(req.skipped_fields) | set(req.no_preference_fields)
    cat = (req.property_category or "").lower().strip()

    if not cat:
        if "property_category" in skip_or_done:
            return None
        return {
            "field": "property_category",
            "question": "Are you looking for residential, commercial, or industrial property?",
        }

    if cat == "residential":
        if not req.preferred_city and "preferred_city" not in skip_or_done:
            return {"field": "preferred_city", "question": "Which city are you interested in?"}
        if not req.property_type and "property_type" not in skip_or_done:
            return {"field": "property_type", "question": "Would you prefer an apartment, villa, or residential plot?"}
        if (
            req.property_type not in PLOT_SUBTYPES
            and not req.configuration_type
            and "configuration_type" not in skip_or_done
        ):
            return {"field": "configuration_type", "question": "What BHK configuration would suit you?"}
        if req.budget_max is None and "budget_max" not in skip_or_done:
            return {"field": "budget_max", "question": "What is your approximate budget?"}
        return None

    if cat == "commercial":
        if not req.property_type and "property_type" not in skip_or_done:
            return {
                "field": "property_type",
                "question": "Are you looking for office space, retail space, or another commercial property?",
            }
        if not req.preferred_city and "preferred_city" not in skip_or_done:
            return {"field": "preferred_city", "question": "Which city or business location do you prefer?"}
        if req.min_area_sqft is None and "min_area_sqft" not in skip_or_done:
            return {"field": "min_area_sqft", "question": "How much floor area do you require?"}
        if req.budget_max is None and "budget_max" not in skip_or_done:
            return {"field": "budget_max", "question": "What is your approximate budget?"}
        return None

    if cat == "industrial":
        if not req.property_type and "property_type" not in skip_or_done:
            return {
                "field": "property_type",
                "question": "Are you looking for a warehouse, industrial shed, or industrial plot?",
            }
        if not req.preferred_city and "preferred_city" not in skip_or_done:
            return {"field": "preferred_city", "question": "Which city or industrial area do you prefer?"}
        if req.min_area_sqft is None and "min_area_sqft" not in skip_or_done:
            return {"field": "min_area_sqft", "question": "Approximately how much space do you require?"}
        if not req.desired_amenities and "desired_amenities" not in skip_or_done:
            return {
                "field": "desired_amenities",
                "question": "Do you need truck parking, a loading dock, or power backup?",
            }
        return None

    return None


def is_repeat_response_request(text: str) -> bool:
    """Return True when the customer asks the assistant to repeat its previous answer."""
    low = re.sub(r"\s+", " ", (text or "").lower().strip())
    if not low:
        return False
    return bool(
        re.search(
            r"\b(?:"
            r"repeat\s+(?:that|this|again|your\s+(?:last|previous)\s+(?:answer|response|reply|message))|"
            r"say\s+that\s+again|"
            r"could\s+you\s+repeat|"
            r"can\s+you\s+repeat|"
            r"please\s+repeat|"
            r"pardon\s*(?:me)?|"
            r"come\s+again|"
            r"didn['\u2019]?t\s+(?:hear|catch)\s+(?:that|you)"
            r")\b",
            low,
        )
    )
