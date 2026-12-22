"""Phase 10.1 Regression Tests: Universal Conversation Intelligence, Memory & Multi-Turn Accuracy."""
from app.schemas.agent_tools import (
    GetPropertyDetailsToolInput,
    GetPropertyLocationToolInput,
    SearchPropertiesToolInput,
    ShowPropertyImagesToolInput,
)
from app.services.agent.tools import (
    tool_get_property_details,
    tool_get_property_location,
    tool_search_properties,
    tool_show_property_images,
)
from app.services.real_estate.conversation_engine import (
    extract_multi_attribute_requirements,
    is_repeat_response_request,
)
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.real_estate.phase10_final_guard import (
    is_readonly_customer_question,
    resolve_named_visit,
    restore_cleared_requirements,
)
from app.services.voice.orchestrator import VoiceSessionOrchestrator


def test_phase10_1_filter_reset_then_new_explicit_filters_retained():
    """T21 filter reset must not block T22 explicit Ready-to-Move + Fully Furnished filters."""
    orch = VoiceSessionOrchestrator(session_id="p10-1-t21-t22", driver=None, db=None)
    state = orch.session_state

    extract_multi_attribute_requirements(
        "I am looking for villas in Chennai.",
        state,
    )
    prev = state.requirements.model_copy(deep=True)
    ext21 = extract_multi_attribute_requirements(
        "Don't apply any filters. Show me all residential properties in Chennai.",
        state,
    )
    restore_cleared_requirements(
        state.requirements,
        prev,
        updated_fields=ext21.get("updated_fields"),
    )
    assert "property_status" in state.requirements.no_preference_fields
    assert "furnishing" in state.requirements.no_preference_fields

    prev2 = state.requirements.model_copy(deep=True)
    ext22 = extract_multi_attribute_requirements(
        "I only want ready-to-move and fully furnished villas.",
        state,
    )
    restore_cleared_requirements(
        state.requirements,
        prev2,
        updated_fields=ext22.get("updated_fields"),
    )
    assert state.requirements.property_status == "Ready to Move"
    assert str(state.requirements.furnishing).lower() == "fully furnished"
    assert "property_status" not in state.requirements.no_preference_fields
    assert "furnishing" not in state.requirements.no_preference_fields

    resp = tool_search_properties(
        None,
        SearchPropertiesToolInput(
            city=state.requirements.preferred_city,
            property_type=state.requirements.property_type,
            property_status=state.requirements.property_status,
            furnishing=state.requirements.furnishing,
            show_all=True,
        ),
    )
    ids = [p["project_id"] for p in (resp.data or {}).get("all_matches", [])]
    assert ids == ["BM-0106"]


def test_phase10_1_ordinal_pronoun_and_all_four_villas_context():
    """Ordinal ('second property'), pronoun ('its front elevation and amenities'), and 'all four villas' resolve accurately."""
    orch = VoiceSessionOrchestrator(session_id="p10-1-ctx", driver=None, db=None)
    state = orch.session_state

    # Search Chennai villas (4 matches: BM-0101, BM-0106, BM-0111, BM-0116)
    resp = tool_search_properties(
        None,
        SearchPropertiesToolInput(city="Chennai", property_type="Villa", show_all=True),
    )
    all_m = (resp.data or {}).get("all_matches") or []
    assert [p["project_id"] for p in all_m] == ["BM-0101", "BM-0106", "BM-0111", "BM-0116"]
    state.set_search_context(
        criteria={"city": "Chennai", "property_type": "Villa"},
        recommended=all_m[:3],
        all_matches=all_m,
    )

    # All four villas front elevation
    ctx_all = orch.resolve_readonly_turn_context("Show me the front elevation of all four villas.")
    assert ctx_all is not None
    assert ctx_all["action"] == "show_multi_property_images"
    assert [p["project_id"] for p in ctx_all["properties"]] == ["BM-0101", "BM-0106", "BM-0111", "BM-0116"]

    # Second property
    ctx_2nd = orch.resolve_readonly_turn_context("Show me the front elevation of the second property.")
    assert ctx_2nd is not None
    assert ctx_2nd["property"]["project_id"] == "BM-0106"
    assert ctx_2nd["image_filter"] == "FRONT_ELEVATION"

    # Pronoun follow-up keeps BM-0106
    ctx_pron = orch.resolve_readonly_turn_context("Show me its exterior and interior pictures only.")
    assert ctx_pron is not None
    assert ctx_pron["property"]["project_id"] == "BM-0106"
    assert ctx_pron["image_filter"] == "EXTERIOR_AND_INTERIOR"

    # Meta question does not wipe selected_property
    ctx_meta = orch.resolve_readonly_turn_context("What happens during a site visit?")
    assert ctx_meta is None or ctx_meta.get("status") != "unresolved"
    assert state.selected_property["project_id"] == "BM-0106"


def test_phase10_1_repeat_and_preference_history_recall():
    """Repeat requests and initial/current preference queries return structured session memory."""
    orch = VoiceSessionOrchestrator(session_id="p10-1-recall", driver=None, db=None)
    state = orch.session_state

    assert is_repeat_response_request("I didn't get your voice. Please repeat.")
    assert is_repeat_response_request("I couldn't hear you. Can you repeat that?")

    extract_multi_attribute_requirements(
        "I am looking for a 2 or 3 BHK apartment in Bangalore within 1 crore.",
        state,
    )
    state.record_verified_response(
        turn_id="turn_1",
        text="Found 6 matching apartments in Bengaluru within 1 crore.",
        tool_name="search_properties",
        property_ids=["BM-0006"],
    )

    rep_ctx = orch.resolve_readonly_turn_context("Please repeat your previous answer.")
    assert rep_ctx and rep_ctx["action"] == "repeat_last_response"
    assert "Found 6 matching apartments" in rep_ctx["text"]

    # Change requirements -> repeat is cleared for old revision, initial memory preserved
    extract_multi_attribute_requirements("Instead of Bangalore, I prefer Chennai villas.", state)
    hist_ctx = orch.resolve_readonly_turn_context("What was my original budget and property preference?")
    assert hist_ctx and hist_ctx["action"] == "recall_preferences"
    assert hist_ctx["scope"] == "initial"
    assert "Bengaluru" in hist_ctx["summary"]

    curr_ctx = orch.resolve_readonly_turn_context("What are my current search preferences?")
    assert curr_ctx and curr_ctx["action"] == "recall_preferences"
    assert curr_ctx["scope"] == "current"
    assert "Chennai" in curr_ctx["summary"]


def test_phase10_1_multi_category_nearby_and_details_advantages():
    """Nearby location summary covers all categories with disclaimer, and details include advantages/limitations."""
    loc_resp = tool_get_property_location(
        None,
        GetPropertyLocationToolInput(project_id="BM-0022", include_nearby_query=True),
    )
    assert loc_resp.success
    data = loc_resp.data or {}
    assert "nearby_facilities_grouped" in data
    assert "approximate straight-line distances from the locality reference point" in data["voice_summary"]

    det_resp = tool_get_property_details(None, GetPropertyDetailsToolInput(unit_id="BM-0022"))
    assert det_resp.success
    det = det_resp.data or {}
    assert det.get("advantages")
    assert det.get("limitations")

    # Residential Property 15 explicit visit + Cedarbrook details
    ds = DemoDatasetService.get_instance()
    visit = resolve_named_visit(ds, "Before making a decision, I would like to visit Residential Property 15.")
    assert visit and visit["project_id"] == "BM-0015"
    assert is_readonly_customer_question("What are my current search preferences?")
