"""Focused regression tests for Final Consolidated Bug Corrections (P1 Search, Memory, Knowledge, Comparison)."""
from pathlib import Path
from unittest.mock import MagicMock

from app.schemas.agent_tools import GetPropertyDetailsToolInput
from app.services.agent.tools import tool_get_property_details
from app.services.real_estate.conversation_engine import extract_multi_attribute_requirements
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.real_estate.requirements import ExtractedCustomerRequirements
from app.services.voice.booking_confirmation import BookingConfirmationGate
from app.services.voice.orchestrator import VoiceSessionOrchestrator
from app.services.voice.session_state import SessionState


EXCEL_PATH = str(Path(__file__).resolve().parents[2] / "BrainMagic_RealEstate_Updated.xlsx")


def test_consistent_70l_search_and_no_hidden_ready_to_move_from_general_question():
    state = SessionState(session_id="test-conv-a-vs-b")
    # General knowledge question must NOT inject property_status='Ready to Move'
    extract_multi_attribute_requirements(
        "What is the difference between ready to move and under construction property?",
        state,
    )
    assert state.requirements.property_status is None

    extract_multi_attribute_requirements(
        "I have a budget of seventy lakhs. I need a two BHK apartment in Bangalore with a swimming pool and gym.",
        state,
    )
    assert state.requirements.preferred_city == "Bengaluru"
    assert state.requirements.configuration_type == "2 BHK"
    assert float(state.requirements.budget_max) == 7_000_000.0
    assert state.requirements.property_status is None

    ds = DemoDatasetService(EXCEL_PATH)
    res = ds.search_properties(
        city=state.requirements.preferred_city,
        property_type="Apartment",
        bhk=2,
        max_budget=7_000_000,
        amenities=["Swimming Pool", "Gym"],
        property_status=state.requirements.property_status,
        limit=10,
    )
    assert {r["project_id"] for r in res} == {"BM-0006", "BM-0070", "BM-0086"}


def test_one_ninety_spoken_and_asr_extra_word_and_city_qualified_clarification():
    ds = DemoDatasetService(EXCEL_PATH)
    for variant in (
        "Grandview Integrated Park one ninety",
        "Grandview Integrated Park one nine zero",
        "Grandview Integrated Park one hundred and ninety",
        "Grandview Integrated Park 190",
    ):
        res = ds.resolve_property_with_confidence(variant)
        assert res["status"] == "resolved"
        assert res["project_id"] == "BM-0190"

    # Extra ASR word "power" surfaces BM-0190 as top candidate without unsafe auto-booking
    asr = ds.resolve_property_with_confidence("Grandview Integrated Power Park one ninety")
    assert asr["project_id"] == "BM-0190" or any(
        c["project_id"] == "BM-0190" for c in asr.get("candidates", [])
    )

    # City-qualified phonetic/short match: "South Point Code in Bangalore"
    sp_blr = ds.resolve_property_with_confidence("South Point Code in Bangalore")
    assert sp_blr["project_id"] == "BM-0013" or (
        sp_blr.get("candidates") and sp_blr["candidates"][0]["project_id"] == "BM-0013"
    )

    # Ambiguous & unknown
    assert ds.resolve_property_with_confidence("Parkside")["status"] == "ambiguous"
    assert ds.resolve_property_with_confidence("Atlantis Unknown 999")["status"] == "unresolved"


def test_safe_clarification_message_preserved_and_internal_errors_redacted():
    db = MagicMock()
    resp = tool_get_property_details(db, GetPropertyDetailsToolInput(unit_id="South Point Code"))
    assert resp.success is False
    assert resp.data and resp.data.get("clarification_required") is True
    assert "Southpoint Court" in (resp.error_message or "")

    safe_payload = VoiceSessionOrchestrator._customer_safe_tool_result(resp.model_dump())
    assert "Southpoint Court" in safe_payload["error_message"]

    # Internal exception traces must still be redacted
    leaky = VoiceSessionOrchestrator._customer_safe_tool_result(
        {"tool_name": "get_property_details", "success": False, "error_message": "Traceback sqlite3.OperationalError at C:\\app\\db.py"}
    )
    assert leaky["error_message"] == "That information is temporarily unavailable."

    # Clarification does not authorize booking
    gate = BookingConfirmationGate()
    assert gate.observe_customer("Yes, that one", "t1") is False
    assert gate.state == "IDLE"


def test_five_omitted_fields_restored_pii_protected_and_complete_comparison():
    ds = DemoDatasetService(EXCEL_PATH)
    det = ds.get_property_details("BM-0013")
    assert det is not None
    assert det["quoted_rate_inr_per_sqft"] == 5190
    assert det["market_reference_rate_psf"] == 11221
    assert det["price_reference_date"] == "2026-12-03"
    assert det["units_or_plots"] == 66
    assert det["amenity_highlights"] == "Clubhouse and Jogging Track"
    assert abs(det["calculated_rate_inr_per_sqft"] - 5189.87) < 0.05
    assert "consultant_email" not in det
    assert "Consultant_Email" not in det

    cmp_res = ds.compare_properties(["BM-0006", "BM-0086", "BM-0070"])
    assert cmp_res["success"] is True
    assert cmp_res["comparison_count"] == 3
    by_id = {p["project_id"]: p for p in cmp_res["properties"]}
    assert by_id["BM-0006"]["area_sqft"] == 1200
    assert by_id["BM-0086"]["area_sqft"] == 970
    assert by_id["BM-0006"]["furnishing"] == "Fully furnished"
    assert by_id["BM-0086"]["furnishing"] == "Semi-furnished"
    assert by_id["BM-0070"]["property_status"] == "Under Construction"
    assert cmp_res["comparison_differences"]["lowest_price_property"] == "Northgate Terraces"
    assert cmp_res["comparison_differences"]["largest_area_property"] == "Bluecrest Crest"
    assert cmp_res["comparison_differences"]["price_spread_inr"] == 250000.0
    assert cmp_res["comparison_differences"]["area_spread_sqft"] == 290.0
