import uuid
from decimal import Decimal

from app.schemas.agent_tools import SearchPropertiesToolInput
from app.services.agent.tools import _calculate_catalog_price_summary, tool_search_properties
from app.services.real_estate.conversation_engine import (
    extract_multi_attribute_requirements,
    select_next_question,
)
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.real_estate.requirements import parse_numeric_budget
from app.services.voice.booking_confirmation import BookingConfirmationGate
from app.services.voice.session_state import SessionState


def _new_state() -> SessionState:
    return SessionState(session_id=f"phase2-{uuid.uuid4().hex[:8]}")


def test_compound_indian_currency_expressions():
    assert parse_numeric_budget("50 lakh") == Decimal("5000000")
    assert parse_numeric_budget("75 lakhs") == Decimal("7500000")
    assert parse_numeric_budget("1 crore") == Decimal("10000000")
    assert parse_numeric_budget("1.5 crore") == Decimal("15000000")
    assert parse_numeric_budget("One crore twenty lakh") == Decimal("12000000")


def test_residential_apartment_villa_plot_and_bhk_relevance(monkeypatch):
    monkeypatch.setattr("app.services.agent.tools.settings.DEMO_DATASET_MODE", True)
    # Apartment flow asks city -> subtype -> bhk -> budget
    s_apt = _new_state()
    extract_multi_attribute_requirements("I'm looking for residential properties.", s_apt)
    q1 = select_next_question(s_apt)
    assert q1["field"] == "preferred_city"

    extract_multi_attribute_requirements("Bangalore", s_apt)
    q2 = select_next_question(s_apt)
    assert q2["field"] == "property_type"

    extract_multi_attribute_requirements("Apartment", s_apt)
    q3 = select_next_question(s_apt)
    assert q3["field"] == "configuration_type"

    # Plot flow must NEVER ask BHK
    s_plot = _new_state()
    extract_multi_attribute_requirements("I want a residential plot in Chennai.", s_plot)
    assert s_plot.requirements.property_category == "residential"
    assert s_plot.requirements.property_type == "Residential Plots"
    assert s_plot.requirements.configuration_type is None
    q_plot = select_next_question(s_plot)
    assert q_plot["field"] == "budget_max"
    assert "bhk" not in q_plot["question"].lower()

    # Villa search against approved workbook
    res_villa = tool_search_properties(
        None,
        SearchPropertiesToolInput(property_category="residential", property_type="villa", limit=10),
    )
    assert res_villa.success is True
    assert res_villa.data["total_matches"] == 20
    assert all("villa" in str(p.get("project_type") or (p.get("raw_attributes") or {}).get("Project_Type", "")).lower() for p in res_villa.data["all_matches"])


def test_multiple_requirements_in_one_utterance_and_immediate_search(monkeypatch):
    monkeypatch.setattr("app.services.agent.tools.settings.DEMO_DATASET_MODE", True)
    s = _new_state()
    info = extract_multi_attribute_requirements(
        "I need a 2 BHK apartment in Whitefield, Bangalore, below 80 lakh with swimming pool and gym.",
        s,
    )
    assert s.requirements.property_category == "residential"
    assert s.requirements.property_type == "Apartment"
    assert s.requirements.preferred_city == "Bengaluru"
    assert s.requirements.preferred_location == "Whitefield"
    assert s.requirements.configuration_type == "2 BHK"
    assert s.requirements.budget_max == Decimal("8000000")
    assert set(s.requirements.desired_amenities) >= {"Swimming Pool", "Gym"}
    # No repeated question for already-supplied fields
    next_q = select_next_question(s, immediate_search_requested=info["immediate_search_requested"])
    assert next_q is None

    res = tool_search_properties(
        None,
        SearchPropertiesToolInput(
            city=s.requirements.preferred_city,
            location_query=s.requirements.preferred_location,
            property_category=s.requirements.property_category,
            property_type=s.requirements.property_type,
            configuration_type=s.requirements.configuration_type,
            max_budget=s.requirements.budget_max,
            required_amenities=s.requirements.desired_amenities,
            limit=10,
        ),
    )
    assert res.success is True
    for p in res.data["all_matches"]:
        assert (p.get("city") or (p.get("raw_attributes") or {}).get("City")) == "Bengaluru"
        assert "whitefield" in f"{p.get('locality', '')} {p.get('full_address', '')}".lower()
        assert float(p.get("indicative_price_inr") or p.get("price") or 0) <= 8_000_000


