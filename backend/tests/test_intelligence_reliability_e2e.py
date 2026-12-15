"""Conversation-level Intelligence Reliability E2E & 200-Property Global Lookup Audit."""
from pathlib import Path
from unittest.mock import MagicMock

from app.schemas.agent_tools import (
    GetPropertyDetailsToolInput,
    SearchPropertiesToolInput,
    ShowPropertyImagesToolInput,
)
from app.services.agent.tools import (
    tool_get_property_details,
    tool_search_properties,
    tool_show_property_images,
)
from app.services.real_estate.conversation_engine import extract_multi_attribute_requirements
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.booking_confirmation import BookingConfirmationGate
from app.services.voice.orchestrator import VoiceSessionOrchestrator
from app.services.voice.session_state import SessionState


EXCEL_PATH = str(Path(__file__).resolve().parents[2] / "BrainMagic_RealEstate_Updated.xlsx")


def _make_orchestrator():
    orch = object.__new__(VoiceSessionOrchestrator)
    orch.session_id = "test-e2e-reliability"
    orch.company_id = None  # Explicit platform test context.
    orch.session_state = SessionState(session_id="test-e2e-reliability")
    orch.booking_confirmation = BookingConfirmationGate()
    orch.transcript_entries = []
    orch._turn_readonly_cache = {}
    orch._turn_readonly_resolution = None
    orch._turn_property_lookup_settled = False
    return orch


def test_scenario_a_b_c_d_e_conversation_flow():
    ds = DemoDatasetService(EXCEL_PATH)
    orch = _make_orchestrator()
    db = MagicMock()

    # E. General knowledge question does NOT mutate search filters
    extract_multi_attribute_requirements(
        "What is the difference between a villa and an apartment?",
        orch.session_state,
    )
    assert orch.session_state.requirements.property_status is None

    # A. Begin with Rs 70 lakh apartment search -> returns BM-0006, BM-0070, BM-0086
    search_res = ds.search_properties(
        city="Bengaluru",
        property_type="Apartment",
        bhk=2,
        max_budget=7_000_000,
        amenities=["Swimming Pool", "Gym"],
        limit=10,
    )
    assert {r["project_id"] for r in search_res} == {"BM-0006", "BM-0070", "BM-0086"}
    orch.session_state.set_search_context(
        criteria={"city": "Bengaluru", "max_budget": 7_000_000},
        recommended=search_res[:3],
        all_matches=search_res,
        total_matches=len(search_res),
    )

    # B. Ask about "South Point" -> ambiguous candidates are actual Southpoint properties (NOT Brookfield Point)
    res_sp = orch.resolve_readonly_turn_context("Tell me everything about South Point.")
    assert res_sp is not None
    assert res_sp["status"] == "ambiguous"
    cand_names = [c["project_name"] for c in res_sp["candidates"]]
    assert "Southpoint Court" in cand_names
    assert "Brookfield Point" not in cand_names
    assert orch.session_state.get_selected_property() is None

    # Clarify "South Point Court" -> resolves BM-0013 globally outside 70L 2BHK pool+gym results
    res_spc = orch.resolve_readonly_turn_context("Tell me everything about South Point Court.")
    assert res_spc is not None
    assert res_spc["status"] == "resolved"
    assert res_spc["property"]["project_id"] == "BM-0013"
    assert orch.session_state.get_selected_property()["project_id"] == "BM-0013"

    # J. Read-only entity clarification cannot approve or commit an appointment
    assert orch.booking_confirmation.observe_customer("Yes, that one", "t_clarify") is False
    assert orch.booking_confirmation.state == "IDLE"

    # G & H. Switch to industrial Grandview Integrated Park 190 via spoken-number / ASR variation
    res_gv = orch.resolve_readonly_turn_context("Tell me about grandly integrated park one nine zero.")
    assert res_gv is not None
    assert res_gv["status"] == "resolved"
    assert res_gv["property"]["project_id"] == "BM-0190"

    # C. Switch back to Southpoint Court pictures -> 9 refs, then interiors+exteriors -> 4, then clubhouse+jogging track -> 2
    res_img_all = orch.resolve_readonly_turn_context("Show me the South Point Court pictures.")
    assert res_img_all["status"] == "resolved"
    assert res_img_all["property"]["project_id"] == "BM-0013"
    assert res_img_all["image_filter"] == "ALL_IMAGES_EXPLICIT"

    imgs_all = tool_show_property_images(db, ShowPropertyImagesToolInput(project_name="South Point Court", image_filter="ALL_IMAGES_EXPLICIT"))
    assert imgs_all.success is True and imgs_all.data["reference_count"] == 9

    imgs_int_ext = tool_show_property_images(
        db,
        ShowPropertyImagesToolInput(
            project_id=orch.session_state.get_selected_property()["project_id"],
            image_filter=orch._resolve_image_filter_from_text("Show me available interiors and exteriors."),
        ),
    )
    assert imgs_int_ext.success is True and imgs_int_ext.data["reference_count"] == 4

    imgs_amen = tool_show_property_images(
        db,
        ShowPropertyImagesToolInput(
            project_id=orch.session_state.get_selected_property()["project_id"],
            image_filter=orch._resolve_image_filter_from_text("Show me the clubhouse and jogging track."),
        ),
    )
    assert imgs_amen.success is True and imgs_amen.data["reference_count"] == 2

    # D. Unknown property clears stale selected_property so no silent fallback occurs
    res_unk = orch.resolve_readonly_turn_context("Tell me about Atlantis Unknown Tower.")
    assert res_unk is not None and res_unk["status"] == "unresolved"
    assert orch.session_state.get_selected_property() is None


