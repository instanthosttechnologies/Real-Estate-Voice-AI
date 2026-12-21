"""Phase 10.3 Step 2 Regression Tests: Universal Search Lifecycle, Strength & Composable Image Intelligence."""
from app.schemas.agent_tools import SearchPropertiesToolInput, ShowPropertyImagesToolInput
from app.services.agent.tools import tool_search_properties, tool_show_property_images
from app.services.real_estate.conversation_engine import extract_multi_attribute_requirements
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.real_estate.phase10_final_guard import protect_search_arguments, restore_cleared_requirements
from app.services.real_estate.search_state_guard import build_authoritative_list_arguments
from app.services.voice.orchestrator import VoiceSessionOrchestrator


def test_phase10_3_investigation1_budget_removal_and_optional_preference():
    """Exact Investigation 1 flow: Turn 2 'without budget restriction' clears budget & optional school pref."""
    orch = VoiceSessionOrchestrator(session_id="p10-3-inv1", driver=None, db=None)
    st = orch.session_state

    ext1 = extract_multi_attribute_requirements(
        "Show me all two or three BHK apartments in Bangalore within one crore, preferably near a school.",
        st,
    )
    assert st.requirements.requirement_strength.get("desired_nearby_facilities") == "prefer"
    assert st.requirements.optional_nearby_facilities == ["School"]

    prev = st.requirements.model_copy(deep=True)
    ext2 = extract_multi_attribute_requirements(
        "Show me all villa in Chennai without budget restriction.",
        st,
    )
    restore_cleared_requirements(st.requirements, prev, updated_fields=ext2.get("updated_fields"))
    assert st.requirements.preferred_city == "Chennai"
    assert st.requirements.property_type == "Villa"
    assert st.requirements.budget_max is None
    assert st.requirements.desired_nearby_facilities == []

    args = build_authoritative_list_arguments(st.requirements, {}, "Show me all villa in Chennai without budget restriction.") or {}
    args["show_all"] = True
    protect_search_arguments(st.requirements, args)
    resp = tool_search_properties(None, SearchPropertiesToolInput(**{k: v for k, v in args.items() if k in SearchPropertiesToolInput.model_fields}))
    assert [p["project_id"] for p in resp.data["all_matches"]] == ["BM-0101", "BM-0106", "BM-0111", "BM-0116"]


def test_phase10_3_positive_budget_bounds_not_cleared():
    """Positive numeric bounds ('no more than', 'not above', 'under', 'at least', 'between') must never clear budget."""
    cases = [
        ("Show apartments in Bengaluru no more than 1 crore.", 10_000_000),
        ("I want apartments in Pune not above 80 lakhs.", 8_000_000),
        ("Find villas in Chennai under 2 crores.", 20_000_000),
        ("Apartments in Hyderabad between 50 lakhs and 1 crore.", 10_000_000),
    ]
    for utt, exp_b in cases:
        o = VoiceSessionOrchestrator(session_id="p10-3-pos", driver=None, db=None)
        extract_multi_attribute_requirements(utt, o.session_state)
        assert int(o.session_state.requirements.budget_max) == exp_b


def test_phase10_3_bhk_and_furnishing_removal():
    """Clearing BHK clears both allowed_bhks and configuration_type; dropping furnishing clears furnishing."""
    o = VoiceSessionOrchestrator(session_id="p10-3-rem", driver=None, db=None)
    extract_multi_attribute_requirements("I want a 2 BHK fully furnished apartment in Bengaluru.", o.session_state)
    extract_multi_attribute_requirements("Clear my BHK filter.", o.session_state)
    assert o.session_state.requirements.allowed_bhks == []
    assert o.session_state.requirements.configuration_type is None

    extract_multi_attribute_requirements("Drop the furnishing restriction.", o.session_state)
    assert o.session_state.requirements.furnishing is None


def test_phase10_3_unified_composable_image_categories():
    """Combined 'front elevation, exterior and interior' returns exact 3 categories with zero unrequested amenities."""
    ds = DemoDatasetService.get_instance()
    o = VoiceSessionOrchestrator(session_id="p10-3-img", driver=None, db=None)
    o.session_state.set_selected_property(ds.get_property_details("BM-0013"), explicit=True)

    ctx = o.resolve_readonly_turn_context("Show me the front elevation and exteriors and interior pictures.")
    assert ctx is not None
    resp = tool_show_property_images(None, ShowPropertyImagesToolInput(project_id="BM-0013", image_filter=ctx["image_filter"]))
    cats = {i["category"] for i in resp.data["images"]}
    assert cats == {"front_elevation", "exterior", "interior"}
    assert "amenity" not in cats

    # Direct classifier check for underscore/comma forms
    for raw_filter in ("front_elevation_and_exterior_and_interior", "front_elevation, exterior, interior"):
        imgs = ds.get_property_images("BM-0013", image_filter=raw_filter)["images"]
        assert {i["category"] for i in imgs} == {"front_elevation", "exterior", "interior"}


def test_phase10_3_fragmented_speech_merging():
    """Adjacent dangling speech segments merge into one coherent requirement without merging unrelated confirmations."""
    o = VoiceSessionOrchestrator(session_id="p10-3-frag", driver=None, db=None)
    extract_multi_attribute_requirements("I want 2 BHK apartments in Bangalore within 1 crore.", o.session_state)

    o.merge_fragmented_speech("Show me all villas in Chennai without any")
    merged = o.merge_fragmented_speech("budget restrictions.")
    extract_multi_attribute_requirements(merged, o.session_state)
    assert o.session_state.requirements.preferred_city == "Chennai"
    assert o.session_state.requirements.property_type == "Villa"
    assert o.session_state.requirements.budget_max is None


def test_phase10_3_single_bhk_functional_equivalence_and_bm0155_truthfulness():
    """Verify single-BHK configuration_type='2 BHK' vs allowed_bhks=[2] equivalence and BM-0155 missing interior truthfulness."""
    r_cfg = tool_search_properties(
        None,
        SearchPropertiesToolInput(city="Bengaluru", property_type="Apartment", configuration_type="2 BHK", max_budget=10_000_000, show_all=True),
    )
    r_allowed = tool_search_properties(
        None,
        SearchPropertiesToolInput(city="Bengaluru", property_type="Apartment", allowed_bhks=[2], max_budget=10_000_000, show_all=True),
    )
    assert [p["project_id"] for p in r_cfg.data["all_matches"]] == [p["project_id"] for p in r_allowed.data["all_matches"]]

    resp = tool_show_property_images(None, ShowPropertyImagesToolInput(project_id="BM-0155", image_filter="EXTERIOR_AND_INTERIOR"))
    assert resp.success is True
    assert {i["category"] for i in resp.data["images"]} == {"exterior"}
    assert resp.data["missing_requested_categories"] == ["interior"]
    assert "Interior images are not available" in (resp.data.get("unavailable_reason") or "")
    assert "Interior images are not available" in resp.anti_hallucination_guidance
