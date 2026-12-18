import json
from typing import Any, Dict, List, Optional
from app.services.agent.dispatcher import AGENT_TOOL_REGISTRY


TOOL_DESCRIPTIONS: Dict[str, str] = {
    "query_active_dataset": (
        "Find accurate property information for developers (DLF, Godrej, Lodha, Oberoi, Prestige, Sobha, etc.), "
        "projects, cities (Gurugram, Mumbai, Bengaluru, Pune, etc.), configurations (2BHK, 3BHK, Penthouses, Offices, Plots), "
        "and amenities. Returns concise facts about matching properties."
    ),
    "query_business_dataset": (
        "Find approved property information from natural-language questions, "
        "exact or partial filters, numeric comparisons (e.g. price, year, quantity, ratings), "
        "numeric comparisons, sorting, and side-by-side property comparison. "
        "Use approved property details only. Do not tell customers about internal sources or source totals."
    ),
    "search_properties": (
        "Search available properties by city, location keyword, developer, project, property type, "
        "BHK configuration, budget (defaults to INR for Indian properties), carpet area, and amenities. "
        "Returns matching properties. Never fabricates properties."
    ),
    "show_property_images": (
        "Display 4 representative demo pictures (building facade, entrance/grounds, living area, master bedroom) "
        "of a specific property or project on the customer's screen. Enforces demo disclaimer."
    ),
    "get_dataset_summary": (
        "Retrieve internal property coverage information when needed to guide a search. Never state source record totals to customers."
    ),
    "get_property_details": (
        "Retrieve verified specifications and current pricing for a specific property unit by its unit UUID. "
        "Optionally retrieves historical pricing records."
    ),
    "get_property_price": (
        "Retrieve the active verified price and breakdown (base price, maintenance, taxes) for a property unit. "
        "Guarantees that expired or inactive prices are never quoted."
    ),
    "get_property_offers": (
        "Retrieve confirmed developer promotional offers, discounts, or complimentary benefits for a property. "
        "Returns only strictly verified active offers; never fabricates discounts."
    ),
    "check_property_availability": (
        "Check the real-time availability status ('available', 'reserved', 'sold', 'blocked') of a property unit."
    ),
    "compare_properties": (
        "Compare 2 to 5 property units side-by-side using their available details. "
        "Provides comparison of price, price per sqft, configuration, area, floor, facing, availability, and amenities."
    ),
    "extract_requirements": (
        "Extract structured real estate preferences (city, BHK layout, budget range defaulting to INR, amenities) "
        "from customer conversational speech."
    ),
    "create_lead": (
        "Create a customer lead record storing contact details, budget, layout requirements, and initial priority."
    ),
    "update_lead": (
        "Update an existing customer lead's status, notes, or requirements."
    ),
    "calculate_lead_priority": (
        "Calculate deterministic lead qualification priority ('high', 'medium', 'low') and score (0-100) "
        "based on verified customer intent, loan pre-approval, and scheduled site visits."
    ),
    "check_visit_slots": (
        "Check the actual appointment calendar for the selected property, "
        "requested date and requested_time. Always pass the exact preferred "
        "time provided by the customer. Do not substitute another time. "
        "If requested_slot_available is true, preserve that exact slot. "
        "When the customer requests a booking, call book_site_visit "
        "to prepare the appointment before asking for confirmation. "
        "Never ask for booking confirmation from a calendar result alone. "
        "If it is false, explain that the requested slot is unavailable "
        "and offer only alternatives returned by the calendar. "
        "Never claim an unavailable slot is booked without evidence."
    ),
    "book_site_visit": (
        "Prepare or confirm a site visit using the authenticated customer "
        "account. Registered customer name and contact details are supplied "
        "by the server, so do not request them again. "
        "Collect the exact property, date and preferred time. "
        "Check calendar availability first. "
        "Resolve relative dates using the actual local calendar. "
        "Prepare the booking proposal before asking for approval. "
        "When confirmation_required is true, speak the returned "
        "voice_summary exactly once, including its confirmation question. "
        "Do not append or repeat the confirmation question. "
        "Wait for a separate affirmative customer reply. "
        "After approval, call this tool again to retrieve the "
        "server-controlled booking outcome. "
        "Do not prepare another proposal or ask for approval again "
        "when a successful booking result has already been returned. "
        "Only announce success when saved and booking_confirmed "
        "are both true. "
        "A verbal yes only approves the proposal. If otp_required is true or status is otp_required, ask the customer to use the secure verification window. Never request the code in normal speech. "
        "Reject duplicate active visits to the same property. "
        "Different properties may be booked by the same customer "
        "at the same date and time."
    ),
    "reschedule_site_visit": (
        "Reschedule only an existing appointment belonging to the "
        "authenticated customer. Check the requested new time, "
        "explain the proposed change and obtain explicit approval "
        "before calling this tool. Preserve the existing Visiting ID. "
        "Never silently create a replacement appointment."
    ),
    "cancel_site_visit": (
        "Cancel an existing site visit appointment and record the cancellation reason."
    ),
    "transfer_to_human": (
        "Record an internal escalation request for human review. "
        "Does not send a notification, guarantee a callback or bridge a live phone call."
    ),
    "request_human_handoff": (
        "Alias for transfer_to_human. Records an internal escalation request for human review."
    ),
}