def test_dataset_wide_200_property_global_lookup_and_image_audit():
    ds = DemoDatasetService(EXCEL_PATH)
    orch = _make_orchestrator()
    # Set restrictive industrial search context (Whitefield / Industrial) to prove global lookup ignores it
    ind_props = ds.search_properties(property_category="Industrial", limit=3)
    orch.session_state.set_search_context(
        criteria={"property_category": "Industrial", "city": "Chennai"},
        recommended=ind_props,
        all_matches=ind_props,
        total_matches=len(ind_props),
    )

    resolved_count = 0
    image_ok_count = 0
    for pid, proj in ds.projects.items():
        name = proj["Project_Name"]
        res = orch.resolve_readonly_turn_context(f"Tell me everything about {name}.")
        assert res is not None and res["status"] == "resolved", f"Failed global lookup for {pid}: {name}"
        assert res["property"]["project_id"] == pid
        resolved_count += 1
        imgs = ds.get_property_images(pid, "ALL_IMAGES_EXPLICIT")
        assert imgs["success"] is True and imgs["has_images"] is True
        image_ok_count += 1

    assert resolved_count == 200
    assert image_ok_count == 200


def test_split_utterance_search_refinement_updates_exact_matches():
    ds = DemoDatasetService(EXCEL_PATH)
    orch = _make_orchestrator()

    extract_multi_attribute_requirements(
        "I need two BHK apartment in Bangalore.",
        orch.session_state,
    )
    req = orch.session_state.requirements
    bhk_val = int(req.configuration_type[0]) if req.configuration_type and req.configuration_type[0].isdigit() else None
    assert bhk_val == 2
    initial_matches = ds.search_properties(
        city=req.preferred_city,
        property_type=req.property_type,
        bhk=bhk_val,
        limit=20,
    )
    assert len(initial_matches) == 6
    orch.session_state.set_search_context(
        criteria={"city": req.preferred_city, "property_type": req.property_type, "bhk": bhk_val},
        recommended=initial_matches[:3],
        all_matches=initial_matches,
        total_matches=len(initial_matches),
    )

    extract_multi_attribute_requirements(
        "Below seventy lakhs with a swimming pool and gym.",
        orch.session_state,
    )
    req = orch.session_state.requirements
    assert int(req.budget_max) == 7_000_000
    assert set(req.desired_amenities) == {"Swimming Pool", "Gym"}

    refined_matches = ds.search_properties(
        city=req.preferred_city,
        property_type=req.property_type,
        bhk=bhk_val,
        max_budget=int(req.budget_max),
        amenities=req.desired_amenities,
        limit=20,
    )
    assert {r["project_id"] for r in refined_matches} == {"BM-0006", "BM-0070", "BM-0086"}


def test_clarification_required_returns_candidate_properties_without_stale_fallback():
    db = MagicMock()
    res = tool_get_property_details(
        db,
        GetPropertyDetailsToolInput(unit_id="South Point"),
    )
    assert res.success is False
    assert res.data.get("clarification_required") is True
    props = res.data.get("properties")
    assert isinstance(props, list) and len(props) == 3
    returned_ids = {p["project_id"] for p in props}
    assert returned_ids == {"BM-0013", "BM-0063", "BM-0154"}
    assert "BM-0006" not in returned_ids


def test_phonetic_grandview_190_resolution_and_unknown_clears_stale_context():
    ds = DemoDatasetService(EXCEL_PATH)
    orch = _make_orchestrator()
    bp = ds.get_property_details("BM-0006")
    orch.session_state.set_selected_property(bp)

    res_gv = orch.resolve_readonly_turn_context("Tell me about Grand View Integrated Port One Ninety.")
    assert res_gv is not None
    assert res_gv["status"] == "resolved"
    assert res_gv["property"]["project_id"] == "BM-0190"
    assert orch.session_state.get_selected_property()["project_id"] == "BM-0190"

    res_unk = orch.resolve_readonly_turn_context("Tell me about Atlantis Unknown Tower.")
    assert res_unk is not None
    assert res_unk["status"] == "unresolved"
    assert orch.session_state.get_selected_property() is None


def test_benchmark_4_bengaluru_4bhk_1cr_zero_match_explains_alternatives():
    res = tool_search_properties(
        None,
        SearchPropertiesToolInput(
            city="Bangalore",
            property_type="Apartment",
            configuration_type="4BHK",
            max_budget=10_000_000,
        ),
    )
    assert res.success is True
    assert res.data["total_matches"] == 0
    assert res.data["properties"] == []
    assert "budget" in (res.data.get("limiting_constraints") or [])
    grounding = res.data.get("voice_grounding") or ""
    assert "Clearwater Estate" in grounding
    assert "Would you like me to relax" in grounding
