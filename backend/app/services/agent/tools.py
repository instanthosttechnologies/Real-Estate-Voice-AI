import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models.lead import Lead
from app.models.customer import Customer
from app.models.pricing import Pricing
from app.models.audit_log import AuditLog
from app.models.appointment import Appointment
from app.models.property import PropertyUnit, Property
from app.models.project import Project
from app.schemas.agent_tools import (
    AgentToolResponse,
    BookSiteVisitToolInput,
    CancelSiteVisitToolInput,
    CheckPropertyAvailabilityToolInput,
    CheckVisitSlotsToolInput,
    ComparePropertiesToolInput,
    CreateLeadToolInput,
    ExtractRequirementsToolInput,
    GetPropertyDetailsToolInput,
    GetPropertyLocationToolInput,
    GetPropertyPriceToolInput,
    GetPropertyOffersToolInput,
    RescheduleSiteVisitToolInput,
    SearchPropertiesToolInput,
    ShowPropertyImagesToolInput,
    GetDatasetSummaryToolInput,
    QueryActiveDatasetToolInput,
    QueryBusinessDatasetToolInput,
    TransferToHumanToolInput,
    UpdateLeadToolInput,
    CalculateLeadPriorityToolInput,
)
from app.services.real_estate.search import PropertySearchCriteria, search_properties
from app.services.real_estate.matcher import CustomerPreferences, intelligent_property_search
from app.services.real_estate.details import get_property_unit_details
from app.services.real_estate.availability import check_unit_availability
from app.services.real_estate.requirements import extract_requirements_from_text, parse_numeric_budget
from app.services.real_estate.priority import calculate_lead_priority
from app.services.real_estate.leads import (
    CreateLeadInput,
    UpdateLeadInput,
    create_customer_lead,
    update_customer_lead,
)
from app.services.dataset.manager import get_active_dataset
from app.services.dataset.retrieval import query_dynamic_dataset, query_universal_dataset
from app.core.config import settings
from app.services.real_estate.demo_dataset import DemoDatasetService, LOCATION_SYNONYMS
import re


_WORD_BHK_MAP = {
    "one": 1,
    "single": 1,
    "two": 2,
    "double": 2,
    "three": 3,
    "four": 4,
    "five": 5,
}
_WILDCARD_LOCATION_VALUES = {
    "", "all", "any", "anywhere", "all cities", "all locations", "india", "none", "null",
}