def test_commercial_conversation_no_bhk_and_area_budget_filtering(monkeypatch):
    monkeypatch.setattr("app.services.agent.tools.settings.DEMO_DATASET_MODE", True)
    s = _new_state()
    extract_multi_attribute_requirements("I'm looking for commercial properties.", s)
    q1 = select_next_question(s)
    assert q1["field"] == "property_type"
    assert "bhk" not in q1["question"].lower()

    extract_multi_attribute_requirements("Office space in Chennai around 2,000 square feet under 5 crore with conference hall.", s)
    assert s.requirements.property_category == "commercial"
    assert s.requirements.property_type == "Office Building"
    assert s.requirements.preferred_city == "Chennai"
    assert s.requirements.min_area_sqft == 2000
    assert s.requirements.budget_max == Decimal("50000000")
    assert "Conference Hall" in s.requirements.desired_amenities
    assert select_next_question(s) is None

    res = tool_search_properties(
        None,
        SearchPropertiesToolInput(
            city="Chennai",
            property_category="commercial",
            property_type="office space",
            min_carpet_area=Decimal("2000"),
            max_budget=Decimal("50000000"),
            limit=10,
        ),
    )
    assert res.success is True
    assert res.data["total_matches"] >= 1
    for p in res.data["all_matches"]:
        attrs = p.get("raw_attributes") or {}
        assert (p.get("property_category") or attrs.get("Primary_Category")) == "Commercial"
        assert float(p.get("area_sqft") or attrs.get("Area_Sqft") or 0) >= 2000
        assert float(p.get("indicative_price_inr") or p.get("price") or 0) <= 50_000_000


def test_industrial_conversation_no_residential_questions_and_logistics_filtering(monkeypatch):
    monkeypatch.setattr("app.services.agent.tools.settings.DEMO_DATASET_MODE", True)
    s = _new_state()
    extract_multi_attribute_requirements("I'm looking for industrial properties.", s)
    q1 = select_next_question(s)
    assert q1["field"] == "property_type"
    assert "bhk" not in q1["question"].lower()

    extract_multi_attribute_requirements("Warehouse in Bangalore around 10,000 square feet with truck parking and loading dock.", s)
    assert s.requirements.property_category == "industrial"
    assert s.requirements.property_type == "Warehouse Park"
    assert s.requirements.preferred_city == "Bengaluru"
    assert s.requirements.min_area_sqft == 10000
    assert set(s.requirements.desired_amenities) >= {"Truck Parking", "Loading Dock"}
    assert select_next_question(s) is None

    res_shed = tool_search_properties(
        None,
        SearchPropertiesToolInput(
            property_category="industrial",
            property_type="industrial shed",
            min_carpet_area=Decimal("10000"),
            required_amenities=["Truck Parking", "Loading Dock"],
            limit=10,
        ),
    )
    assert res_shed.success is True
    assert res_shed.data["total_matches"] >= 1
    for p in res_shed.data["all_matches"]:
        attrs = p.get("raw_attributes") or {}
        assert (p.get("property_category") or attrs.get("Primary_Category")) == "Industrial"
        assert float(p.get("area_sqft") or attrs.get("Area_Sqft") or 0) >= 10000

    res_wh = tool_search_properties(
        None,
        SearchPropertiesToolInput(
            property_category="industrial",
            property_type="warehouse",
            min_carpet_area=Decimal("10000"),
            required_amenities=["Truck Parking"],
            limit=10,
        ),
    )
    assert res_wh.success is True
    assert res_wh.data["total_matches"] >= 1


