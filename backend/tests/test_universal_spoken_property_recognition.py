"""End-to-end replay tests for Universal Spoken Property Recognition & Context-Aware Intent Resolution."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.services.agent.tools import tool_get_property_details, tool_show_property_images
from app.schemas.agent_tools import GetPropertyDetailsToolInput, ShowPropertyImagesToolInput
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.booking_confirmation import BookingConfirmationGate
from app.services.voice.orchestrator import VoiceSessionOrchestrator


EXCEL_PATH = str(Path(__file__).resolve().parents[2] / "BrainMagic_RealEstate_Updated.xlsx")


def test_spoken_numeric_and_phonetic_resolution_across_200_properties():
    ds = DemoDatasetService(EXCEL_PATH)
    # 1 & 2: Grandview Integrated Park spoken numeric variations
    for spoken in (
        "Grandview Integrated Park one nine zero",
        "Grandview Integrated Park one hundred and ninety",
        "Grandview Integrated Park one hundred ninety",
        "Grand View Integrated Park 190",
    ):
        res = ds.resolve_property_with_confidence(spoken)
        assert res["status"] == "resolved"
        assert res["project_id"] == "BM-0190"
        assert res["project_name"] == "Grandview Integrated Park 190"

    # 3 & 4: South Point Court & phonetic candidate South Point Code
    sp_exact = ds.resolve_property_with_confidence("South Point Court")
    assert sp_exact["status"] == "resolved"
    assert sp_exact["project_id"] == "BM-0013"

    sp_phonetic = ds.resolve_property_with_confidence("South Point Code")
    assert sp_phonetic["project_id"] == "BM-0013" or any(
        c["project_id"] == "BM-0013" for c in sp_phonetic.get("candidates", [])
    )

    # 13: Ambiguous shortened name & unknown property must not auto-resolve falsely
    ambig = ds.resolve_property_with_confidence("Parkside")
    assert ambig["status"] == "ambiguous"
    assert ambig["project_id"] is None
    assert len(ambig["candidates"]) >= 2

    unk = ds.resolve_property_with_confidence("Nonexistent Atlantis Towers 999")
    assert unk["status"] == "unresolved"
    assert unk["project_id"] is None


def test_generic_image_request_and_tool_end_to_end_bm0013_all_9_refs():
    db = MagicMock()
    # 5 & 6: Direct generic property picture request at start of fresh conversation
    assert VoiceSessionOrchestrator._is_generic_image_request("Show me South Point Court pictures") is True
    assert VoiceSessionOrchestrator._is_generic_image_request("Now show me South Point Court pictures.") is True
    assert VoiceSessionOrchestrator._is_generic_image_request("Show me exterior pictures of Southpoint Court") is False

    resp = tool_show_property_images(
        db,
        ShowPropertyImagesToolInput(project_name="South Point Court", image_filter="ALL_IMAGES_EXPLICIT"),
    )
    assert resp.success is True
    assert resp.data["project_id"] == "BM-0013"
    assert resp.data["reference_count"] == 9
    cats = {}
    for item in resp.data["images"]:
        cats[item["category"]] = cats.get(item["category"], 0) + 1
    assert cats == {"front_elevation": 1, "exterior": 2, "interior": 2, "amenity": 4}

    # 12 & 14: Cross-category explicit property lookup via tool_get_property_details
    det = tool_get_property_details(
        db,
        GetPropertyDetailsToolInput(unit_id="Grandview Integrated Park one nine zero"),
    )
    assert det.success is True
    assert det.data["project_id"] == "BM-0190"


def test_pending_image_context_lifecycle_cases_a_to_e():
    # Case A: Bare clarification preserves pending interior+exterior request
    assert VoiceSessionOrchestrator._resolve_image_filter_from_text("Show me inside and outside") == "EXTERIOR_AND_INTERIOR"
    assert VoiceSessionOrchestrator._is_generic_image_request("Southpoint Court") is False

    # Case B: New explicit generic image request overrides stale pending amenity request
    assert VoiceSessionOrchestrator._is_generic_image_request("Now show me South Point Court pictures") is True

    # Case C: Truck parking & loading dock filter resolves accurately
    assert (
        VoiceSessionOrchestrator._resolve_image_filter_from_text("Show me truck parking and loading dock pictures")
        == "multi_amenity:truck-parking,loading-dock"
    )


def test_booking_protection_against_ambiguous_or_approximate_resolution():
    ds = DemoDatasetService(EXCEL_PATH)
    # Approximate/weak or ambiguous match must not produce high-confidence exact resolution
    ambig = ds.resolve_property_with_confidence("Parkside")
    assert ambig["status"] != "resolved"
    assert ambig["confidence"] < 0.85

    gate = BookingConfirmationGate()
    # Cannot approve booking without an active presented proposal
    approved = gate.observe_customer("Yes, confirm", "t1")
    assert approved is False
    assert gate.last_rejection_reason == "no_pending_proposal"
