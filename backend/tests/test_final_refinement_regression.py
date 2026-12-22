"""Final Controlled Refinement Regression Tests: Apartment Elevations, Selected Context, Offers, INR Precision."""
from pathlib import Path

from app.schemas.agent_tools import GetPropertyOffersToolInput, SearchPropertiesToolInput
from app.services.agent.tools import tool_get_property_offers, tool_search_properties
from app.services.real_estate.conversation_engine import extract_multi_attribute_requirements
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.orchestrator import VoiceSessionOrchestrator
from app.services.voice.session_state import SessionState


EXCEL_PATH = str(Path(__file__).resolve().parents[2] / "BrainMagic_RealEstate_Updated.xlsx")


def test_all_108_apartments_have_dedicated_front_elevation_distinct_from_exteriors():
    ds = DemoDatasetService(EXCEL_PATH)
    assert len(ds.projects) == 200
    assert sum(int(p.get("Available_Units") or 0) for p in ds.projects.values()) == 400

    apt_projects = [
        p for p in ds.projects.values()
        if "apartment" in str(p.get("Project_Type") or "").lower()
    ]
    assert len(apt_projects) == 108
    for p in apt_projects:
        fe = str(p.get("Front_Elevation_URL") or "").strip()
        ex1 = str(p.get("Exterior_1_URL") or "").strip()
        ex2 = str(p.get("Exterior_2_URL") or "").strip()
        assert fe.startswith(("/property-images/demo-catalogue/", "/property-images/apartments/", "https://")) or fe.startswith("/property-images/apartments/")
        assert fe != ex1 and fe != ex2


def test_selected_property_nearby_followup_and_preference_removal_preserve_villa_counts():
    ds = DemoDatasetService(EXCEL_PATH)
    state = SessionState(session_id="final-ref-villas")

    extract_multi_attribute_requirements("Show me two or three BHK apartments in Bangalore within one crore near a school.", state)
    state.set_selected_property(ds.get_property_details("BM-0006"))

    # Selected-property nearby questions must NOT inject Hospital into search filters
    extract_multi_attribute_requirements("What about nearby hospitals and public transport?", state)
    assert state.requirements.desired_nearby_facilities == ["School"]

    # Switch to Bangalore villas <= 3 Cr, any BHK, forget school -> must return BOTH BM-0102 & BM-0112
    extract_multi_attribute_requirements("Actually, I prefer villas instead of apartments.", state)
    extract_multi_attribute_requirements("Increase my budget to three crore.", state)
    extract_multi_attribute_requirements("Any BHK is fine.", state)
    extract_multi_attribute_requirements("Forget my school preference.", state)
    assert state.requirements.desired_nearby_facilities == []

    res_blr = tool_search_properties(
        None,
        SearchPropertiesToolInput(
            city=state.requirements.preferred_city,
            property_type=state.requirements.property_type,
            max_budget=int(state.requirements.budget_max),
            nearby_facilities=state.requirements.desired_nearby_facilities or None,
            show_all=True,
            limit=20,
        ),
    )
    assert {p["project_id"] for p in res_blr.data["properties"]} == {"BM-0102", "BM-0112"}

    # Switch to Chennai, no budget restrictions -> must return ALL 4 Chennai villas
    extract_multi_attribute_requirements("Actually, I prefer Chennai instead of Bangalore.", state)
    extract_multi_attribute_requirements("I have no budget restrictions.", state)
    res_chn = tool_search_properties(
        None,
        SearchPropertiesToolInput(
            city=state.requirements.preferred_city,
            property_type=state.requirements.property_type,
            max_budget=int(state.requirements.budget_max) if state.requirements.budget_max else None,
            nearby_facilities=state.requirements.desired_nearby_facilities or None,
            show_all=True,
            limit=20,
        ),
    )
    assert {p["project_id"] for p in res_chn.data["properties"]} == {"BM-0101", "BM-0106", "BM-0111", "BM-0116"}


def test_exact_indian_currency_precision_and_harbor_meadows_resolution():
    assert DemoDatasetService._format_inr_spoken(12_850_000) == "₹1.285 crore"
    assert DemoDatasetService._format_inr_spoken(18_350_000) == "₹1.835 crore"

    orch = VoiceSessionOrchestrator(session_id="final-ref-harbor", driver=None, db=None)
    ctx = orch.resolve_readonly_turn_context("I am interested in Residential Property 15.")
    assert ctx and ctx["property"]["project_id"] == "BM-0015"

    ores = tool_get_property_offers(None, GetPropertyOffersToolInput(project_identifier="all"))
    assert ores.success is True
    assert ores.data["has_offers"] is True
    assert ores.data["is_indicative_catalog_benefit"] is True
