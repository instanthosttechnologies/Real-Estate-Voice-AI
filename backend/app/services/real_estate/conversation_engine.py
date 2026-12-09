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
    # Check longest subtype keys first
    for key in sorted(INDUSTRIAL_SUBTYPES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", text_low):
            return "industrial", INDUSTRIAL_SUBTYPES[key]
    for key in sorted(COMMERCIAL_SUBTYPES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", text_low):
            return "commercial", COMMERCIAL_SUBTYPES[key]
    for key in sorted(RESIDENTIAL_SUBTYPES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", text_low):
            return "residential", RESIDENTIAL_SUBTYPES[key]

    if re.search(r"\bindustrial\b", text_low):
        return "industrial", None
    if re.search(r"\bcommercial\b", text_low):
        return "commercial", None
    if re.search(r"\bresidential\b", text_low):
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
    low = raw.lower()
    req = session_state.requirements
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
        if new_cat == "residential":
            req.desired_amenities = [
                a for a in req.desired_amenities
                if a not in INDUSTRIAL_ONLY_AMENITIES and a not in COMMERCIAL_ONLY_AMENITIES
            ]
        elif new_cat == "commercial":
            req.desired_amenities = [
                a for a in req.desired_amenities
                if a not in INDUSTRIAL_ONLY_AMENITIES
            ]
        req.asked_fields = [f for f in req.asked_fields if f in {"preferred_city", "budget_max"}]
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
            req.property_type = new_sub
            _mark_unique(result["updated_fields"], "property_type")
            if new_sub in PLOT_SUBTYPES:
                req.configuration_type = None

    # 2. City & Locality
    if re.search(r"\b(?:any location|any city|anywhere|flexible on location|no location preference)\b", low):
        req.preferred_city = None
        req.preferred_location = None
        _mark_unique(req.no_preference_fields, "preferred_city")
        _mark_unique(req.no_preference_fields, "preferred_location")
    else:
        for alias, canonical in CITY_ALIASES.items():
            if re.search(rf"\b{re.escape(alias)}\b", low):
                if req.preferred_city != canonical:
                    req.preferred_city = canonical
                    # Clear old locality if city changed
                    req.preferred_location = None
                    _mark_unique(result["updated_fields"], "preferred_city")
                break
        for loc in KNOWN_LOCALITIES:
            if re.search(rf"\b{re.escape(loc)}\b", low):
                formatted_loc = loc.title()
                req.preferred_location = formatted_loc
                _mark_unique(result["updated_fields"], "preferred_location")
                break

    # 3. BHK (only for non-plot residential)
    bhk_word_map = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5"}
    bhk_match = re.search(r"\b([1-5]|one|two|three|four|five)\s*[- ]?(?:bhk|bedrooms?)\b", low)
    if bhk_match:
        bhk_digit = bhk_word_map.get(bhk_match.group(1), bhk_match.group(1))
        if req.property_category in (None, "residential") and req.property_type not in PLOT_SUBTYPES:
            req.property_category = req.property_category or "residential"
            req.configuration_type = f"{bhk_digit} BHK"
            _mark_unique(result["updated_fields"], "configuration_type")

    # 4. Budget (explicit, relative "cheaper", or "any budget")
    if re.search(r"\b(?:any budget|no budget limit|flexible on budget|no preference on budget)\b", low):
        req.budget_min = None
        req.budget_max = None
        _mark_unique(req.no_preference_fields, "budget_max")
    else:
        parsed_budget = parse_numeric_budget(raw)
        if parsed_budget is not None and parsed_budget >= Decimal(100_000):
            req.budget_max = parsed_budget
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
        if re.search(r"\bready[\s-]+to[\s-]+move\b", low):
            req.property_status = "Ready to Move"
            _mark_unique(result["updated_fields"], "property_status")
        elif re.search(r"\bunder[\s-]+construction\b", low):
            req.property_status = "Under Construction"
            _mark_unique(result["updated_fields"], "property_status")

        if re.search(r"\bfully[\s-]+furnished\b", low):
            req.furnishing = "Fully furnished"
            _mark_unique(result["updated_fields"], "furnishing")
        elif re.search(r"\bsemi[\s-]+furnished\b", low):
            req.furnishing = "Semi-furnished"
            _mark_unique(result["updated_fields"], "furnishing")
        elif re.search(r"\bunfurnished\b", low):
            req.furnishing = "Unfurnished"
            _mark_unique(result["updated_fields"], "furnishing")

    # 7. Amenities add & remove
    remove_match = re.search(r"\b(?:remove|without|drop|no)\s+(?:the\s+)?(.+?)(?:\s+requirement|\s+amenity|$)", low)
    if remove_match:
        removed_seg = remove_match.group(1)
        for alias, canonical in AMENITY_ALIASES.items():
            if alias in removed_seg and canonical in req.desired_amenities:
                req.desired_amenities.remove(canonical)
                _mark_unique(result["updated_fields"], "desired_amenities")

    for alias in sorted(AMENITY_ALIASES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", low):
            canonical = AMENITY_ALIASES[alias]
            if remove_match and alias in remove_match.group(1):
                continue
            if canonical not in req.desired_amenities:
                req.desired_amenities.append(canonical)
                _mark_unique(result["updated_fields"], "desired_amenities")

    # 8. Skip / Flexible markers
    if re.search(r"\b(?:skip|skip this|no preference|i'm flexible|im flexible|anything works)\b", low):
        if req.asked_fields:
            last_asked = req.asked_fields[-1]
            _mark_unique(req.skipped_fields, last_asked)
            _mark_unique(req.no_preference_fields, last_asked)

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
