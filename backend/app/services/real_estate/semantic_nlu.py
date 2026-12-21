"""Phase 10.2 Universal Semantic Understanding Layer.

Decomposes natural customer utterances into structured intents, entity references,
requested attributes, image categories, nearby facility categories, preference recall,
and visit/reminder actions—without relying on brittle sentence-prefix stripping.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


FACILITY_CONCEPT_PATTERNS: List[tuple[str, str]] = [
    ("School", r"\b(?:schools?|primary\s+schools?|high\s+schools?|educational)\b"),
    ("College", r"\b(?:colleges?|universit(?:y|ies)|campus(?:es)?)\b"),
    ("Hospital", r"\b(?:hospitals?|medical\s+(?:cent(?:er|re)s?|facilit(?:y|ies))|clinics?|healthcare)\b"),
    ("Pharmacy", r"\b(?:pharmac(?:y|ies)|chemist|medical\s+store)\b"),
    ("Metro Station", r"\b(?:metro(?:\s+stations?)?|subway)\b"),
    ("Railway Station", r"\b(?:railway\s+stations?|train\s+stations?|rail\s+connectivity|trains?)\b"),
    ("Bus Stand", r"\b(?:bus\s+(?:stands?|stops?)|public\s+transport(?:ation)?|transit)\b"),
    ("Shopping Mall", r"\b(?:shopping\s+malls?|malls?|shopping\s+cent(?:er|re)s?)\b"),
    ("Supermarket", r"\b(?:supermarkets?|grocer(?:y|ies))\b"),
    ("Airport", r"\b(?:airports?|aviation)\b"),
    ("Police Station", r"\b(?:police\s+stations?)\b"),
    ("IT Park", r"\b(?:it\s+parks?|tech\s+parks?|business\s+parks?)\b"),
]

DETAIL_ATTRIBUTE_PATTERNS: List[tuple[str, str]] = [
    ("price", r"\b(?:price|pricing|cost|rate|budget|how\s+much)\b"),
    ("area", r"\b(?:area|square\s+fe?e?t|sq\.?\s*ft|sqft|size|dimensions?)\b"),
    ("bhk", r"\b(?:bhk|bedrooms?|configurations?|config)\b"),
    ("location", r"\b(?:location|address|where\s+is|locality|city|area\s+name|map)\b"),
    ("furnishing", r"\b(?:furnishing|furnished|unfurnished|semi[\s-]furnished|fully[\s-]furnished)\b"),
    ("status", r"\b(?:status|ready\s+to\s+move|under\s+construction|possession|completed?)\b"),
    ("amenities", r"\b(?:amenities|facilities|clubhouse|swimming\s+pool|gym|parking|jogging\s+track|security)\b"),
    ("availability", r"\b(?:availab(?:le|ility)|units?\s+left|how\s+many\s+units)\b"),
    ("advantages", r"\b(?:advantages?|pros|benefits?|strengths?)\b"),
    ("limitations", r"\b(?:limitations?|disadvantages?|cons|drawbacks?)\b"),
    ("offers", r"\b(?:offers?|discounts?|negotiat(?:e|ion|ing)?|deals?)\b"),
]


@dataclass
class SemanticTurnAnalysis:
    utterance: str
    intents: List[str] = field(default_factory=list)
    requested_actions: List[str] = field(default_factory=list)
    property_resolution: Dict[str, Any] = field(default_factory=dict)
    property_reference_type: Optional[str] = None  # named | ordinal | pronoun | multi_all | selected | none
    ordinal_index: Optional[int] = None
    requested_fields: List[str] = field(default_factory=list)
    requested_image_categories: List[str] = field(default_factory=list)
    canonical_image_filter: Optional[str] = None
    requested_facility_categories: List[str] = field(default_factory=list)
    historical_reference: Optional[str] = None  # initial | current
    repetition_intent: bool = False
    booking_intent: Optional[str] = None  # visit_named | visit_slots | visit_info | reminder_info | mutation
    comparison_scope: Optional[str] = None  # named_pair | top_matches | selected
    is_readonly: bool = False
    is_requirement_update: bool = False
    clarification_required: bool = False
    resolution_evidence: str = ""


def detect_requested_image_filter(text: str) -> tuple[List[str], Optional[str]]:
    """Detect image categories semantically without confusing amenity search filters."""
    low = re.sub(r"\s+", " ", (text or "").lower().strip())
    has_visual_cue = bool(
        re.search(
            r"\b(?:images?|pictures?|photos?|pics?|visuals?|look(?:s)?\s+like|how\s+.*\s+looks?|"
            r"show|see|view|display|share|send|pull\s+up|let\s+me\s+(?:have\s+a\s+)?look)\b",
            low,
        )
    )
    if not has_visual_cue:
        return [], None

    # Exclude pure search requests ("show me villas in Chennai", "show all matching properties")
    has_image_noun_or_spatial = bool(
        re.search(
            r"\b(?:images?|pictures?|photos?|pics?|visuals?|front\s+elevations?|elevations?|exteriors?|interiors?|"
            r"outside|inside|front\s+of\s+the\s+building|facade|amenities|facilities|clubhouse|swimming\s+pool|gym|jogging\s+track)\b",
            low,
        )
    )
    if not has_image_noun_or_spatial:
        return [], None

    # Avoid treating "inside the community/complex/project" as unit interior photos
    low_for_interior = re.sub(
        r"\binside\s+(?:the\s+)?(?:community|complex|project|campus|premises|township)\b",
        " ",
        low,
    )
    cats: List[str] = []
    if re.search(r"\b(?:front\s+elevations?|facade|front\s+of\s+(?:the\s+)?building)\b", low):
        cats.append("FRONT_ELEVATION")
    if re.search(r"\b(?:exteriors?|outside)\b", low):
        cats.append("EXTERIOR")
    if re.search(r"\b(?:interiors?|inside)\b", low_for_interior):
        cats.append("INTERIOR")
    if re.search(r"\b(?:amenities|facilities|clubhouse|swimming\s+pool|gym|jogging\s+track)\b", low):
        cats.append("AMENITIES")

    cset = set(cats)
    if cset == {"FRONT_ELEVATION"}:
        return cats, "FRONT_ELEVATION"
    if cset == {"EXTERIOR"}:
        return cats, "EXTERIOR"
    if cset == {"INTERIOR"}:
        return cats, "INTERIOR"
    if cset == {"EXTERIOR", "INTERIOR"}:
        return cats, "EXTERIOR_AND_INTERIOR"
    if cset == {"FRONT_ELEVATION", "INTERIOR"}:
        return cats, "FRONT_ELEVATION_AND_INTERIOR"
    if cset == {"FRONT_ELEVATION", "EXTERIOR"}:
        return cats, "FRONT_ELEVATION_AND_EXTERIOR"
    if cset == {"FRONT_ELEVATION", "AMENITIES"}:
        return cats, "FRONT_ELEVATION_AND_AMENITIES"
    if cset == {"EXTERIOR", "AMENITIES"}:
        return cats, "EXTERIOR_AND_AMENITIES"
    if cset == {"INTERIOR", "AMENITIES"}:
        return cats, "INTERIOR_AND_AMENITIES"
    if cset == {"AMENITIES"}:
        return cats, "AMENITIES"
    if cset == {"FRONT_ELEVATION", "EXTERIOR", "INTERIOR"}:
        return cats, "multi_category:front_elevation,exterior,interior"
    if len(cset) >= 2 and len(cset) < 4:
        norm_c = ["amenity" if c == "AMENITIES" else c.lower() for c in cats]
        return cats, "multi_category:" + ",".join(norm_c)
    if len(cset) == 4:
        return cats, "ALL_IMAGES_EXPLICIT"
    if re.search(r"\b(?:all\s+(?:the\s+)?(?:images?|pictures?|photos?|pics?)|images?|pictures?|photos?|pics?)\b", low):
        return ["ALL"], "ALL_IMAGES_EXPLICIT"
    return cats, None


def detect_requested_facilities(text: str) -> tuple[bool, List[str]]:
    """Detect nearby-facility / connectivity queries and extract canonical facility categories."""
    low = re.sub(r"\s+", " ", (text or "").lower().strip())
    has_nearby_cue = bool(
        re.search(
            r"\b(?:near(?:by)?|around|close\s+to|connectivity|how\s+(?:far|close)|distance|"
            r"access(?:ible)?|public\s+transport(?:ation)?|educational|medical)\b",
            low,
        )
    )
    cats: List[str] = []
    for canonical, pat in FACILITY_CONCEPT_PATTERNS:
        if re.search(pat, low):
            cats.append(canonical)
    is_nearby_q = has_nearby_cue or (
        bool(cats)
        and bool(re.search(r"\b(?:are\s+there|what|which|how|is\s+there|any|find)\b", low))
        and not re.search(r"\b(?:looking\s+for|want\s+a|need\s+a|prefer\s+a|within\s+\d)\b", low)
    )
    return is_nearby_q, cats


def detect_preference_recall(text: str) -> Optional[str]:
    """Detect initial/historical vs. current/active preference recall regardless of word order."""
    low = re.sub(r"\s+", " ", (text or "").lower().strip())
    has_question_or_memory = bool(
        re.search(r"\b(?:what|which|remind|tell\s+me|have\s+i|did\s+i|are\s+you|show)\b", low)
    )
    if not has_question_or_memory:
        return None

    has_pref_concept = bool(
        re.search(
            r"\b(?:preferences?|requirements?|filters?|restrictions?|criteria|search(?:ing)?|budget|city|looking\s+for)\b",
            low,
        )
    )
    if not has_pref_concept:
        return None

    has_past_cue = bool(
        re.search(
            r"\b(?:original(?:ly)?|initial(?:ly)?|first|started|when\s+we\s+started|earlier|previously|begin(?:ning)?|changed)\b",
            low,
        )
    )
    has_current_cue = bool(
        re.search(
            r"\b(?:current(?:ly)?|active|present(?:ly)?|right\s+now|now|latest|so\s+far|given\s+you)\b",
            low,
        )
    )
    if has_past_cue and not has_current_cue:
        return "initial"
    if has_current_cue:
        return "current"
    return None


def detect_visit_or_reminder_intent(text: str) -> Optional[str]:
    """Classify visit inquiry, slots inquiry, reminder inquiry, or named visit preparation."""
    low = re.sub(r"\s+", " ", (text or "").lower().strip())
    if re.search(r"\b(?:reminder|remind|notification|sms|email|whatsapp)\b", low):
        return "reminder_info"
    if re.search(r"\b(?:slots?|available\s+(?:times?|dates?)|timings?)\b", low) and re.search(r"\b(?:visit|tomorrow|today|appointment)\b", low):
        return "visit_slots"
    if re.search(r"\bwhat\s+happens\s+during\b.*\bvisit\b", low):
        return "visit_info"
    if re.search(r"\b(?:reschedule|cancel)\b.*\b(?:visit|appointment|booking)\b", low):
        return "mutation"
    if re.search(
        r"\b(?:visit|tour|see\s+.*\s+in\s+person|arrange\s+(?:a\s+)?visit|schedule\s+(?:a\s+)?visit|"
        r"book\s+(?:a\s+)?(?:site\s+)?visit|someone\s+show\s+me)\b",
        low,
    ):
        return "visit_named"
    return None


def analyze_customer_turn(
    utterance: str,
    session_state: Any = None,
    dataset: Any = None,
) -> SemanticTurnAnalysis:
    """Perform generalized semantic decomposition of a customer utterance."""
    raw = str(utterance or "").strip()
    low = re.sub(r"\s+", " ", raw.lower())
    analysis = SemanticTurnAnalysis(utterance=raw)

    if not low:
        return analysis

    # 1. Explicit requirement-update / filter-reset detection
    req_update = bool(
        re.search(
            r"\b(?:i\s+(?:only\s+)?(?:want|need|prefer|require)|"
            r"looking\s+for|must\s+have|mandatory|"
            r"forget|remove|reset|clear|"
            r"increase\s+my|decrease\s+my|change\s+my|"
            r"don['\u2019]?t\s+apply|do\s+not\s+apply|"
            r"instead\s+of|rather\s+than|actually\b.*\b(?:prefer|want|need)|"
            r"any\s+bhk\s+is\s+fine|no\s+budget\s+restrictions?)\b",
            low,
        )
    )
    # Note: "I want to tour / visit <Property>" is a visit intent, not a search filter update
    visit_intent = detect_visit_or_reminder_intent(raw)
    if visit_intent == "visit_named" and not re.search(r"\b(?:apartments?|villas?|plots?|bhk|budget|crore|lakh)\b", low):
        req_update = False
    analysis.is_requirement_update = req_update

    # 2. Repetition intent
    if re.search(
        r"\b(?:repeat\b|say\s+that\s+again|pardon\s*(?:me)?|come\s+again|"
        r"didn['\u2019]?t\s+(?:hear|catch)\s+(?:that|you|your)|couldn['\u2019]?t\s+hear)\b",
        low,
    ):
        analysis.repetition_intent = True
        analysis.intents.append("repeat_last")
        analysis.requested_actions.append("repeat_last_response")

    # 3. Historical / current preference recall
    recall = detect_preference_recall(raw)
    if recall:
        analysis.historical_reference = recall
        analysis.intents.append(f"recall_{recall}")
        analysis.requested_actions.append("recall_preferences")

    # 4. Visit / reminder intents
    if visit_intent:
        analysis.booking_intent = visit_intent
        analysis.intents.append(visit_intent)

    # 5. Image intent & categories
    img_cats, img_filter = detect_requested_image_filter(raw)
    if img_filter:
        analysis.requested_image_categories = img_cats
        analysis.canonical_image_filter = img_filter
        analysis.intents.append("images")
        analysis.requested_actions.append("show_property_images")

    # 6. Nearby facility intent & categories
    is_nearby, fac_cats = detect_requested_facilities(raw)
    if is_nearby:
        analysis.requested_facility_categories = fac_cats
        analysis.intents.append("nearby")
        analysis.requested_actions.append("get_property_location")

    # 7. Detail attributes
    req_attrs = [attr for attr, pat in DETAIL_ATTRIBUTE_PATTERNS if re.search(pat, low)]
    if req_attrs:
        analysis.requested_fields = req_attrs
        analysis.intents.append("details")
        if "offers" in req_attrs:
            analysis.requested_actions.append("get_property_offers")
        else:
            analysis.requested_actions.append("get_property_details")
    elif re.search(r"\b(?:tell\s+me\s+(?:everything\s+)?about|pull\s+up\s+(?:the\s+)?details|what\s+can\s+you\s+tell\s+me\s+about|details\s+(?:of|for))\b", low):
        analysis.intents.append("details")
        analysis.requested_actions.append("get_property_details")

    # 8. Comparison intent
    if re.search(r"\bcompare\b", low):
        analysis.intents.append("compare")
        analysis.requested_actions.append("compare_properties")

    # 9. Property entity resolution (catalogue-wide + ordinal + pronoun + multi-all)
    active_all = (
        getattr(session_state, "last_search_all_matches", None)
        or getattr(session_state, "recommended_properties", None)
        or []
    ) if session_state else []
    active_rec = (getattr(session_state, "recommended_properties", None) or active_all) if session_state else []
    context_ids = {str(p.get("project_id")) for p in active_all if p.get("project_id")}

    if active_all and re.search(
        r"\b(?:all\s+(?:four|4|three|3|two|2|these|those|the|matching)?\s*(?:villas?|apartments?|plots?|properties|options|of\s+them))\b",
        low,
    ) and img_filter:
        analysis.property_reference_type = "multi_all"
        analysis.property_resolution = {"status": "resolved", "properties": list(active_all)}
    else:
        ordinal_map = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "4th": 3, "fifth": 4, "5th": 4, "last": -1}
        ord_m = re.search(r"\b(first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th|last)\s+(?:property|option|one|villa|apartment|plot|project|match)\b", low)
        if ord_m and active_rec:
            idx = ordinal_map[ord_m.group(1)]
            if -len(active_rec) <= idx < len(active_rec):
                analysis.property_reference_type = "ordinal"
                analysis.ordinal_index = idx
                chosen = active_rec[idx]
                analysis.property_resolution = {"status": "resolved", "project_id": chosen.get("project_id"), "project_name": chosen.get("project_name")}

        if not analysis.property_resolution and dataset is not None and hasattr(dataset, "extract_property_in_utterance"):
            res = dataset.extract_property_in_utterance(raw, context_ids=context_ids or None)
            if res and res.get("status") in ("resolved", "ambiguous", "unresolved"):
                analysis.property_resolution = res
                if res["status"] == "resolved":
                    analysis.property_reference_type = "named"
                elif res["status"] == "ambiguous":
                    analysis.clarification_required = True

        has_extremum_or_compare = bool(re.search(r"\b(?:highest|lowest|cheapest|most\s+expensive|costliest|compare)\b", low))
        if (
            not analysis.property_resolution
            and not has_extremum_or_compare
            and session_state
            and getattr(session_state, "selected_property", None)
        ):
            has_deictic = bool(
                re.search(
                    r"\b(?:its|it|this\s+(?:property|project)|that\s+(?:property|project|one)|this\s+one|selected\s+property)\b",
                    low,
                )
            )
            has_implicit_followup = bool(
                any(k in analysis.intents for k in ("images", "nearby"))
                and not re.search(r"\b(?:about|of|for|at|in|near)\s+[a-z]{3,}(?:\s+[a-z0-9]{2,}){1,3}\b", low)
            )
            if has_deictic or has_implicit_followup:
                sel = session_state.selected_property
                analysis.property_reference_type = "pronoun"
                analysis.property_resolution = {
                    "status": "resolved",
                    "project_id": sel.get("project_id"),
                    "project_name": sel.get("project_name"),
                }

    # 10. Read-only classification
    analysis.is_readonly = bool(
        not req_update
        and (
            analysis.repetition_intent
            or analysis.historical_reference is not None
            or visit_intent in ("visit_slots", "visit_info", "reminder_info")
            or bool(img_filter)
            or is_nearby
            or "compare" in analysis.intents
            or (
                bool(analysis.requested_fields)
                and not re.search(r"\b(?:looking\s+for|want\s+a|need\s+a|find|search|show\s+(?:me\s+)?(?:all|matching))\b", low)
            )
            or bool(re.search(r"\b(?:which|what)\s+(?:property|option|one)\s+(?:is|has)\b", low))
        )
    )
    analysis.resolution_evidence = f"intents={analysis.intents};ref={analysis.property_reference_type};readonly={analysis.is_readonly}"
    return analysis