def _parse_bhk_from_text(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    raw = str(text).strip().lower()
    if not raw:
        return None
    digit_match = re.search(r"\b(\d+)\s*(?:-\s*)?(?:bhk|bed(?:room)?s?|br)\b", raw)
    if digit_match:
        return int(digit_match.group(1))
    word_match = re.search(
        r"\b(one|single|two|double|three|four|five)\s*(?:-\s*)?(?:bhk|bed(?:room)?s?|br)\b",
        raw,
    )
    if word_match:
        return _WORD_BHK_MAP[word_match.group(1)]
    standalone_digit = re.fullmatch(r"\s*(\d+)\s*", raw)
    if standalone_digit:
        return int(standalone_digit.group(1))
    return None


def _extract_bhk_and_clean_property_type(
    configuration_type: Optional[str],
    property_type: Optional[str],
) -> tuple[Optional[int], Optional[str]]:
    bhk_val = _parse_bhk_from_text(configuration_type)
    clean_prop_type = property_type.strip() if property_type and str(property_type).strip() else None
    if clean_prop_type:
        prop_bhk = _parse_bhk_from_text(clean_prop_type)
        if prop_bhk is not None:
            if bhk_val is None:
                bhk_val = prop_bhk
            stripped = re.sub(
                r"\b(?:\d+|one|single|two|double|three|four|five)\s*(?:-\s*)?(?:bhk|bed(?:room)?s?|br)\b",
                "",
                clean_prop_type,
                flags=re.IGNORECASE,
            ).strip(" ,-/")
            clean_prop_type = stripped or None
    return bhk_val, clean_prop_type


def _normalize_optional_location(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    if cleaned.lower() in _WILDCARD_LOCATION_VALUES:
        return None
    return cleaned


def _infer_city_from_text(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    low = str(text).lower()
    for canonical, aliases in LOCATION_SYNONYMS.items():
        if re.search(rf"\b{re.escape(canonical)}\b", low):
            return canonical
        for alias in aliases:
            if re.search(rf"\b{re.escape(alias)}\b", low):
                return alias
    return None


def tool_search_properties(db: Session, args: SearchPropertiesToolInput) -> AgentToolResponse:
    # 1. Check if an active dynamic dataset is configured in the database
    active_ds = get_active_dataset(db) if db is not None else None if db is not None else None
    if active_ds and "brainmagic real estate" not in (active_ds.name or "").lower():
        norm_city = args.city
        if norm_city:
            c_low = norm_city.strip().lower()
            for canonical, syns in LOCATION_SYNONYMS.items():
                if c_low == canonical or c_low in syns:
                    norm_city = canonical
                    break
        norm_cfg = args.configuration_type
        if norm_cfg:
            import re as _re
            norm_cfg = _re.sub(r"(\d+)\s*bhk", r"\1 BHK", str(norm_cfg), flags=_re.IGNORECASE)

        query_terms = " ".join([
            v for v in [args.project_name, args.company_name, norm_city, args.location_query, norm_cfg, args.property_type]
            if v
        ])
        if not query_terms and args.required_amenities:
            query_terms = " ".join(args.required_amenities)
        query_terms = query_terms or "property"
        ds_res = query_dynamic_dataset(db, query_terms, limit=max(args.limit, 25))
        if ds_res.get("found") and ds_res.get("records"):
            strict_records = ds_res["records"]
            publishable_records = []
            for record in strict_records:
                attrs = record.get("raw_attributes") or record
                record_type = str(record.get("record_type") or attrs.get("Record_Type") or "").strip().lower()
                if record_type in {"portfolio_summary", "duplicate_alias", "duplicate"}:
                    continue
                status = str(record.get("verification_status") or attrs.get("Verification_Status") or "").strip().lower()
                published = record.get("publish_to_ai", attrs.get("Publish_To_AI"))
                has_verification_metadata = (
                    record.get("verification_status") is not None
                    or attrs.get("Verification_Status") is not None
                    or record.get("publish_to_ai") is not None
                    or attrs.get("Publish_To_AI") is not None
                )
                if has_verification_metadata and (status != "verified" or published not in (True, "true", 1)):
                    continue
                publishable_records.append(record)
            strict_records = publishable_records
            if args.city or args.location_query:
                city_query = (args.city or args.location_query or "").strip().lower()
                location_matcher = DemoDatasetService.get_instance()
                strict_records = [
                    record for record in strict_records
                    if location_matcher._matches_location(
                        city_query,
                        str((record.get("raw_attributes") or record).get("City")
                            or (record.get("raw_attributes") or record).get("CITY")
                            or (record.get("raw_attributes") or record).get("city")
                            or ""),
                        str((record.get("raw_attributes") or record).get("Locality")
                            or (record.get("raw_attributes") or record).get("LOCALITY")
                            or (record.get("raw_attributes") or record).get("locality")
                            or ""),
                        str((record.get("raw_attributes") or record).get("Full_Address")
                            or (record.get("raw_attributes") or record).get("FULL_ADDRESS")
                            or (record.get("raw_attributes") or record).get("full_address")
                            or ""),
                    )
                ]
            if args.property_type:
                target_type = args.property_type.strip().lower()
                category_matches = []
                for record in strict_records:
                    attrs = record.get("raw_attributes") or record
                    declared = DemoDatasetService._category_tags(attrs.get("Property_Category"))
                    project_type = DemoDatasetService._category_tags(attrs.get("Project_Type"))
                    if declared and project_type and declared.isdisjoint(project_type):
                        continue
                    categories = declared or project_type
                    if target_type in {"residential", "commercial", "industrial"}:
                        matched = target_type in categories
                    else:
                        matched = target_type in " ".join(str(attrs.get(key) or "").lower() for key in ("Property_Category", "Project_Type", "Property_Type"))
                    if matched:
                        category_matches.append(record)
                strict_records = category_matches
            if args.configuration_type:
                requested_configuration = str(args.configuration_type).lower().replace(" ", "")
                strict_records = [
                    record for record in strict_records
                    if requested_configuration in " ".join(
                        str((record.get("raw_attributes") or record).get(key) or "").lower().replace(" ", "")
                        for key in (
                            "Configuration", "CONFIGURATION", "configuration",
                            "Available_BHK_List", "AVAILABLE_BHK_LIST",
                            "Configuration_Description", "CONFIGURATION_DESCRIPTION",
                            "BHK",
                        )
                    )
                ]
            if args.min_budget is not None or args.max_budget is not None:
                budget_matches = []
                for record in strict_records:
                    attrs = record.get("raw_attributes") or record
                    low_raw = next((attrs.get(key) for key in ("Verified_Min_Price_INR", "Demo_Project_Price_Min_INR", "Price_Min_INR") if attrs.get(key) not in (None, "")), None)
                    high_raw = next((attrs.get(key) for key in ("Verified_Max_Price_INR", "Demo_Project_Price_Max_INR", "Price_Max_INR") if attrs.get(key) not in (None, "")), low_raw)
                    low = parse_numeric_budget(str(low_raw)) if low_raw is not None else None
                    high = parse_numeric_budget(str(high_raw)) if high_raw is not None else low
                    if low is None or high is None:
                        continue
                    if args.max_budget is not None and low > float(args.max_budget):
                        continue
                    if args.min_budget is not None and high < float(args.min_budget):
                        continue
                    budget_matches.append(record)
                strict_records = budget_matches

            strict_records = strict_records[:args.limit]
            if strict_records:
                return AgentToolResponse(
                    tool_name="search_properties",
                    success=True,
                    data={
                        "dataset_grounded": True,
                        "dataset_name": ds_res["dataset_name"],
                        "dataset_version": ds_res["dataset_version"],
                        "total_matches": len(strict_records),
                        "total_exact_matches": len(strict_records),
                        "exact_matches": strict_records,
                        "properties": strict_records,
                        "all_matches": strict_records,
                        "show_all": args.show_all,
                        "voice_grounding": ds_res["voice_grounding"],
                    },
                    anti_hallucination_guidance=(
                        "State only the properties returned in exact_matches and use the voice_grounding summary. "
                        "Never fabricate unlisted projects, prices, or configurations."
                    ),
                )
            pt_label = f"published, verified {args.property_type.lower()}" if args.property_type else "published, verified properties"
            loc_label = f" in {args.city or args.location_query}" if args.city or args.location_query else ""
            no_match_msg = f"I don't currently have any {pt_label} listings{loc_label}. Would you like to try another preference?"
            return AgentToolResponse(
                tool_name="search_properties",
                success=True,
                data={
                    "dataset_grounded": True,
                    "dataset_name": ds_res.get("dataset_name"),
                    "dataset_version": ds_res.get("dataset_version"),
                    "total_matches": 0,
                    "total_exact_matches": 0,
                    "exact_matches": [],
                    "properties": [],
                    "all_matches": [],
                    "show_all": args.show_all,
                    "voice_grounding": no_match_msg,
                },
                anti_hallucination_guidance=(
                    "Zero published, verified matches were found. State the exact voice_grounding message and wait for confirmation before searching alternatives."
                ),
            )
        return AgentToolResponse(
            tool_name="search_properties",
            success=True,
            data={
                "dataset_grounded": True,
                "dataset_name": ds_res.get("dataset_name"),
                "dataset_version": ds_res.get("dataset_version"),
                "total_matches": 0,
                "total_exact_matches": 0,
                "exact_matches": [],
                "properties": [],
                "all_matches": [],
                "show_all": args.show_all,
                "voice_grounding": "I couldn't find any published, verified properties matching those details. Would you like to adjust your preferences?",
            },
            anti_hallucination_guidance="No published, verified matches were returned. Do not search another inventory or invent alternatives.",
        )

    has_db_units = False
    if db is not None:
        try:
            has_db_units = db.execute(select(PropertyUnit).limit(1)).scalar_one_or_none() is not None
        except Exception:
            pass

    # 2. Check if DEMO_DATASET_MODE is active (when authentic PropertyUnits are not populated)
    if not has_db_units and getattr(settings, "DEMO_DATASET_MODE", False):
        demo_svc = DemoDatasetService.get_instance()
        bhk_val, clean_property_type = _extract_bhk_and_clean_property_type(
            args.configuration_type,
            args.property_type,
        )
        clean_city = _normalize_optional_location(args.city)
        clean_locality = _normalize_optional_location(args.location_query)
        if not clean_city and clean_locality:
            loc_low = clean_locality.lower()
            is_known_city = any(
                loc_low == canonical or loc_low in aliases
                for canonical, aliases in LOCATION_SYNONYMS.items()
            )
            if is_known_city:
                clean_city = clean_locality
                clean_locality = None

        demo_matches = demo_svc.search_properties(
            city=clean_city,
            locality=clean_locality,
            project_name=args.project_name,
            developer=args.company_name,
            property_type=clean_property_type,
            property_category=getattr(args, "property_category", None),
            bhk=bhk_val,
            allowed_bhks=getattr(args, "allowed_bhks", None),
            min_budget=float(args.min_budget) if args.min_budget else None,
            max_budget=float(args.max_budget) if args.max_budget else None,
            min_area_sqft=int(args.min_carpet_area) if args.min_carpet_area else None,
            max_area_sqft=int(args.max_carpet_area) if args.max_carpet_area else None,
            property_status=getattr(args, "property_status", None),
            furnishing=getattr(args, "furnishing", None),
            amenities=args.required_amenities,
            nearby_facilities=getattr(args, "nearby_facilities", None),
            exclude_project_ids=getattr(args, "exclude_project_ids", None),
            limit=len(demo_svc.projects),
            include_unverified_preview=demo_svc._development_preview_enabled(),
        )
        if demo_matches:
            is_preview_response = any(p.get("is_demo_preview") for p in demo_matches)
            # If show_all is requested, return all matching listings; otherwise present up to 3 recommendations
            if getattr(args, "show_all", False):
                top_matches = demo_matches
                grounding_text = (
                    f"I found {len(demo_matches)} unverified sample projects for a Development demo preview. "
                    "These are not published listings, and availability is not confirmed."
                    if is_preview_response else
                    f"I found {len(demo_matches)} matching properties. They're displayed below. "
                    "Which property would you like to explore?"
                )
            else:
                max_rec = min(int(args.limit), 3) if args.limit is not None else 3
                top_matches = demo_matches[:max_rec]
                grounding_text = (
                    f"I found {len(top_matches)} unverified sample projects for a Development demo preview. "
                    "These are not published listings, and availability is not confirmed."
                    if is_preview_response else
                    f"I found {len(demo_matches)} matching properties. Here are {len(top_matches)} options. "
                    "Which property would you like to explore?"
                )

            if args.required_amenities and not is_preview_response:
                available_amenities = []
                for prop in top_matches:
                    amenities = prop.get("verified_amenities") or []
                    if isinstance(amenities, str):
                        amenities = [item.strip() for item in re.split(r"[,;]", amenities) if item.strip()]
                    for amenity in amenities:
                        if any(str(amenity).lower() == requested.lower() for requested in args.required_amenities):
                            if amenity not in available_amenities:
                                available_amenities.append(amenity)
                if available_amenities:
                    grounding_text = (
                        f"Verified amenities include {', '.join(available_amenities[:3])}. "
                        "The matching properties are displayed below. Which would you like to explore?"
                    )
                else:
                    grounding_text = (
                        f"I found {len(top_matches)} matching properties, but their requested amenities are not currently confirmed. "
                        "They are displayed below. Which would you like to explore?"
                    )
            elif args.project_name and top_matches:
                prop = top_matches[0]
                features = prop.get("verified_key_features") or []
                amenity_items = prop.get("verified_amenities") or []
                if isinstance(features, str):
                    features = [item.strip() for item in re.split(r"[,;]", features) if item.strip()]
                if isinstance(amenity_items, str):
                    amenity_items = [item.strip() for item in re.split(r"[,;]", amenity_items) if item.strip()]
                highlights = list(dict.fromkeys(features + amenity_items))[:3]
                location = prop.get("locality") or prop.get("city")
                grounding_text = f"{prop.get('project_name')} in {location}. " if location else f"{prop.get('project_name')}. "
                if highlights:
                    grounding_text += f"Verified highlights include {', '.join(highlights[:2])}."
                else:
                    grounding_text += "Verified features and amenities are not currently confirmed."
                if prop.get("spoken_price_script") and "unavailable" not in prop["spoken_price_script"].lower():
                    grounding_text += f" {prop['spoken_price_script']}"

            return AgentToolResponse(
                tool_name="search_properties",
                success=True,
                data={
                    "is_demo_mode": True,
                    "dataset_grounded": True,
                    "dataset_name": "BrainMagic_RealEstate_Updated",
                    "total_matches": len(demo_matches),
                    "total_exact_matches": len(demo_matches),
                    "displayed_count": len(top_matches),
                    "exact_matches": top_matches,
                    "properties": top_matches,
                    "all_matches": demo_matches,
                    "price_summary": _calculate_catalog_price_summary(demo_matches),
                    "show_all": getattr(args, "show_all", False),
                    "voice_grounding": grounding_text,
                },
                anti_hallucination_guidance=(
                    "Speak the exact voice_summary once without repeating property names twice. "
                    "Present only published verified properties from exact_matches. "
                    "If show_all was requested, all matching properties are returned for scrollable display. "
                    "Never invent unlisted properties, prices, or configurations."
                ),
            )
        else:
            # Deterministically identify which constraint(s) caused 0 matches without inventing inventory
            limiting_constraints: List[str] = []
            relax_checks = []
            if args.max_budget:
                relax_checks.append(("budget", {"max_budget": None}))
            if args.min_carpet_area:
                relax_checks.append(("minimum floor area", {"min_area_sqft": None}))
            if args.required_amenities:
                relax_checks.append(("amenities", {"amenities": None}))
            if getattr(args, "nearby_facilities", None):
                relax_checks.append(("nearby facilities", {"nearby_facilities": None}))
            if clean_locality:
                relax_checks.append(("locality", {"locality": None}))
            if getattr(args, "property_status", None):
                relax_checks.append(("property status", {"property_status": None}))
            if getattr(args, "furnishing", None):
                relax_checks.append(("furnishing", {"furnishing": None}))
            if bhk_val is not None or getattr(args, "allowed_bhks", None):
                relax_checks.append(("BHK configuration", {"bhk": None, "allowed_bhks": None}))
            if clean_property_type:
                relax_checks.append(("property subtype", {"property_type": None}))

            base_kwargs = dict(
                city=clean_city,
                locality=clean_locality,
                project_name=args.project_name,
                developer=args.company_name,
                property_type=clean_property_type,
                property_category=getattr(args, "property_category", None),
                bhk=bhk_val,
                allowed_bhks=getattr(args, "allowed_bhks", None),
                min_budget=float(args.min_budget) if args.min_budget else None,
                max_budget=float(args.max_budget) if args.max_budget else None,
                min_area_sqft=int(args.min_carpet_area) if args.min_carpet_area else None,
                max_area_sqft=int(args.max_carpet_area) if args.max_carpet_area else None,
                property_status=getattr(args, "property_status", None),
                furnishing=getattr(args, "furnishing", None),
                amenities=args.required_amenities,
                nearby_facilities=getattr(args, "nearby_facilities", None),
                exclude_project_ids=getattr(args, "exclude_project_ids", None),
                limit=len(demo_svc.projects),
                include_unverified_preview=demo_svc._development_preview_enabled(),
            )
            alternative_counts: Dict[str, int] = {}
            alternative_notes: List[str] = []
            alternative_project_ids: List[str] = []
            alternative_prices: List[Dict[str, Any]] = []
            relaxed_constraints: List[str] = []
            data_completeness_status = "complete"
            for label, override in relax_checks:
                relaxed = demo_svc.search_properties(**{**base_kwargs, **override})
                if relaxed:
                    limiting_constraints.append(label)
                    alternative_counts[label] = len(relaxed)
                    relaxed_constraints.append(label)
                    if not alternative_project_ids:
                        alternative_project_ids = [str(r.get("project_id")) for r in relaxed[:6] if r.get("project_id")]
                        alternative_prices = [
                            {
                                "project_id": r.get("project_id"),
                                "project_name": r.get("project_name"),
                                "price": r.get("price"),
                                "price_formatted": r.get("price_formatted"),
                            }
                            for r in relaxed[:3]
                        ]
                    if label == "budget":
                        priced = [r for r in relaxed if r.get("price")]
                        if priced:
                            cheapest = min(priced, key=lambda r: float(r["price"]))
                            c_price = cheapest.get("price_formatted") or f"INR {int(float(cheapest['price'])):,}"
                            alternative_notes.append(
                                f"{len(relaxed)} option{'s' if len(relaxed) != 1 else ''} if budget is increased (starting at {c_price}, e.g. {cheapest.get('project_name')})"
                            )
                    elif label == "BHK configuration":
                        priced = [r for r in relaxed if r.get("price")]
                        if priced:
                            cheapest = min(priced, key=lambda r: float(r["price"]))
                            c_price = cheapest.get("price_formatted") or f"INR {int(float(cheapest['price'])):,}"
                            alternative_notes.append(
                                f"{len(relaxed)} option{'s' if len(relaxed) != 1 else ''} in other BHK configurations within budget (starting at {c_price}, e.g. {cheapest.get('project_name')})"
                            )
                    elif label == "nearby facilities":
                        req_nf = list(getattr(args, "nearby_facilities", None) or [])
                        nf_label = ", ".join(req_nf) if req_nf else "requested nearby facility"
                        has_any_nf = any(bool(r.get("nearby_facilities")) for r in relaxed)
                        data_completeness_status = "missing_requested_facility_records" if not has_any_nf else "missing_or_unmatched_facility_records"
                        priced = [r for r in relaxed if r.get("price")]
                        if priced:
                            cheapest = min(priced, key=lambda r: float(r["price"]))
                            c_price = cheapest.get("price_formatted") or f"INR {int(float(cheapest['price'])):,}"
                            alternative_notes.append(
                                f"{len(relaxed)} option{'s' if len(relaxed) != 1 else ''} meet your other requirements (starting at {c_price}, e.g. {cheapest.get('project_name')}), but {nf_label} information is unavailable or not matched for those listings"
                            )
                        else:
                            alternative_notes.append(
                                f"{len(relaxed)} option{'s' if len(relaxed) != 1 else ''} meet your other requirements, but {nf_label} information is unavailable or not matched"
                            )

            missing_category = clean_property_type or getattr(args, "property_category", None) or args.property_type or "property"
            city_str = f" in {clean_city}" if clean_city else ""
            catalog_category_count = (
                demo_svc.count_catalog_category_matches(missing_category)
                if (clean_property_type or args.property_type)
                else 0
            )
            if limiting_constraints:
                joined = ", ".join(limiting_constraints)
                alt_detail = f" Available alternatives: {'; '.join(alternative_notes[:2])}." if alternative_notes else ""
                grounding_text = (
                    f"I couldn't find any {missing_category} listings{city_str} matching all of those filters, "
                    f"mainly due to the {joined} constraint.{alt_detail} "
                    f"Would you like me to relax {limiting_constraints[0]} or adjust your criteria?"
                )
            else:
                if catalog_category_count > 0:
                    grounding_text = (
                        f"We cover {missing_category} developments in our broader portfolio, "
                        f"but I don't currently have any published, verified {missing_category} listings{city_str} ready to recommend. "
                        "Would you like to explore our verified listings in another city?"
                    )
                else:
                    grounding_text = (
                        f"I don't currently have any published, verified {missing_category} listings{city_str}. "
                        "Our active catalog covers Bengaluru, Chennai, Coimbatore, Hyderabad, Mumbai, New Delhi, and Pune. "
                        "Would you like to search in one of those cities?"
                    )
            return AgentToolResponse(
                tool_name="search_properties",
                success=True,
                data={
                    "is_demo_mode": True,
                    "dataset_grounded": True,
                    "dataset_name": "BrainMagic_RealEstate_Updated",
                    "original_requirements": {
                        "city": clean_city,
                        "locality": clean_locality,
                        "property_type": clean_property_type,
                        "property_category": getattr(args, "property_category", None),
                        "bhk": bhk_val,
                        "allowed_bhks": getattr(args, "allowed_bhks", None),
                        "max_budget": float(args.max_budget) if args.max_budget else None,
                        "nearby_facilities": getattr(args, "nearby_facilities", None),
                        "required_amenities": args.required_amenities,
                    },
                    "total_matches": 0,
                    "total_exact_matches": 0,
                    "limiting_constraints": limiting_constraints,
                    "data_completeness_status": data_completeness_status,
                    "alternative_counts": alternative_counts,
                    "alternative_project_ids": alternative_project_ids,
                    "alternative_prices": alternative_prices,
                    "relaxed_constraints": relaxed_constraints,
                    "exact_matches": [],
                    "properties": [],
                    "all_matches": [],
                    "category_missing": True,
                    "catalog_category_supported": catalog_category_count > 0,
                    "voice_grounding": grounding_text,
                },
                anti_hallucination_guidance=(
                    "Speak using voice_grounding. Name the exact limiting constraint(s) and alternative count without blaming budget unless 'budget' is in limiting_constraints. "
                    "Never silently drop a mandatory requirement or substitute colleges for schools without customer consent."
                ),
            )
    active_ds = get_active_dataset(db) if db is not None else None
    if active_ds and "brainmagic real estate" not in (active_ds.name or "").lower():
        norm_city = args.city
        if norm_city:
            c_low = norm_city.strip().lower()
            for canonical, syns in LOCATION_SYNONYMS.items():
                if c_low == canonical or c_low in syns:
                    norm_city = canonical
                    break
        norm_cfg = args.configuration_type
        if norm_cfg:
            import re as _re
            norm_cfg = _re.sub(r"(\d+)\s*bhk", r"\1 BHK", str(norm_cfg), flags=_re.IGNORECASE)

        query_terms = " ".join([
            v for v in [args.project_name, args.company_name, norm_city, args.location_query, norm_cfg, args.property_type]
            if v
        ])
        if not query_terms and args.required_amenities:
            query_terms = " ".join(args.required_amenities)
        if query_terms:
            ds_res = query_dynamic_dataset(db, query_terms, limit=max(args.limit, 25))
            if ds_res.get("found") and ds_res.get("records"):
                strict_records = ds_res["records"]
                if args.city:
                    c_low = args.city.strip().lower()
                    city_variants = {c_low}
                    for canonical, syns in LOCATION_SYNONYMS.items():
                        if c_low == canonical or c_low in syns:
                            city_variants.add(canonical)
                            city_variants.update(syns)
                    strict_records = [
                        r for r in strict_records
                        if any(
                            cv in str((r.get("raw_attributes") or {}).get("City") or "").lower()
                            or cv in str((r.get("raw_attributes") or {}).get("Locality") or "").lower()
                            for cv in city_variants
                        )
                    ]
                if args.property_type:
                    pt_low = args.property_type.strip().lower()
                    strict_records = [
                        r for r in strict_records
                        if pt_low in str((r.get("raw_attributes") or {}).get("Property_Type") or "").lower()
                        or pt_low in str((r.get("raw_attributes") or {}).get("Property_Category") or "").lower()
                    ]
                strict_records = strict_records[:args.limit]
                if strict_records:
                    return AgentToolResponse(
                        tool_name="search_properties",
                        success=True,
                        data={
                            "dataset_grounded": True,
                            "dataset_name": ds_res["dataset_name"],
                            "dataset_version": ds_res["dataset_version"],
                            "total_exact_matches": len(strict_records),
                            "exact_matches": strict_records,
                            "voice_grounding": ds_res["voice_grounding"],
                        },
                        anti_hallucination_guidance=(
                            "State only the properties returned in exact_matches and use the voice_grounding summary. "
                            "Never fabricate unlisted projects, prices, or configurations."
                        ),
                    )
                else:
                    pt_label = f"{args.property_type.lower()}s" if args.property_type else "properties"
                    loc_label = f" in {args.city}" if args.city else ""
                    no_match_msg = (
                        f"I don't have any {pt_label} listed{loc_label} right now. "
                        f"Would you like to explore {pt_label} in another location or other properties{loc_label}?"
                    )
                    return AgentToolResponse(
                        tool_name="search_properties",
                        success=True,
                        data={
                            "dataset_grounded": True,
                            "dataset_name": ds_res["dataset_name"],
                            "dataset_version": ds_res["dataset_version"],
                            "total_exact_matches": 0,
                            "exact_matches": [],
                            "voice_grounding": no_match_msg,
                        },
                        anti_hallucination_guidance=(
                            "Zero exact matches found. State the exact voice_grounding message and wait for customer confirmation before showing alternatives."
                        ),
                    )

    criteria = PropertySearchCriteria(
        city=args.city,
        location_query=args.location_query,
        company_name=args.company_name,
        project_name=args.project_name,
        property_type=args.property_type,
        configuration_type=args.configuration_type,
        min_budget=args.min_budget,
        max_budget=args.max_budget,
        currency=args.currency,
        min_carpet_area=args.min_carpet_area,
        max_carpet_area=args.max_carpet_area,
        required_amenities=args.required_amenities,
        availability_status=args.availability_status,
        limit=args.limit,
    )
    prefs = CustomerPreferences(
        preferred_city=args.city,
        preferred_location=args.location_query,
        preferred_config=args.configuration_type,
        budget_min=args.min_budget,
        budget_max=args.max_budget,
        preferred_currency=args.currency,
        desired_amenities=args.required_amenities or [],
    )
    if db is None:
        return AgentToolResponse(
            tool_name="search_properties",
            success=True,
            data={
                "dataset_grounded": True,
                "dataset_name": "BrainMagic_RealEstate_Updated",
                "total_matches": 0,
                "total_exact_matches": 0,
                "exact_matches": [],
                "properties": [],
                "voice_grounding": "I couldn't find properties matching those details. Would you like to check other configurations or nearby locations?",
            },
            anti_hallucination_guidance="Inform the customer that no exact matches were found and ask if they would like to adjust their search criteria.",
        )

    search_data = intelligent_property_search(db, criteria, prefs)

    guidance = (
        "Quote only properties present in 'exact_matches' or 'recommended_alternatives'. "
        "If total_exact_matches > 0, present the exact matches first. "
        "If total_exact_matches is 0 and recommended_alternatives exist, do NOT present them as exact matches; "
        "politely inform the customer that no exact match was found and ask if they would like to review the suggested alternatives. "
        "Never invent property details, prices, or amenities."
    )

    return AgentToolResponse(
        tool_name="search_properties",
        success=True,
        data=search_data,
        anti_hallucination_guidance=guidance,
    )


def tool_compare_properties(db: Session, args: ComparePropertiesToolInput) -> AgentToolResponse:
    """
    Compares 2 to 5 property units side-by-side. Supports both Excel Demo mode
    and authentic database records.
    """
    unit_ids = args.unit_ids
    if len(unit_ids) < 2:
        return AgentToolResponse(
            tool_name="compare_properties",
            success=False,
            error_message="At least 2 property unit IDs are required for a side-by-side comparison.",
        )

    # Demo Mode Check
    if getattr(settings, "DEMO_DATASET_MODE", False):
        demo_svc = DemoDatasetService.get_instance()
        comp_res = demo_svc.compare_properties([str(u) for u in unit_ids])
        if comp_res.get("success"):
            return AgentToolResponse(
                tool_name="compare_properties",
                success=True,
                data=comp_res,
                anti_hallucination_guidance=(
                    "Compare only the exact values provided in the comparison data. "
                    "Remind the customer that demo prices are approximate."
                ),
            )

    comparison_items: List[Dict[str, Any]] = []
    missing_ids: List[str] = []

    for uid_str in unit_ids:
        try:
            uid = uuid.UUID(str(uid_str))
        except (ValueError, TypeError):
            missing_ids.append(str(uid_str))
            continue
        detail = get_property_unit_details(db, uid)
        if not detail:
            missing_ids.append(str(uid))
            continue

        base_price = detail.current_pricing.base_price if detail.current_pricing else Decimal("0")
        total_price = detail.current_pricing.total_estimated_price if detail.current_pricing else Decimal("0")
        currency = detail.current_pricing.currency if detail.current_pricing else "USD"
        sqft = detail.carpet_area_sqft or Decimal("1")
        price_per_sqft = round(base_price / sqft, 2) if sqft > 0 else Decimal("0")

        comparison_items.append({
            "unit_id": str(detail.unit_id),
            "unit_number": detail.unit_number,
            "property_name": detail.property_name,
            "project_name": detail.project_name,
            "company_name": detail.company_name,
            "city": detail.city,
            "address": detail.address_line_1,
            "configuration_type": detail.configuration_type,
            "carpet_area_sqft": float(detail.carpet_area_sqft),
            "floor_number": detail.floor_number,
            "facing": detail.facing,
            "balcony_count": detail.balcony_count,
            "base_price": float(base_price),
            "total_estimated_price": float(total_price),
            "currency": currency,
            "price_per_sqft": float(price_per_sqft),
            "availability_status": detail.current_availability or "unknown",
            "amenities": detail.amenities,
        })

    if len(comparison_items) < 2:
        return AgentToolResponse(
            tool_name="compare_properties",
            success=False,
            error_message=f"Could not find at least 2 valid units to compare in inventory. Missing units: {missing_ids}",
        )

    # Compute comparative metrics
    sorted_by_price = sorted(comparison_items, key=lambda x: x["base_price"])
    sorted_by_size = sorted(comparison_items, key=lambda x: x["carpet_area_sqft"], reverse=True)
    sorted_by_sqft_price = sorted(comparison_items, key=lambda x: x["price_per_sqft"])

    # Common vs unique amenities
    all_amenity_sets = [set(item["amenities"]) for item in comparison_items]
    common_amenities = list(set.intersection(*all_amenity_sets)) if all_amenity_sets else []

    unique_amenities: Dict[str, List[str]] = {}
    for item in comparison_items:
        other_sets = [set(other["amenities"]) for other in comparison_items if other["unit_id"] != item["unit_id"]]
        other_union = set.union(*other_sets) if other_sets else set()
        item_unique = [a for a in item["amenities"] if a not in other_union]
        unique_amenities[item["unit_number"]] = item_unique

    price_diff = sorted_by_price[-1]["base_price"] - sorted_by_price[0]["base_price"]
    currency = comparison_items[0]["currency"]

    summary_text = (
        f"Comparing {len(comparison_items)} properties: "
        f"Unit {sorted_by_price[0]['unit_number']} ({sorted_by_price[0]['property_name']}) is the lowest priced option at "
        f"{currency} {sorted_by_price[0]['base_price']:,.0f} ({currency} {sorted_by_price[0]['price_per_sqft']:.0f}/sqft). "
        f"Unit {sorted_by_size[0]['unit_number']} offers the largest layout at {sorted_by_size[0]['carpet_area_sqft']} sqft. "
        f"Price difference across units is {currency} {price_diff:,.0f}."
    )

    data = {
        "total_compared": len(comparison_items),
        "total_units_compared": len(comparison_items),
        "comparison_items": comparison_items,
        "summary_metrics": {
            "cheapest_unit": sorted_by_price[0]["unit_number"],
            "cheapest_price": sorted_by_price[0]["base_price"],
            "most_expensive_unit": sorted_by_price[-1]["unit_number"],
            "most_expensive_price": sorted_by_price[-1]["base_price"],
            "largest_unit": sorted_by_size[0]["unit_number"],
            "largest_carpet_area_sqft": sorted_by_size[0]["carpet_area_sqft"],
            "best_value_per_sqft": sorted_by_sqft_price[0]["unit_number"],
            "common_amenities": common_amenities,
            "unique_amenities_by_unit": unique_amenities,
            "price_delta": price_diff,
            "currency": currency,
        },
        "comparison_summary": summary_text,
        "missing_unit_ids": missing_ids,
    }

    return AgentToolResponse(
        tool_name="compare_properties",
        success=True,
        data=data,
        anti_hallucination_guidance=(
            "Compare only the exact values provided in 'comparison_items' and 'summary_metrics'. "
            "Never invent missing features, prices, floor plans, or amenities not present in this dataset."
        ),
    )


def tool_get_property_location(db: Session, args: GetPropertyLocationToolInput) -> AgentToolResponse:
    """
    Retrieves recorded address, city, locality, and verified Google Maps link for the selected property.
    Never invents missing addresses, coordinates, or nearby facility distances.
    """
    demo_svc = DemoDatasetService.get_instance()
    ident = str(args.project_id or args.project_name or "").strip()
    if not ident:
        return AgentToolResponse(
            tool_name="get_property_location",
            success=False,
            error_message="Which property's location or address would you like me to check?",
            anti_hallucination_guidance="No property is selected. Ask which property the customer means without guessing.",
        )
    res = demo_svc.get_property_location(ident, include_nearby_query=bool(args.include_nearby_query))
    if not res.get("success"):
        return AgentToolResponse(
            tool_name="get_property_location",
            success=False,
            error_message=res.get("error") or f"Location details for '{ident}' are unavailable.",
            anti_hallucination_guidance="Never invent an address or coordinates.",
        )
    return AgentToolResponse(
        tool_name="get_property_location",
        success=True,
        data=res,
        anti_hallucination_guidance=(
            f"Speak concisely using voice_summary: '{res.get('voice_summary')}'. "
            "Never invent coordinates, distances, or nearby school/hospital/transport names."
        ),
    )


def tool_get_property_details(db: Session, args: GetPropertyDetailsToolInput) -> AgentToolResponse:
    # 0. Check Demo Mode
    if getattr(settings, "DEMO_DATASET_MODE", False):
        demo_svc = DemoDatasetService.get_instance()
        demo_det = demo_svc.get_property_details(str(args.unit_id))
        if demo_det:
            advantages: list[str] = []
            limitations: list[str] = []
            if demo_det.get("property_status"):
                advantages.append(f"Status: {demo_det['property_status']}")
            if demo_det.get("furnishing"):
                advantages.append(f"Furnishing: {demo_det['furnishing']}")
            amenities_list = demo_det.get("amenities") or []
            if amenities_list:
                advantages.append(f"{len(amenities_list)} recorded amenities ({', '.join(amenities_list[:5])})")
            nearby_list = demo_det.get("nearby_facilities") or []
            if nearby_list:
                advantages.append(f"{len(nearby_list)} locality-referenced nearby facilities recorded")
            avail = demo_det.get("available_units")
            if avail is not None:
                try:
                    if int(avail) <= 2:
                        limitations.append(f"Limited recorded availability ({avail} unit(s))")
                except (TypeError, ValueError):
                    pass
            limitations.append(
                "Catalogue record provides reference pricing/photos; exact road distances to nearby facilities and legal/RERA documents require site verification."
            )
            demo_det["advantages"] = advantages
            demo_det["limitations"] = limitations
            return AgentToolResponse(
                tool_name="get_property_details",
                success=True,
                data=demo_det,
                anti_hallucination_guidance=(
                    "Describe only published, verified fields returned in data. Use the indicative/demo label for demo pricing. "
                    "If price or features are missing, say they are unavailable or unconfirmed; never invent details."
                ),
            )
        conf = demo_svc.resolve_property_with_confidence(str(args.unit_id))
        candidates = conf.get("candidates") or []
        if candidates:
            top = candidates[0]
            top_proj = demo_svc.projects.get(top.get("project_id") or "", {})
            loc = ", ".join(p for p in [top_proj.get("Locality"), top_proj.get("City")] if p)
            if len(candidates) == 1 or (top.get("confidence", 0) >= 0.72):
                clarify_msg = (
                    f"Did you mean {top['project_name']}"
                    + (f" in {loc}?" if loc else "?")
                )
            else:
                names = ", ".join(c["project_name"] for c in candidates[:3] if c.get("project_name"))
                clarify_msg = f"Multiple properties match '{args.unit_id}': {names}. Please clarify which property you mean."
            candidate_details = [
                det for det in (
                    demo_svc.get_property_details(str(c["project_id"]))
                    for c in candidates[:3]
                    if c.get("project_id")
                )
                if det
            ]
            return AgentToolResponse(
                tool_name="get_property_details",
                success=False,
                error_message=clarify_msg,
                data={
                    "clarification_required": True,
                    "candidates": candidates[:3],
                    "properties": candidate_details,
                },
            )
        is_uuid_arg = False
        try:
            uuid.UUID(str(args.unit_id))
            is_uuid_arg = True
        except (ValueError, TypeError):
            is_uuid_arg = False
        if not is_uuid_arg:
            return AgentToolResponse(
                tool_name="get_property_details",
                success=False,
                error_message=f"Could not find a matching property for '{args.unit_id}'. Please check the property name or city.",
            )

    try:
        parsed_uuid = uuid.UUID(str(args.unit_id))
    except (ValueError, TypeError):
        return AgentToolResponse(
            tool_name="get_property_details",
            success=False,
            error_message=f"Property {args.unit_id} not found in inventory records.",
        )

    details = get_property_unit_details(
        db=db,
        unit_id=parsed_uuid,
        include_pricing_history=args.include_pricing_history
    )
    if not details:
        return AgentToolResponse(
            tool_name="get_property_details",
            success=False,
            error_message=f"Property unit {args.unit_id} not found in inventory records.",
        )
    return AgentToolResponse(
        tool_name="get_property_details",
        success=True,
        data=details.model_dump(),
        anti_hallucination_guidance="Describe only the verified attributes, dimensions, and amenities returned in data."
    )


def tool_get_property_price(db: Session, args: GetPropertyPriceToolInput) -> AgentToolResponse:
    # 0. Check Demo Mode
    if getattr(settings, "DEMO_DATASET_MODE", False):
        demo_svc = DemoDatasetService.get_instance()
        price_info = demo_svc.get_property_price(str(args.unit_id), bhk=getattr(args, "bhk", None))
        if price_info.get("success"):
            return AgentToolResponse(
                tool_name="get_property_price",
                success=True,
                data=price_info,
                anti_hallucination_guidance=(
                    "State the price strictly using the provided spoken_price_script: "
                    f"\"{price_info['spoken_price_script']}\" "
                    "Never quote demo prices as confirmed seller prices."
                ),
            )
        # Demo property lookup is a fallback, not a replacement for authenticated database units.
        # If the identifier belongs to a real unit, continue to the verified database pricing path.

    try:
        parsed_uuid = uuid.UUID(str(args.unit_id))
    except (ValueError, TypeError):
        return AgentToolResponse(
            tool_name="get_property_price",
            success=False,
            error_message="No verified active price found for this unit. State that pricing is currently under review by management. Never estimate or invent a price.",
        )

    active_price = db.execute(
        select(Pricing).where(Pricing.unit_id == parsed_uuid, Pricing.is_active == True)
    ).scalar_one_or_none()

    if not active_price:
        return AgentToolResponse(
            tool_name="get_property_price",
            success=False,
            error_message="No verified active price found for this unit. State that pricing is currently under review by management. Never estimate or invent a price.",
        )

    return AgentToolResponse(
        tool_name="get_property_price",
        success=True,
        data={
            "unit_id": str(args.unit_id),
            "base_price": float(active_price.base_price),
            "currency": active_price.currency,
            "maintenance_charge_monthly": float(active_price.maintenance_charge_monthly),
            "parking_charge": float(active_price.parking_charge),
            "estimated_tax": float(active_price.estimated_tax),
            "total_estimated_price": float(active_price.total_estimated_price),
            "is_verified_active": True,
            "valid_from": active_price.valid_from.isoformat(),
        },
        anti_hallucination_guidance="Quote the exact numbers returned above. Do not promise unverified discounts."
    )


def tool_get_property_offers(db: Optional[Session], args: GetPropertyOffersToolInput) -> AgentToolResponse:
    from app.services.real_estate.offer_service import OfferService
    if db is not None:
        db_offers = OfferService.get_active_offers_for_project(db, args.project_identifier)
        if db_offers:
            first_offer = db_offers[0]
            offer_desc = f"{first_offer['offer_title']}"
            if first_offer.get("discount_value"):
                if first_offer.get("discount_type") == "percentage":
                    offer_desc += f", offering {first_offer['discount_value']}% off on {first_offer['price_applicability']}"
                else:
                    offer_desc += f", offering ₹{first_offer['discount_value']:,.0f} off on {first_offer['price_applicability']}"
            if first_offer.get("complimentary_benefit"):
                offer_desc += f" along with {first_offer['complimentary_benefit']}"
            if first_offer.get("valid_until"):
                offer_desc += f", valid until {first_offer['valid_until']}"
            grounding_text = (
                f"There is a confirmed developer offer for {first_offer['property_name']}: {offer_desc}. "
                "Terms and conditions apply."
            )
            return AgentToolResponse(
                tool_name="get_property_offers",
                success=True,
                data={
                    "project_identifier": args.project_identifier,
                    "has_offers": True,
                    "offers": db_offers,
                    "voice_grounding": grounding_text,
                },
                anti_hallucination_guidance="Quote only the confirmed developer offer returned above. Never invent extra discounts.",
            )
    if getattr(settings, "DEMO_DATASET_MODE", False):
        ds = DemoDatasetService.get_instance()
        ident_low = str(args.project_identifier or "").strip().lower()
        cat_tokens = {
            "villa": "villa", "villas": "villa",
            "apartment": "apartment", "apartments": "apartment",
            "residential": "residential", "commercial": "commercial", "industrial": "industrial",
            "all": "all", "any": "all", "offers": "all", "negotiable": "all", "property": "all", "properties": "all",
        }
        matched_scope = next((v for k, v in cat_tokens.items() if k in ident_low.split() or ident_low == k), None)
        project = ds.get_property_details(args.project_identifier) if not matched_scope else None
        if matched_scope:
            scoped_offers = []
            negotiable_projects = []
            for p in ds.projects.values():
                if not ds._is_publishable_project(p):
                    continue
                pt_low = str(p.get("Project_Type") or "").lower()
                pc_low = str(p.get("Primary_Category") or "").lower()
                if matched_scope in {"villa", "apartment"} and matched_scope not in pt_low:
                    continue
                elif matched_scope in {"residential", "commercial", "industrial"} and matched_scope != pc_low:
                    continue
                off_txt = str(p.get("Offer_Details") or "").strip()
                disc_pct = p.get("Offer_Discount_Pct")
                if str(p.get("Price_Negotiable") or "").strip().lower() == "yes":
                    negotiable_projects.append(p.get("Project_Name"))
                if off_txt and "no special price offer" not in off_txt.lower():
                    scoped_offers.append({
                        "property_id": p.get("Project_ID"),
                        "property_name": p.get("Project_Name"),
                        "city": p.get("City"),
                        "offer_title": off_txt,
                        "discount_value": disc_pct,
                        "discount_type": "percentage" if disc_pct else None,
                        "is_indicative_catalog_benefit": True,
                        "verification_status": "Indicative Catalogue Note (not a confirmed developer offer)",
                    })
            if scoped_offers:
                sample_names = ", ".join(f"{o['property_name']} ({o['offer_title']})" for o in scoped_offers[:3])
                return AgentToolResponse(
                    tool_name="get_property_offers",
                    success=True,
                    data={
                        "project_identifier": args.project_identifier,
                        "offer_scope": "category",
                        "is_indicative_catalog_benefit": True,
                        "has_offers": True,
                        "total_offer_projects": len(scoped_offers),
                        "negotiable_count": len(negotiable_projects),
                        "offers": scoped_offers[:10],
                        "voice_grounding": (
                            f"I found {len(scoped_offers)} projects with indicative catalogue benefits "
                            f"(for example: {sample_names}), and {len(negotiable_projects)} listings noted as negotiable. "
                            "These are indicative catalogue notes, not confirmed active developer offers."
                        ),
                    },
                    anti_hallucination_guidance="Distinguish indicative catalogue notes from confirmed developer offers. Never invent extra discounts.",
                )
            return AgentToolResponse(
                tool_name="get_property_offers",
                success=True,
                data={
                    "project_identifier": args.project_identifier,
                    "offer_scope": "category",
                    "has_offers": False,
                    "negotiable_count": len(negotiable_projects),
                    "offers": [],
                    "voice_grounding": (
                        f"No special offers are recorded for {args.project_identifier}, "
                        f"though {len(negotiable_projects)} listings are marked price-negotiable in the catalogue."
                    ),
                },
                anti_hallucination_guidance="Do not invent offers.",
            )
        if not project or project.get("is_demo_preview"):
            return AgentToolResponse(
                tool_name="get_property_offers",
                success=True,
                data={
                    "project_identifier": args.project_identifier,
                    "has_offers": False,
                    "offers": [],
                    "voice_grounding": "I don't have a confirmed offer for this property right now.",
                },
                anti_hallucination_guidance="Only published verified listings can have customer-facing promotional offers. Never fabricate, invent, or imply an offer.",
            )
        if project.get("is_updated_catalog"):
            offer_text = str(project.get("offer_details") or "").strip()
            discount_pct = project.get("offer_discount_pct")
            if offer_text and "no special price offer" not in offer_text.lower():
                offer_item = {
                    "property_id": project["project_id"],
                    "property_name": project["project_name"],
                    "offer_title": offer_text,
                    "discount_value": discount_pct,
                    "discount_type": "percentage" if discount_pct else None,
                }
                return AgentToolResponse(
                    tool_name="get_property_offers",
                    success=True,
                    data={
                        "project_identifier": args.project_identifier,
                        "has_offers": True,
                        "offers": [offer_item],
                        "voice_grounding": f"For {project['project_name']}, the catalog notes: {offer_text}.",
                    },
                    anti_hallucination_guidance="Quote only the returned catalog offer text. Never invent extra discounts or terms.",
                )
            return AgentToolResponse(
                tool_name="get_property_offers",
                success=True,
                data={
                    "project_identifier": args.project_identifier,
                    "has_offers": False,
                    "offers": [],
                    "voice_grounding": f"No special price offer is recorded for {project['project_name']}.",
                },
                anti_hallucination_guidance="Inform the customer that no special offer is recorded. Never invent discounts.",
            )
    offers = OfferService.get_active_offers_for_project(db, args.project_identifier)
    if offers:
        first_offer = offers[0]
        offer_desc = f"{first_offer['offer_title']}"
        if first_offer.get("discount_value"):
            if first_offer.get("discount_type") == "percentage":
                offer_desc += f", offering {first_offer['discount_value']}% off on {first_offer['price_applicability']}"
            else:
                offer_desc += f", offering ₹{first_offer['discount_value']:,.0f} off on {first_offer['price_applicability']}"
        if first_offer.get("complimentary_benefit"):
            offer_desc += f" along with {first_offer['complimentary_benefit']}"
        if first_offer.get("valid_until"):
            offer_desc += f", valid until {first_offer['valid_until']}"

        grounding_text = (
            f"There is a confirmed developer offer for {first_offer['property_name']}: {offer_desc}. "
            "Terms and conditions apply."
        )
        return AgentToolResponse(
            tool_name="get_property_offers",
            success=True,
            data={
                "project_identifier": args.project_identifier,
                "has_offers": True,
                "offers": offers,
                "voice_grounding": grounding_text,
            },
            anti_hallucination_guidance=(
                "Quote only confirmed offers from the returned data. "
                "Mention the offer briefly in one sentence. "
                "Never invent unverified discounts or promotional benefits."
            ),
        )
    else:
        return AgentToolResponse(
            tool_name="get_property_offers",
            success=True,
            data={
                "project_identifier": args.project_identifier,
                "has_offers": False,
                "offers": [],
                "voice_grounding": "I don't have a confirmed offer for this property right now.",
            },
            anti_hallucination_guidance="Inform the customer: 'I don't have a confirmed offer for this property right now.' Never fabricate or guess discounts."
        )


def tool_check_property_availability(db: Session, args: CheckPropertyAvailabilityToolInput) -> AgentToolResponse:
    # 0. Check Demo Mode
    if getattr(settings, "DEMO_DATASET_MODE", False):
        demo_svc = DemoDatasetService.get_instance()
        det = demo_svc.get_property_details(str(args.unit_id))
        if det:
            return AgentToolResponse(
                tool_name="check_property_availability",
                success=True,
                data={
                    "unit_id": str(args.unit_id),
                    "property_name": det["project_name"],
                    "status": "available",
                    "is_demo_mode": True,
                    "message": f"Units at {det['project_name']} are currently open for booking and site visits.",
                },
                anti_hallucination_guidance="Inform the customer of unit availability in demo mode."
            )

    try:
        parsed_uuid = uuid.UUID(str(args.unit_id))
    except (ValueError, TypeError):
        return AgentToolResponse(
            tool_name="check_property_availability",
            success=False,
            error_message=f"Property {args.unit_id} not found in inventory records.",
        )
    report = check_unit_availability(db=db, unit_id=parsed_uuid)
    return AgentToolResponse(
        tool_name="check_property_availability",
        success=True,
        data=report.model_dump(),
        anti_hallucination_guidance="Never assume availability. If status is not 'available', inform the customer honestly that the unit is not open for booking."
    )
    return AgentToolResponse(
        tool_name="check_property_availability",
        success=True,
        data=report.model_dump(),
        anti_hallucination_guidance="Never assume availability. If status is not 'available', inform the customer honestly that the unit is not open for booking."
    )


def tool_extract_requirements(db: Session, args: ExtractRequirementsToolInput) -> AgentToolResponse:
    extracted = extract_requirements_from_text(
        user_utterance=args.customer_utterance,
        existing_requirements=args.existing_requirements
    )
    return AgentToolResponse(
        tool_name="extract_requirements",
        success=True,
        data=extracted.model_dump(),
        anti_hallucination_guidance="If 'missing_fields' is non-empty, use 'clarification_prompt' to ask the customer for the missing criteria before concluding the search."
    )


def tool_create_lead(db: Session, args: CreateLeadToolInput) -> AgentToolResponse:
    lead_input = CreateLeadInput(
        full_name=args.full_name,
        phone=args.phone,
        email=args.email,
        project_id=args.project_id,
        requirements=args.requirements,
        initial_notes=args.notes,
    )
    created_lead = create_customer_lead(db, lead_input)
    return AgentToolResponse(
        tool_name="create_lead",
        success=True,
        data=created_lead.model_dump(),
        anti_hallucination_guidance="Customer profile and qualified lead successfully created in CRM database."
    )


def tool_update_lead(db: Session, args: UpdateLeadToolInput) -> AgentToolResponse:
    try:
        update_input = UpdateLeadInput(
            lead_id=args.lead_id,
            preferred_config=args.preferred_config,
            budget_min=args.budget_min,
            budget_max=args.budget_max,
            preferred_location=args.preferred_location,
            qualification_status=args.qualification_status,
            lead_priority=args.lead_priority,
            append_notes=args.append_notes,
        )
        updated = update_customer_lead(db, update_input)
        return AgentToolResponse(
            tool_name="update_lead",
            success=True,
            data=updated.model_dump(),
        )
    except ValueError as exc:
        return AgentToolResponse(
            tool_name="update_lead",
            success=False,
            error_message=str(exc)
        )


def tool_calculate_lead_priority(db: Session, args: CalculateLeadPriorityToolInput) -> AgentToolResponse:
    evaluation = calculate_lead_priority(
        requirements=args.requirements,
        has_scheduled_visit=args.has_scheduled_visit,
        is_preapproved_loan_or_cash=args.is_preapproved_loan_or_cash,
    )
    return AgentToolResponse(
        tool_name="calculate_lead_priority",
        success=True,
        data=evaluation.model_dump(),
    )


STANDARD_VISIT_SLOTS = [
    "10:00 AM - 11:00 AM",
    "11:30 AM - 12:30 PM",
    "02:00 PM - 03:00 PM",
    "03:30 PM - 04:30 PM",
    "05:00 PM - 06:00 PM",
]


DEV_DIGIT_MAP = str.maketrans("०१२३४५६७८९", "0123456789")


def _parse_visit_date(date_val: Any) -> date:
    """Parses relative ('today', 'tomorrow', 'day after tomorrow', 'Saturday', 'आज', 'कल', 'परसों', 'रविवार') or formatted date string."""
    now_ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    base_date = now_ist.date()
    if not date_val:
        return base_date + timedelta(days=1)

    if isinstance(date_val, date) and not isinstance(date_val, datetime):
        return date_val
    if isinstance(date_val, datetime):
        return date_val.date()

    raw = str(date_val).strip().lower().translate(DEV_DIGIT_MAP)

    # Hindi & English relative day terms
    if "today" in raw or "आज" in raw:
        return base_date
    if "day after tomorrow" in raw or "day after" in raw or "परसों" in raw or "parso" in raw:
        return base_date + timedelta(days=2)
    if "tomorrow" in raw or "कल" in raw or "kal" in raw:
        return base_date + timedelta(days=1)
    if "अगले हफ्ते" in raw or "next week" in raw:
        return base_date + timedelta(days=7)

    # Weekdays in English & Hindi
    weekday_map = [
        (["monday", "सोमवार", "somwar"], 0),
        (["tuesday", "मंगलवार", "mangalwar"], 1),
        (["wednesday", "बुधवार", "budhwar"], 2),
        (["thursday", "गुरुवार", "बृहस्पतिवार", "वीरवार", "guruwar"], 3),
        (["friday", "शुक्रवार", "shukrawar"], 4),
        (["saturday", "शनिवार", "सनीवार", "shaniwar"], 5),
        (["sunday", "रविवार", "इतवार", "raviwar", "itwar"], 6),
    ]
    for names, idx in weekday_map:
        if any(name in raw for name in names):
            current_wd = base_date.weekday()
            days_ahead = (idx - current_wd) % 7
            if days_ahead == 0:
                days_ahead = 7
            return base_date + timedelta(days=days_ahead)

    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            pass

    m = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", raw)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    return base_date + timedelta(days=1)


def _format_time_slot(raw_time: Optional[str]) -> str:
    """Use the authoritative appointment time formatter."""
    from app.services.real_estate.appointment_booking_service import (
        normalize_visit_time_slot,
    )

    return normalize_visit_time_slot(raw_time)


def tool_check_visit_slots(db: Session, args: CheckVisitSlotsToolInput) -> AgentToolResponse:
    """Checks real available visiting slots for a property and date from the appointments table."""
    project_identifier = str(
        getattr(args, "project_identifier", None)
        or getattr(args, "project_id", None)
        or ""
    ).strip()
    demo_svc = DemoDatasetService.get_instance()
    details = demo_svc.get_property_details(project_identifier) if project_identifier else None
    if db is not None and (details or project_identifier):
        from sqlalchemy import or_
        from app.models.appointment import Appointment
        from app.services.real_estate.appointment_booking_service import STANDARD_SLOTS, ensure_appointment_schema
        ensure_appointment_schema(db)
        proj_id = details["project_id"] if details else project_identifier
        proj_name = details["project_name"] if details else project_identifier
        target_d = _parse_visit_date(args.visit_date or args.target_date or "tomorrow")
        from app.services.real_estate.appointment_booking_service import (
            get_calendar_availability,
        )

        calendar = get_calendar_availability(
            db,
            proj_id,
            target_d,
            requested_time=getattr(args, "requested_time", None),
        )

        avail = calendar["available_slots"]
        booked = calendar["booked_slots"]
        return AgentToolResponse(
            tool_name="check_visit_slots",
            success=True,
            data={
                "availability_verified": True,
                "project_id": proj_id,
                "project_name": proj_name,
                "visit_date": target_d.isoformat(),
                "total_available_slots": len(avail),
                "available_slots": avail,
                "booked_slots": list(booked),
                "requested_slot": calendar["requested_slot"],
                "requested_slot_available": calendar["requested_slot_available"],
                "voice_summary": (
                    f"Available slots for {proj_name} on {target_d.isoformat()} are: {', '.join(avail)}."
                    if avail else f"No slots are available for {proj_name} on {target_d.isoformat()}. Would you like another date?"
                ),
            },
            anti_hallucination_guidance="Quote only the returned available_slots. Never invent unavailable slots.",
        )

    if db is None and getattr(settings, "DEMO_DATASET_MODE", False):
        if details:
            return AgentToolResponse(
                tool_name="check_visit_slots",
                success=True,
                data={
                    "availability_verified": False,
                    "total_available_slots": 0,
                    "available_slots": [],
                    "voice_summary": (
                        "I don't have verified visiting hours or slot availability for this property. "
                        "What date and time would you prefer? Your request would remain unconfirmed."
                    ),
                },
                anti_hallucination_guidance=(
                    "Do not claim site availability, operating hours, or a booking. Ask for the customer's "
                    "preferred date and time and clearly say the request is unconfirmed."
                ),
            )
    return AgentToolResponse(
        tool_name="check_visit_slots",
        success=False,
        error_message="The requested project could not be verified.",
        anti_hallucination_guidance="Do not claim that a project or visit schedule exists.",
    )


def tool_book_site_visit(db: Session, args: BookSiteVisitToolInput) -> AgentToolResponse:
    """Return an unconfirmed request only; no verified visit calendar is configured."""
    demo_svc = DemoDatasetService.get_instance()
    ident = str(args.property_name or getattr(args, "project_identifier", None) or args.project_id or "").strip()
    proj_details = demo_svc.get_property_details(ident) if ident else None
    if proj_details:
        if (
            getattr(settings, "DEMO_DATASET_MODE", False)
            and (
                str(proj_details.get("verification_status") or "").lower() != "verified"
                or proj_details.get("publish_to_ai") is not True
            )
        ):
            return AgentToolResponse(
                tool_name="book_site_visit",
                success=False,
                error_message="This preview is not a published listing, so a site visit cannot be booked.",
            )
        project_id = proj_details["project_id"]
        project_name = proj_details["project_name"]
    elif ident:
        try:
            project_uuid = uuid.UUID(str(ident))
            project = db.get(Project, project_uuid) if db is not None else None
        except (ValueError, TypeError, AttributeError):
            project = None
        if project is not None:
            project_id = str(project.id)
            project_name = project.name
        elif not getattr(settings, "DEMO_DATASET_MODE", False):
            project_id = ident
            project_name = ident
        else:
            return AgentToolResponse(
                tool_name="book_site_visit",
                success=False,
                error_message="Please select a published property before requesting a site visit.",
            )
    else:
        return AgentToolResponse(
            tool_name="book_site_visit",
            success=False,
            error_message="Please select a published property before requesting a site visit.",
        )

    requested_date = args.visit_date or args.scheduled_start
    requested_time = args.visit_time
    if not requested_time and args.scheduled_start:
        try:
            parsed_start = (
                args.scheduled_start
                if isinstance(args.scheduled_start, datetime)
                else datetime.fromisoformat(str(args.scheduled_start))
            )
            requested_time = parsed_start.strftime("%I:%M %p")
        except (TypeError, ValueError):
            pass

    if requested_time:
        try:
            parsed_time = datetime.strptime(str(requested_time).strip(), "%I:%M %p")
            if not (9 <= parsed_time.hour < 18):
                return AgentToolResponse(
                    tool_name="book_site_visit",
                    success=False,
                    error_message="The requested time is outside operating hours (09:00 AM to 06:00 PM).",
                    anti_hallucination_guidance="Do not confirm or pretend to save a visit outside operating hours.",
                )
        except ValueError:
            pass

    if not requested_date or not requested_time:
        return AgentToolResponse(
            tool_name="book_site_visit",
            success=True,
            data={
                "saved": False,
                "booking_confirmed": False,
                "status": "unconfirmed_request",
                "project_id": project_id,
                "project_name": project_name,
                "message": "What date and time would you prefer? Your site visit request is unconfirmed.",
            },
            anti_hallucination_guidance=(
                "Ask for the customer's preferred date and time. Clearly state that no visit has been booked or confirmed."
            ),
        )

    requested_date_obj = _parse_visit_date(requested_date)
    requested_date_value = requested_date_obj.isoformat()
    if db is not None and not getattr(settings, "DRY_RUN_TEST_MODE", False):
        from app.services.real_estate.appointment_booking_service import book_appointment
        cust_uuid = None
        if args.customer_id:
            try:
                cust_uuid = uuid.UUID(str(args.customer_id))
            except (ValueError, TypeError):
                cust_uuid = None
        cust_name = str(args.customer_name or "").strip() or "Verified Customer"
        try:
            appt = book_appointment(
                db,
                customer_name=cust_name,
                property_name=project_name,
                visit_date=requested_date_obj,
                visit_time=str(requested_time),
                project_id=project_id,
                customer_id=cust_uuid,
                contact_number=args.contact_number,
                city=proj_details.get("city") if proj_details else None,
                property_address=proj_details.get("full_address") if proj_details else None,
                appointment_type=args.appointment_type or "In-Person Site Visit",
                booking_source="AI Voice",
                conversation_id=args.conversation_id,
                customer_notes=args.customer_notes,
                assigned_agent=args.assigned_agent_name,
                idempotency_key=args.idempotency_key,
            )
            consultant_name = (
                (proj_details.get("consultant_name") or proj_details.get("developer_name"))
                if proj_details else None
            )
            assigned_advisor = appt.assigned_agent
            advisor_status = (
                f"Assigned site visit advisor: {assigned_advisor}"
                if assigned_advisor
                else "No specific site visit advisor has been assigned to this appointment yet."
            )
            consultant_note = (
                f" Property consultant listed for {appt.property_name}: {consultant_name}."
                if consultant_name and consultant_name != assigned_advisor
                else ""
            )
            return AgentToolResponse(
                tool_name="book_site_visit",
                success=True,
                data={
                    "saved": True,
                    "booking_confirmed": True,
                    "status": appt.booking_status,
                    "visit_id": str(appt.id),
                    "visiting_id": appt.visiting_id,
                    "project_id": appt.project_id,
                    "property_name": appt.property_name,
                    "project_name": appt.property_name,
                    "property_address": appt.property_address,
                    "city": appt.city,
                    "customer_name": appt.customer_name,
                    "contact_number": appt.contact_number,
                    "customer_email": args.customer_email,
                    "appointment_type": appt.appointment_type,
                    "visit_date": appt.visit_date.isoformat(),
                    "visit_time": appt.visit_time,
                    "assigned_agent": assigned_advisor,
                    "property_consultant": consultant_name,
                    "advisor_status": advisor_status,
                    "voice_grounding": (
                        f"Your visit to {appt.property_name} is confirmed for {appt.visit_date.isoformat()} "
                        f"at {appt.visit_time}. Your Visiting ID is {appt.visiting_id}. "
                        f"{advisor_status}{consultant_note}"
                    ),
                },
                anti_hallucination_guidance=(
                    f"Speak the exact Visiting ID '{appt.visiting_id}' and confirmed date/time returned by the backend. "
                    "Only name an assigned site visit advisor if assigned_agent is present; otherwise accurately state that no advisor has been assigned yet and do not confuse the property consultant with the assigned advisor."
                ),
            )
        except ValueError as exc:
            return AgentToolResponse(
                tool_name="book_site_visit",
                success=False,
                error_message=str(exc),
                data={"saved": False, "booking_confirmed": False},
                anti_hallucination_guidance="Booking failed due to duplicate/conflict. Never claim the booking succeeded.",
            )

    if not getattr(settings, "DRY_RUN_TEST_MODE", False):
        return AgentToolResponse(
            tool_name="book_site_visit",
            success=True,
            data={
                "saved": False,
                "booking_confirmed": False,
                "status": "unconfirmed_request",
                "project_id": project_id,
                "project_name": project_name,
                "requested_date": requested_date_value,
                "requested_time": str(requested_time),
                "message": "Your preferred date and time are recorded as an unconfirmed request. Visiting hours and availability are not verified, so nothing has been booked.",
            },
            anti_hallucination_guidance=(
                "Do not claim the request is booked. State that it is unconfirmed because schedule availability is not verified."
            ),
        )

    return AgentToolResponse(
        tool_name="book_site_visit",
        success=True,
        data={
            "simulated": True,
            "saved": False,
            "booking_confirmed": False,
            "status": "unconfirmed_request",
            "project_id": project_id,
            "project_name": project_name,
            "visit_date": requested_date_value,
            "visit_time": str(requested_time),
            "message": "This is a dry-run request only. Visiting hours and availability are not verified; nothing has been booked or confirmed.",
        },
        anti_hallucination_guidance=(
            "Clearly state that this is a dry-run request only and is not saved or confirmed."
        ),
    )


def tool_show_property_images(db: Session, args: ShowPropertyImagesToolInput) -> AgentToolResponse:
    demo_svc = DemoDatasetService.get_instance()
    ident = str(args.project_id or args.project_name or "").strip()
    if not ident:
        return AgentToolResponse(tool_name="show_property_images", success=False,
                                 error_message="Please select a property ID before requesting photographs.")
    if ident not in demo_svc.projects:
        conf = demo_svc.resolve_property_with_confidence(ident)
        if conf.get("status") == "resolved" and conf.get("project_id"):
            ident = conf["project_id"]
        elif conf.get("status") == "ambiguous":
            cand_names = [c["project_name"] for c in (conf.get("candidates") or [])[:3] if c.get("project_name")]
            return AgentToolResponse(
                tool_name="show_property_images",
                success=False,
                error_message=(
                    f"Multiple properties match '{ident}': {', '.join(cand_names)}. "
                    "Please clarify which property you mean."
                    if cand_names
                    else f"Multiple properties match '{ident}'. Please clarify the exact property name."
                ),
            )
    res = demo_svc.get_property_images(ident, image_filter=getattr(args, "image_filter", None))
    if not res.get("success"):
        return AgentToolResponse(tool_name="show_property_images", success=False,
                                 error_message=res.get("message") or f"No photos found for {ident}")
    proj_name = res.get("project_name") or ident
    if not res.get("has_images"):
        unavail_msg = res.get("unavailable_reason") or res.get("message") or f"No matching images are currently available for {proj_name}."
        return AgentToolResponse(
            tool_name="show_property_images",
            success=True,
            data=res,
            anti_hallucination_guidance=(
                f"{unavail_msg} Explain clearly to the customer that those images are not available, "
                "and NEVER claim that any images were displayed or substitute unrelated photos."
            ),
        )
    intent_code = str(res.get("image_intent") or "").upper()
    spoken_map = {
        "EXTERIOR": "Here are the exterior views.",
        "INTERIOR": "Here are the interior views.",
        "EXTERIOR_AND_INTERIOR": "Here are the interior and exterior reference photos.",
        "FRONT_ELEVATION_EXTERIOR_AND_INTERIOR": "Here are the front elevation, exterior, and interior reference photos.",
        "FRONT_ELEVATION_AND_INTERIOR": "Here are the front elevation and interior photos.",
        "FRONT_ELEVATION_AND_EXTERIOR": "Here are the front elevation and exterior photos.",
        "EXTERIOR_AND_AMENITIES": "Here are the exterior and amenity photos.",
        "FRONT_ELEVATION_AND_AMENITIES": "Here are the front elevation and amenity photos.",
        "INTERIOR_AND_AMENITIES": "Here are the interior and amenity photos.",
        "ALL_IMAGES_EXPLICIT": "Here are all the available reference photos.",
        "OTHER_AMENITY": "Here are the available amenity photos.",
        "SWIMMING_POOL": "Here are the available amenity photos.",
        "GYM": "Here are the available amenity photos.",
        "PARKING": "Here are the available amenity photos.",
        "CLUBHOUSE": "Here are the available amenity photos.",
    }
    if (res.get("missing_requested_amenities") or res.get("missing_requested_categories")) and res.get("message"):
        spoken_line = str(res["message"])
    else:
        spoken_line = spoken_map.get(intent_code, "Here are the reference photos.")
    return AgentToolResponse(
        tool_name="show_property_images", success=True, data=res,
        anti_hallucination_guidance=(
            f"Say concisely: '{spoken_line}' Do not append unnecessary follow-up questions. "
            "Never read image URLs aloud, and never claim reference photos are verified actual-property photographs."
        ),
    )


def tool_get_dataset_summary(db: Session, args: GetDatasetSummaryToolInput) -> AgentToolResponse:
    demo_svc = DemoDatasetService.get_instance()
    res = demo_svc.get_dataset_summary(city_filter=args.city)
    return AgentToolResponse(
        tool_name="get_dataset_summary", success=res.get("success", True), data=res,
        anti_hallucination_guidance="Answer strictly using the counts and voice_summary in the data.",
    )


def tool_reschedule_site_visit(db: Session, args: RescheduleSiteVisitToolInput) -> AgentToolResponse:
    ident = str(args.visiting_id or args.visit_id or "").strip()
    if db is not None and ident:
        from app.services.real_estate.appointment_booking_service import reschedule_appointment_record
        cust_uuid = None
        if args.customer_id:
            try:
                cust_uuid = uuid.UUID(str(args.customer_id))
            except (ValueError, TypeError):
                cust_uuid = None
        new_date_obj = (
            args.new_scheduled_start.date()
            if args.new_scheduled_start
            else _parse_visit_date(args.new_visit_date or "tomorrow")
        )
        new_time_str = (
            args.new_visit_time
            or (args.new_scheduled_start.strftime("%I:%M %p") if args.new_scheduled_start else "10:00 AM - 11:00 AM")
        )
        try:
            appt = reschedule_appointment_record(
                db,
                identifier=ident,
                new_visit_date=new_date_obj,
                new_visit_time=new_time_str,
                customer_id=cust_uuid,
                reschedule_reason=args.reschedule_reason,
            )
            return AgentToolResponse(
                tool_name="reschedule_site_visit",
                success=True,
                data={
                    "saved": True,
                    "reschedule_confirmed": True,
                    "status": appt.booking_status,
                    "visit_id": str(appt.id),
                    "visiting_id": appt.visiting_id,
                    "property_name": appt.property_name,
                    "visit_date": appt.visit_date.isoformat(),
                    "visit_time": appt.visit_time,
                    "voice_grounding": (
                        f"Your visit to {appt.property_name} has been rescheduled to {appt.visit_date.isoformat()} "
                        f"at {appt.visit_time}. Your Visiting ID remains {appt.visiting_id}."
                    ),
                },
                anti_hallucination_guidance=f"Confirm the rescheduled date/time and state that Visiting ID remains {appt.visiting_id}.",
            )
        except (ValueError, PermissionError) as exc:
            return AgentToolResponse(
                tool_name="reschedule_site_visit",
                success=False,
                error_message=str(exc),
                data={"saved": False, "reschedule_confirmed": False},
                anti_hallucination_guidance="Rescheduling failed. Never claim the appointment was rescheduled.",
            )

    return AgentToolResponse(
        tool_name="reschedule_site_visit",
        success=False,
        error_message="The requested visit could not be found.",
        anti_hallucination_guidance="Do not claim that an appointment exists or was rescheduled.",
    )


def tool_cancel_site_visit(db: Session, args: CancelSiteVisitToolInput) -> AgentToolResponse:
    ident = str(args.visiting_id or args.visit_id or "").strip()
    if db is not None and ident:
        from app.services.real_estate.appointment_booking_service import cancel_appointment_record, find_appointment_by_identifier
        cust_uuid = None
        if args.customer_id:
            try:
                cust_uuid = uuid.UUID(str(args.customer_id))
            except (ValueError, TypeError):
                cust_uuid = None
        if find_appointment_by_identifier(db, ident) is not None:
            try:
                appt = cancel_appointment_record(
                    db,
                    identifier=ident,
                    customer_id=cust_uuid,
                    reason=args.cancellation_reason,
                )
                return AgentToolResponse(
                    tool_name="cancel_site_visit",
                    success=True,
                    data={
                        "saved": True,
                        "cancellation_confirmed": True,
                        "status": appt.booking_status,
                        "visit_id": str(appt.id),
                        "visiting_id": appt.visiting_id,
                        "property_name": appt.property_name,
                        "voice_grounding": f"Your visit {appt.visiting_id} to {appt.property_name} has been cancelled.",
                    },
                    anti_hallucination_guidance=f"Confirm cancellation of Visiting ID {appt.visiting_id}.",
                )
            except (ValueError, PermissionError) as exc:
                return AgentToolResponse(
                    tool_name="cancel_site_visit",
                    success=False,
                    error_message=str(exc),
                    data={"saved": False, "cancellation_confirmed": False},
                    anti_hallucination_guidance="Cancellation failed. Never claim the appointment was cancelled.",
                )
    return AgentToolResponse(
        tool_name="cancel_site_visit",
        success=False,
        error_message="The requested appointment could not be found.",
        data={"saved": False, "cancellation_confirmed": False},
        anti_hallucination_guidance="Only appointments in the authoritative appointments table can be cancelled.",
    )


def tool_transfer_to_human(db: Session, args: TransferToHumanToolInput) -> AgentToolResponse:
    """Record an internal request atomically; do not claim external notification."""
    handoff_ticket_id = f"HANDOFF-{uuid.uuid4().hex[:8].upper()}"
    now = datetime.now(timezone.utc)
    try:
        if args.customer_id:
            latest_lead = db.execute(
                select(Lead).where(Lead.customer_id == args.customer_id).order_by(Lead.created_at.desc())
            ).scalars().first()
            if latest_lead:
                latest_lead.lead_priority = "urgent"
                latest_lead.notes = (latest_lead.notes or "") + f"\n[{now.isoformat()}] Human handoff request queued: {args.reason} ({args.department})"
        db.add(AuditLog(
            user_role="voice_agent",
            action="HUMAN_HANDOFF_REQUEST_QUEUED",
            resource_type="customer",
            resource_id=str(args.customer_id or args.customer_phone or "anonymous"),
            meta_info={
                "ticket_id": handoff_ticket_id,
                "reason": args.reason,
                "department": args.department,
                "summary": args.conversation_summary,
                "telephony_bridged": False,
                "notification_sent": False,
                "handover_type": "request_queue",
            },
            timestamp=now,
        ))
        db.commit()
    except Exception:
        db.rollback()
        return AgentToolResponse(
            tool_name="transfer_to_human", success=False,
            error_message="The handoff request could not be saved.",
            data={"saved": False, "notification_sent": False, "telephony_bridged": False},
        )
    return AgentToolResponse(
        tool_name="transfer_to_human", success=True,
        data={
            "handoff_ticket_id": handoff_ticket_id,
            "status": "handoff_request_queued",
            "saved": True,
            "notification_sent": False,
            "telephony_bridged": False,
            "department": args.department,
            "customer_message": (
                f"I have recorded your request for our {args.department} team "
                f"(Ticket #{handoff_ticket_id}). A notification or callback has not been confirmed."
            ),
        },
        anti_hallucination_guidance=(
            "State only that the internal request was recorded with its ticket number. "
            "Do not claim that anyone was notified, a callback is guaranteed, or a telephone call is connected."
        ),
    )


def tool_query_active_dataset(db: Session, args: QueryActiveDatasetToolInput) -> AgentToolResponse:
    """
    Direct dynamic retrieval tool across the active real estate dataset.
    Answers developer, project, configuration, location, amenities, and FAQ questions.
    """
    # 1. Check if an active dynamic dataset is configured in the database
    active_ds = get_active_dataset(db) if db is not None else None
    if active_ds and "brainmagic real estate" not in (active_ds.name or "").lower():
        query_str = args.query
        if args.developer and args.developer.lower() not in query_str.lower():
            query_str = f"{args.developer} {query_str}"
        if args.city and args.city.lower() not in query_str.lower():
            query_str = f"{query_str} in {args.city}"
        if args.configuration and args.configuration.lower() not in query_str.lower():
            query_str = f"{query_str} {args.configuration}"

        res = query_dynamic_dataset(db, query_str.strip(), limit=args.limit)
        return AgentToolResponse(
            tool_name="query_active_dataset",
            success=True,
            data=res,
            anti_hallucination_guidance=(
                "Answer using only the returned property details. "
                "If a detail (such as price, floor plan, or possession status) is missing, "
                "say it is unavailable and offer to connect them with a specialist."
            ),
        )

    # 2. Check Demo Mode
    if getattr(settings, "DEMO_DATASET_MODE", False):
        demo_svc = DemoDatasetService.get_instance()
        query_low = str(args.query or "").lower()
        is_category_discovery = any(
            phrase in query_low
            for phrase in (
                "what types of properties",
                "what kind of properties",
                "types of properties",
                "property types",
                "property categories",
                "categories",
                "what do you have",
            )
        )
        if is_category_discovery and not args.city and not args.configuration:
            cat_catalog = demo_svc.get_property_category_catalog()
            return AgentToolResponse(
                tool_name="query_active_dataset",
                success=True,
                data={
                    "is_demo_mode": True,
                    "dataset_grounded": True,
                    "supported_categories": cat_catalog["supported_categories"],
                    "category_catalog": cat_catalog["categories"],
                    "voice_grounding": cat_catalog["voice_summary"],
                },
                anti_hallucination_guidance=(
                    "Briefly summarize the supported property categories from supported_categories without inventing unverified inventory or exposing internal counts."
                ),
            )
        bhk_val, clean_prop_type = _extract_bhk_and_clean_property_type(
            args.configuration,
            None,
        )
        if bhk_val is None:
            bhk_val = _parse_bhk_from_text(args.query)
        clean_city = _normalize_optional_location(args.city) or _infer_city_from_text(args.query)
        wants_all = any(tok in query_low for tok in ("all verified", "all property", "all properties", "all projects", "list everything"))
        has_property_search_intent = any([
            clean_city is not None,
            args.developer is not None,
            bhk_val is not None,
            wants_all,
            any(tok in query_low for tok in ("properties", "projects", "available in", "prefer ", "show me")),
        ])

        if has_property_search_intent:
            search_limit = len(demo_svc.projects)
            demo_matches = demo_svc.search_properties(
                city=clean_city,
                developer=args.developer,
                property_type=clean_prop_type,
                bhk=bhk_val,
                limit=search_limit,
                include_unverified_preview=demo_svc._development_preview_enabled(),
            )
            if demo_matches:
                voice_lines = []
                for p in demo_matches[:3]:
                    voice_lines.append(
                        f"{p['project_name']} in {p['locality']}, {p['city']}. {p['spoken_price_script']}"
                    )
                return AgentToolResponse(
                    tool_name="query_active_dataset",
                    success=True,
                    data={
                        "is_demo_mode": True,
                        "dataset_grounded": True,
                        "dataset_name": "BrainMagic_RealEstate_Updated",
                        "total_matches": len(demo_matches),
                        "total_exact_matches": len(demo_matches),
                        "displayed_count": len(demo_matches if wants_all else demo_matches[:3]),
                        "all_matches": demo_matches,
                        "price_summary": _calculate_catalog_price_summary(demo_matches),
                        "show_all": wants_all,
                        "exact_matches": demo_matches[:3] if not wants_all else demo_matches,
                        "properties": demo_matches[:3] if not wants_all else demo_matches,
                        "voice_grounding": " ".join(voice_lines),
                    },
                    anti_hallucination_guidance=(
                        "Present at most 1 to 3 properties concisely in natural Indian English without repeating the property list or adding unnecessary follow-up questions. "
                        "Only expand when requested. Never invent property details or prices."
                    ),
                )

        # Fallback: Check for matching FAQs
        faq_matches = demo_svc.search_faqs(args.query, limit=args.limit)
        if faq_matches:
            top_faq = faq_matches[0]
            return AgentToolResponse(
                tool_name="query_active_dataset",
                success=True,
                data={
                    "is_demo_mode": True,
                    "faq_found": True,
                    "question": top_faq.get("question"),
                    "answer": top_faq.get("answer"),
                    "category": top_faq.get("category"),
                    "faq_matches": faq_matches,
                },
                anti_hallucination_guidance="Answer the customer's question directly and concisely using the verified FAQ answer.",
            )

        if has_property_search_intent or db is None:
            return AgentToolResponse(
                tool_name="query_active_dataset",
                success=True,
                data={
                    "is_demo_mode": True,
                    "faq_found": False,
                    "dataset_grounded": True,
                    "dataset_name": "BrainMagic_RealEstate_Updated",
                    "total_matches": 0,
                    "exact_matches": [],
                    "properties": [],
                    "voice_grounding": (
                        f"I don't currently have any published, verified listings"
                        f"{f' in {clean_city}' if clean_city else ''}. "
                        "Would you like to try another location or preference?"
                        if has_property_search_intent else
                        "That detail is not recorded in the current catalog. I can connect you with a property specialist to confirm it."
                    ),
                },
                anti_hallucination_guidance="Zero verified matches found. Never invent unlisted properties or unrecorded details.",
            )

    query_str = args.query
    if args.developer and args.developer.lower() not in query_str.lower():
        query_str = f"{args.developer} {query_str}"
    if args.city and args.city.lower() not in query_str.lower():
        query_str = f"{query_str} in {args.city}"
    if args.configuration and args.configuration.lower() not in query_str.lower():
        query_str = f"{query_str} {args.configuration}"

    res = query_dynamic_dataset(db, query_str.strip(), limit=args.limit)
    return AgentToolResponse(
        tool_name="query_active_dataset",
        success=True,
        data=res,
        anti_hallucination_guidance=(
            "Answer the customer's question using only the returned property details. "
            "If a detail (such as price, floor plan, or possession status) is null or unstated in the record, "
            "say it is unavailable and offer to connect them with a specialist."
        ),
    )



def _calculate_catalog_price_summary(properties):
    """Calculate price extremes from the complete filtered inventory."""
    from decimal import Decimal, InvalidOperation

    priced = []

    for prop in properties:

        if prop.get("price_for_requested_bhk") is False:
            continue

        try:
            price = Decimal(str(prop.get("price")))

            if not price.is_finite() or price <= 0:
                continue

        except (InvalidOperation, ValueError, TypeError):
            continue

        priced.append((price, prop))

    def compact(item):

        price, prop = item

        return {
            "project_id": prop.get("project_id"),
            "project_name": prop.get("project_name"),
            "city": prop.get("city"),
            "locality": prop.get("locality"),
            "featured_bhk": prop.get("featured_bhk"),
            "property_type": prop.get("project_type"),
            "area_sqft": prop.get("area_sqft"),
            "price_inr": float(price),
            "price_formatted": prop.get("price_formatted"),
            "spoken_price_script": prop.get("spoken_price_script"),
            "data_status": prop.get("data_status"),
        }

    result = {
        "total_matching_properties": len(properties),
        "priced_properties": len(priced),
        "unpriced_properties": len(properties) - len(priced),
        "highest_price": None,
        "lowest_price": None,
    }

    if priced:

        highest = max(priced, key=lambda item: item[0])
        lowest = min(priced, key=lambda item: item[0])

        result["highest_price"] = compact(highest)
        result["lowest_price"] = compact(lowest)

    return result


def tool_query_business_dataset(db: Session, args: QueryBusinessDatasetToolInput) -> AgentToolResponse:
    """
    Universal tool execution for querying any structured business dataset dynamically.
    Enforces tenant isolation, whitelisted field validation, and anti-hallucination.
    """
    if args.read_plan is not None:
        from app.services.dataset.read_plan import execute_read_plan
        return execute_read_plan(db, args)
    active_ds = get_active_dataset(db, company_id=args.company_id) if db is not None else None
    # Explicit dataset selections must pass the tenant/schema checks in universal retrieval.
    # Do not intercept them with a shared demo catalogue.
    if args.company_id is None and not args.dataset_id and (not active_ds or "brainmagic real estate" in (active_ds.name or "").lower()) and getattr(settings, "DEMO_DATASET_MODE", False):
        if args.retrieval_mode != "keyword":
            return AgentToolResponse(tool_name="query_business_dataset", success=False,
                error_message="Vector search requires an approved published dataset; use standard property search for the demo catalogue.")
        demo_svc = DemoDatasetService.get_instance()
        filters = dict(args.filters or {})
        raw_city = _normalize_optional_location(
            filters.get("city") or filters.get("City") or _infer_city_from_text(args.query)
        )
        raw_bhk = _parse_bhk_from_text(
            str(filters.get("bhk") or filters.get("BHK") or filters.get("configuration") or filters.get("Configuration") or args.query or "")
        )
        raw_dev = filters.get("developer") or filters.get("Developer_Name")
        raw_proj = filters.get("project_name") or filters.get("Project_Name")
        query_low = str(args.query or "").lower()
        wants_all = any(tok in query_low for tok in ("all verified", "all property", "all properties", "all projects", "list everything"))
        search_limit = len(demo_svc.projects)
        demo_matches = demo_svc.search_properties(
            city=raw_city,
            project_name=raw_proj,
            developer=raw_dev,
            bhk=raw_bhk,
            limit=search_limit,
            include_unverified_preview=demo_svc._development_preview_enabled(),
        )
        shown = demo_matches if wants_all else demo_matches[:3]
        voice_lines = [
            f"{p['project_name']} in {p['locality']}, {p['city']}. {p['spoken_price_script']}"
            for p in shown[:3]
        ]
        return AgentToolResponse(
            tool_name="query_business_dataset",
            success=True,
            data={
                "is_demo_mode": True,
                "found": bool(shown),
                "dataset_grounded": True,
                "dataset_name": "BrainMagic_RealEstate_Updated",
                "total_matches": len(demo_matches),
                "records": shown,
                "total_exact_matches": len(demo_matches),
                "displayed_count": len(shown),
                "all_matches": demo_matches,
                "price_summary": _calculate_catalog_price_summary(demo_matches),
                "show_all": wants_all,
                "exact_matches": shown,
                "properties": shown,
                "voice_grounding": (
                    " ".join(voice_lines)
                    if shown
                    else f"I don't currently have any published, verified listings{f' in {raw_city}' if raw_city else ''}. Would you like to try another preference?"
                ),
            },
            anti_hallucination_guidance=(
                "Answer the customer's question strictly using the returned verified dataset values. "
                "Never invent specifications, prices, or options not present in the returned attributes."
            ),
        )

    try:
        res = query_universal_dataset(
            db=db,
            query_text=args.query,
            filters=args.filters,
            sort_by=args.sort_by,
            sort_order=args.sort_order or "asc",
            limit=args.limit,
            intent=args.intent or "search",
            aggregate_field=args.aggregate_field,
            aggregate_op=args.aggregate_op,
            record_identifiers=args.record_identifiers,
            conversation_context=args.conversation_context,
            company_id=args.company_id,
            dataset_id=args.dataset_id,
            retrieval_mode=args.retrieval_mode,
        )
        return AgentToolResponse(
            tool_name="query_business_dataset",
            success=True,
            data=res,
            anti_hallucination_guidance=(
                "Answer the customer's question strictly using the returned verified dataset values. "
                "Never invent specifications, prices, or options not present in the returned attributes. "
                "If an attribute is unlisted or null, clearly state that it is unavailable in the verified dataset."
            ),
        )
    except ValueError as ve:
        return AgentToolResponse(
            tool_name="query_business_dataset",
            success=False,
            error_message=str(ve),
            anti_hallucination_guidance="Inform the user of the invalid field or parameter politely.",
        )
    except Exception as exc:
        return AgentToolResponse(
            tool_name="query_business_dataset",
            success=False,
            error_message=f"Dataset query failure: {str(exc)}",
        )