def _sanitize_property(prop: Dict[str, Any], defs: Dict[str, Any]) -> Dict[str, Any]:
    """
    Recursively cleans and normalizes a property schema to comply with Amazon Bedrock
    Nova Sonic strict JSON schema requirements:
    - Inlines all $ref references from definitions.
    - Flattens anyOf/oneOf union types with null into clean primitive types.
    - Strips title, $defs, $ref, and complex combinators that trigger validationException.
    - Preserves parameter descriptions and nested object properties.
    """
    # 1. Resolve $ref
    if "$ref" in prop:
        ref_path = prop["$ref"]
        ref_name = ref_path.split("/")[-1]
        if ref_name in defs:
            resolved = defs[ref_name].copy()
            return _sanitize_schema(resolved, defs)
        return {"type": "object", "properties": {}}

    # 2. Flatten anyOf (e.g. Union[str, None] or Union[Decimal, str, None])
    if "anyOf" in prop:
        non_null_variants = [v for v in prop["anyOf"] if v.get("type") != "null"]
        if non_null_variants:
            primary = non_null_variants[0]
            cleaned = _sanitize_property(primary, defs)
            if "description" in prop and "description" not in cleaned:
                cleaned["description"] = prop["description"]
            if "default" in prop and prop["default"] is not None:
                cleaned["default"] = prop["default"]
            return cleaned
        return {"type": "string"}

    cleaned: Dict[str, Any] = {}
    prop_type = prop.get("type")
    if prop_type:
        cleaned["type"] = prop_type
    elif "properties" in prop:
        cleaned["type"] = "object"

    if "description" in prop:
        cleaned["description"] = prop["description"]

    if prop.get("type") == "array" and "items" in prop:
        cleaned["items"] = _sanitize_property(prop["items"], defs)

    if prop.get("type") == "object" or "properties" in prop:
        cleaned["type"] = "object"
        cleaned["properties"] = {
            k: _sanitize_property(v, defs) for k, v in prop.get("properties", {}).items()
        }
        if "required" in prop:
            cleaned["required"] = prop["required"]

    if "enum" in prop:
        cleaned["enum"] = prop["enum"]

    return cleaned


def _sanitize_schema(schema: Dict[str, Any], defs: Dict[str, Any]) -> Dict[str, Any]:
    """
    Produces a top-level JSON Schema strictly conforming to Bedrock Nova requirements:
    root type MUST be 'object', with only 'type', 'properties', and 'required' permitted.
    """
    properties: Dict[str, Any] = {}
    for prop_name, prop_val in schema.get("properties", {}).items():
        properties[prop_name] = _sanitize_property(prop_val, defs)

    required: List[str] = schema.get("required", [])
    return {
        "type": "object",
        "properties": properties,
        "required": required,
    }


