"""Phase 10.2 Generalized Semantic Intelligence Regression Tests."""
from app.services.real_estate.conversation_engine import extract_multi_attribute_requirements
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.real_estate.phase10_final_guard import (
    is_readonly_customer_question,
    resolve_named_visit,
)
from app.services.real_estate.semantic_nlu import analyze_customer_turn
from app.services.voice.orchestrator import VoiceSessionOrchestrator


def test_phase10_2_semantic_image_and_compound_actions():
    """Indirect image phrasing ('inside the community', 'looks from outside') & compound multi-action queries resolve cleanly."""
    ds = DemoDatasetService.get_instance()
    orch = VoiceSessionOrchestrator(session_id="p10-2-img-compound", driver=None, db=None)

    ctx_am = orch.resolve_readonly_turn_context(
        "Show me the facilities available inside the community of Rosewood Green City."
    )
    assert ctx_am is not None
    assert ctx_am["property"]["project_id"] == "BM-0164"
    assert ctx_am["image_filter"] == "AMENITIES"

    ctx_ext = orch.resolve_readonly_turn_context(
        "Show me how the building looks from outside at Harbor Meadows."
    )
    assert ctx_ext and ctx_ext["property"]["project_id"] == "BM-0015"
    assert ctx_ext["image_filter"] == "EXTERIOR"

    ctx_comp = orch.resolve_readonly_turn_context(
        "Can you show me the outside and inside of Harbor Meadows, tell me its price and check whether there is a school or hospital nearby?"
    )
    assert ctx_comp and ctx_comp["property"]["project_id"] == "BM-0015"
    assert ctx_comp["image_filter"] == "EXTERIOR_AND_INTERIOR"
    assert {"show_property_images", "get_property_details", "get_property_location"}.issubset(set(ctx_comp["actions"]))
    assert "School" in ctx_comp["requested_facility_categories"]
    assert "Hospital" in ctx_comp["requested_facility_categories"]


def test_phase10_2_preference_recall_word_order_independent():
    """Initial & current preference recall work regardless of phrasing or word order."""
    orch = VoiceSessionOrchestrator(session_id="p10-2-recall", driver=None, db=None)
    st = orch.session_state
    extract_multi_attribute_requirements("I want a 2 BHK apartment in Bengaluru within 1 crore.", st)
    extract_multi_attribute_requirements("Instead of Bengaluru, I prefer Chennai villas up to 3 crore.", st)

    for q in (
        "What filters are currently active?",
        "What exactly are you searching for right now?",
        "What restrictions have I given you?",
        "Can you remind me of my latest preferences?",
    ):
        ctx = orch.resolve_readonly_turn_context(q)
        assert ctx and ctx["scope"] == "current"
        assert "Chennai" in ctx["summary"]

    for q in (
        "What was I looking for when we started?",
        "Have I changed my budget?",
        "Which city did I choose first?",
    ):
        ctx = orch.resolve_readonly_turn_context(q)
        assert ctx and ctx["scope"] == "initial"
        assert "Bengaluru" in ctx["summary"]


def test_phase10_2_named_visit_and_ambiguity_guards():
    """Natural visit expressions ('tour', 'someone show me') resolve verified properties and preserve ambiguity guards."""
    ds = DemoDatasetService.get_instance()
    v1 = resolve_named_visit(ds, "I'd like to tour Cedarbrook Villa Estates.")
    assert v1 and v1["project_id"] == "BM-0111"

    v2 = resolve_named_visit(ds, "Can someone show me Harbor Meadows?")
    assert v2 and v2["project_id"] == "BM-0015"

    sem_amb = analyze_customer_turn("Tell me about Southpoint.", dataset=ds)
    assert sem_amb.clarification_required is True
    assert sem_amb.property_resolution.get("status") == "ambiguous"
    assert is_readonly_customer_question("What filters are currently active right now?")
