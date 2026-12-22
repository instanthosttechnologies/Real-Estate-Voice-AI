"""Phase 8 Regression Tests: Conversation Intelligence, Context Switching, Zero-Match & Nearby Precision."""
from pathlib import Path

from app.schemas.agent_tools import SearchPropertiesToolInput
from app.services.agent.tools import tool_search_properties
from app.services.real_estate.conversation_engine import extract_multi_attribute_requirements
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.orchestrator import VoiceSessionOrchestrator
from app.services.voice.session_state import SessionState


EXCEL_PATH = str(Path(__file__).resolve().parents[2] / "BrainMagic_RealEstate_Updated.xlsx")


def test_phase8_residential_with_shopping_mall_nearby_never_switches_to_commercial():
    state = SessionState(session_id="p8-mall-nearby")
    extract_multi_attribute_requirements(
        "Show me residential properties in New Delhi with shopping mall nearby.",
        state,
    )
    assert state.requirements.property_category == "residential"
    assert state.requirements.property_type is None
    assert state.requirements.preferred_city == "New Delhi"
    assert state.requirements.desired_nearby_facilities == ["Shopping Mall"]


def test_phase8_city_instead_of_and_any_residential_and_budget_restrictions_cleared():
    state = SessionState(session_id="p8-scenario-d")
    extract_multi_attribute_requirements("Show me villas in Bangalore under 3 crore.", state)
    assert state.requirements.preferred_city == "Bengaluru"
    assert state.requirements.property_type == "Villa"
    assert int(state.requirements.budget_max) == 30_000_000

    extract_multi_attribute_requirements("Actually, I prefer Chennai instead of Bangalore.", state)
    assert state.requirements.preferred_city == "Chennai"

    extract_multi_attribute_requirements("Show me any residential property.", state)
    assert state.requirements.property_category == "residential"
    assert state.requirements.property_type is None

    extract_multi_attribute_requirements("I don't have any budget restrictions.", state)
    assert state.requirements.budget_max is None

    extract_multi_attribute_requirements("I need a hospital nearby.", state)
    assert state.requirements.desired_nearby_facilities == ["Hospital"]

    res = tool_search_properties(
        None,
        SearchPropertiesToolInput(
            city=state.requirements.preferred_city,
            property_category=state.requirements.property_category,
            property_type=state.requirements.property_type,
            nearby_facilities=state.requirements.desired_nearby_facilities,
            limit=50,
        ),
    )
    assert res.success is True
    assert res.data["total_matches"] == 15


def test_phase8_category_switch_commercial_to_industrial_clears_stale_budget():
    state = SessionState(session_id="p8-scenario-f")
    extract_multi_attribute_requirements("I need office space in Chennai under 5 crore.", state)
    assert state.requirements.property_category == "commercial"
    assert int(state.requirements.budget_max) == 50_000_000

    extract_multi_attribute_requirements("Actually, I need a warehouse in Bangalore instead.", state)
    assert state.requirements.property_category == "industrial"
    assert state.requirements.preferred_city == "Bengaluru"
    assert state.requirements.budget_max is None


def test_phase8_unserved_city_and_unsupported_bhk_return_zero_not_full_catalog():
    for utt, exp_city, exp_loc, exp_bhk in [
        ("Show me villas in Gurgaon.", "Gurugram", None, None),
        ("Show me properties in Atlantis City.", None, "Atlantis City", None),
        ("I want a 7 BHK apartment in Bangalore.", "Bengaluru", None, "7 BHK"),
    ]:
        state = SessionState(session_id="p8-zero")
        extract_multi_attribute_requirements(utt, state)
        req = state.requirements
        assert req.preferred_city == exp_city
        assert req.preferred_location == exp_loc
        assert req.configuration_type == exp_bhk
        res = tool_search_properties(
            None,
            SearchPropertiesToolInput(
                city=req.preferred_city,
                location_query=req.preferred_location,
                property_type=req.property_type,
                configuration_type=req.configuration_type,
                max_budget=int(req.budget_max) if req.budget_max is not None else None,
            ),
        )
        assert res.data["total_matches"] == 0


def test_phase8_image_and_nearby_query_property_resolution():
    orch = VoiceSessionOrchestrator(session_id="p8-ctx", driver=None, db=None)
    ctx1 = orch.resolve_readonly_turn_context("Show me the interiors and exteriors of Residential Property 13.")
    assert ctx1 and ctx1["property"]["project_id"] == "BM-0013"
    assert ctx1["image_filter"] == "EXTERIOR_AND_INTERIOR"

    ctx2 = orch.resolve_readonly_turn_context("Show me clubhouse pictures of Residential Property 13.")
    assert ctx2 and ctx2["property"]["project_id"] == "BM-0013"
    assert ctx2["image_filter"] == "clubhouse"

    ctx3 = orch.resolve_readonly_turn_context("Which schools and hospitals are near Residential Property 22?")
    assert ctx3 and ctx3["property"]["project_id"] == "BM-0022"


def test_phase8_nearby_facility_category_matching_strict():
    ds = DemoDatasetService(EXCEL_PATH)
    matches = ds.search_properties(
        city="Chennai",
        nearby_facilities=["School", "Hospital"],
        limit=50,
    )
    # Tambaram properties (BM-0031, BM-0040, BM-0106) have no Hospital category and must not match
    pids = {m["project_id"] for m in matches}
    assert not {"BM-0031", "BM-0040", "BM-0106"} & pids
    assert len(pids) == 20