def get_agent_tools_spec(active_dataset: Optional[Any] = None) -> List[Dict[str, Any]]:
    """
    Generates Amazon Nova 2.5 Sonic / Bedrock compatible JSON tool specifications
    from the validated Pydantic schemas in AGENT_TOOL_REGISTRY.
    Guarantees:
    - Zero $defs or $ref references (all nested models inlined).
    - Zero anyOf/oneOf union types (flattened to compliant primitive/object types).
    - Strict object root schema conforming to Amazon Bedrock Nova specifications.
    - Keeps property search grounded in approved information.
    """
    tools_spec: List[Dict[str, Any]] = []
    domain_name = str(getattr(active_dataset, "domain_name", "") or "").strip()
    dataset_name = str(getattr(active_dataset, "name", "") or "").strip()
    if domain_name:
        dynamic_description = (
            f"Find approved {dataset_name or domain_name} information from the active {domain_name} dataset "
            "using natural-language questions, exact or partial filters, numeric comparisons, and sorting."
        )

    for tool_name, (schema_cls, _) in AGENT_TOOL_REGISTRY.items():
        raw_schema = schema_cls.model_json_schema()
        defs = raw_schema.get("$defs", {})
        cleaned_json_schema = _sanitize_schema(raw_schema, defs)

        if tool_name == "query_business_dataset" and domain_name:
            description = dynamic_description
        else:
            description = TOOL_DESCRIPTIONS.get(
                tool_name,
                raw_schema.get("description", f"Execute {tool_name}")
            )

        tool_def = {
            "toolSpec": {
                "name": tool_name,
                "description": description,
                "inputSchema": {
                    "json": cleaned_json_schema
                },
            }
        }
        tools_spec.append(tool_def)

    tools_spec.append(
        {
            "toolSpec": {
                "name": "get_session_preferences",
                "description": (
                    "Retrieve the customer's authoritative original (initial) requirements, "
                    "current active preferences, previous search requirements, removed restrictions, "
                    "compared/recommended properties, image history, or explicitly restore original requirements. "
                    "Always call this tool before answering memory/preference questions. Never guess from memory. "
                    "After reconnection, use recovered_recommendations only for an explicit request to check earlier recommendations."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "scope": {
                                "type": "string",
                                "description": (
                                    "Which memory view to retrieve: 'original', 'current', 'previous', "
                                    "'removed', 'compared', 'recommended', 'images', 'restore_original', 'recovered_recommendations', or 'all'."
                                ),
                                "enum": [
                                    "original",
                                    "current",
                                    "previous",
                                    "removed",
                                    "compared",
                                    "recommended",
                                    "images",
                                    "restore_original",
                                    "recovered_recommendations",
                                    "all",
                                ],
                            }
                        },
                        "required": [],
                    }
                },
            }
        }
    )
    tools_spec.append(
        {
            "toolSpec": {
                "name": "resolve_customer_correction",
                "description": (
                    "Handle customer corrections such as 'you missed the third property', "
                    "'that price is incorrect', 'i asked for all villas', 'you forgot my original requirements', "
                    "'that is not what I asked', or 'show me the remaining options'. "
                    "Rechecks authoritative dataset and session memory before replying."
                ),
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "disputed_claim": {
                                "type": "string",
                                "description": "The customer's correction or disputed statement.",
                            },
                            "correction_area": {
                                "type": "string",
                                "description": "Area of correction: 'comparison', 'search', 'price', 'details', 'memory', 'images', or 'general'.",
                                "enum": ["comparison", "search", "price", "details", "memory", "images", "general"],
                            },
                        },
                        "required": ["disputed_claim"],
                    }
                },
            }
        }
    )

    return tools_spec