def test_category_switching_clears_incompatible_fields_and_pending_booking():
    s = _new_state()
    gate = BookingConfirmationGate()
    extract_multi_attribute_requirements("2 BHK apartment in Bangalore below 80 lakh with swimming pool", s, gate)
    s.set_selected_property({"project_id": "BM-0013", "project_name": "Residential Property 13"}, explicit=True)
    gate.prepare({"project_id": "BM-0013", "property_name": "Residential Property 13", "visit_date": "2026-12-10", "visit_time": "11:00 AM - 12:00 PM"}, "t1")

    res = extract_multi_attribute_requirements("Actually, I am looking for commercial property now.", s, gate)
    assert res["category_switched"] is True
    assert s.requirements.property_category == "commercial"
    assert s.requirements.configuration_type is None
    assert "Swimming Pool" not in s.requirements.desired_amenities
    assert s.requirements.preferred_city == "Bengaluru"
    assert s.selected_property is None
    assert s.explicitly_selected_property_id is None
    assert gate.state == "IDLE"


def test_no_preference_skip_repeated_question_prevention_and_refinements(monkeypatch):
    monkeypatch.setattr("app.services.agent.tools.settings.DEMO_DATASET_MODE", True)
    s = _new_state()
    extract_multi_attribute_requirements("Residential apartment", s)
    q1 = select_next_question(s)
    assert q1["field"] == "preferred_city"
    s.requirements.asked_fields.append(q1["field"])

    extract_multi_attribute_requirements("Any location, I'm flexible.", s)
    q2 = select_next_question(s)
    assert q2["field"] != "preferred_city"

    # Immediate search request bypasses remaining questions
    info = extract_multi_attribute_requirements("Just show me the options", s)
    assert info["immediate_search_requested"] is True
    assert select_next_question(s, immediate_search_requested=True) is None

    # Refinements: ready to move, make it 3 BHK, increase budget, remove amenity
    extract_multi_attribute_requirements("Only ready-to-move properties, make it 3 BHK, increase my budget to one crore with swimming pool.", s)
    assert s.requirements.property_status == "Ready to Move"
    assert s.requirements.configuration_type == "3 BHK"
    assert s.requirements.budget_max == Decimal("10000000")
    assert "Swimming Pool" in s.requirements.desired_amenities

    extract_multi_attribute_requirements("Remove the swimming pool requirement.", s)
    assert "Swimming Pool" not in s.requirements.desired_amenities

    # Cheapest / most expensive price extremum on full result set
    res_blr = tool_search_properties(
        None,
        SearchPropertiesToolInput(city="Bengaluru", property_category="residential", limit=100),
    )
    matches = res_blr.data["all_matches"]
    assert res_blr.data["total_matches"] == 23
    summary = _calculate_catalog_price_summary(matches)
    s.set_search_context(criteria={"city": "Bengaluru"}, recommended=matches[:3], all_matches=matches, price_summary=summary, total_matches=len(matches))
    assert s.last_search_total_matches == 23
    assert s.resolve_price_extremum("highest")["project_name"] == "Villa 17"
    assert s.resolve_price_extremum("lowest")["project_name"] == "Residential Property 29"


def test_zero_result_recovery_identifies_limiting_constraint_without_fabricating(monkeypatch):
    monkeypatch.setattr("app.services.agent.tools.settings.DEMO_DATASET_MODE", True)
    res = tool_search_properties(
        None,
        SearchPropertiesToolInput(
            city="Bengaluru",
            property_category="residential",
            property_type="apartment",
            max_budget=Decimal("1000000"),  # 10 lakh: below all properties
            limit=10,
        ),
    )
    assert res.success is True
    assert res.data["total_matches"] == 0
    assert res.data["properties"] == []
    assert "budget" in res.data["limiting_constraints"]
    assert res.data["alternative_counts"]["budget"] > 0
    assert "budget" in res.data["voice_grounding"].lower()
