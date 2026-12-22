import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.schemas.agent_tools import GetPropertyLocationToolInput
from app.services.agent.dispatcher import dispatch_agent_tool
from app.services.agent.tools import tool_get_property_location
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.session_state import SessionState


@pytest.fixture(scope="module")
def dataset() -> DemoDatasetService:
    svc = DemoDatasetService(str(BACKEND_ROOT.parent / "BrainMagic_RealEstate_Updated.xlsx"))
    svc.load_dataset()
    DemoDatasetService._instance = svc
    return svc


def test_correct_address_for_selected_project_id(dataset: DemoDatasetService):
    resp = dispatch_agent_tool(None, "get_property_location", {"project_id": "BM-0003"})
    assert resp.success is True
    assert resp.data["project_id"] == "BM-0003"
    assert resp.data["project_name"] == "Residential Property 3"
    assert resp.data["city"] == "New Delhi"
    assert resp.data["locality"] == "Mayur Vihar"
    assert resp.data["full_address"] == "No. 29, Maple Grove Street, Mayur Vihar, New Delhi, Delhi 110091, India"
    assert resp.data["address_precision_sufficient"] is True
    assert resp.data["google_maps_url"].startswith("https://www.google.com/maps/search/?api=1&query=")


def test_no_cross_property_address_leakage(dataset: DemoDatasetService):
    palm = dispatch_agent_tool(None, "get_property_location", {"project_id": "BM-0003"}).data
    brook = dispatch_agent_tool(None, "get_property_location", {"project_id": "BM-0006"}).data
    ivory = dispatch_agent_tool(None, "get_property_location", {"project_id": "BM-0010"}).data

    assert palm["full_address"] != brook["full_address"] != ivory["full_address"]
    assert "Mayur Vihar" in palm["full_address"]
    assert "Whitefield" in brook["full_address"]
    assert "Vasant Kunj" in ivory["full_address"]


def test_location_context_memory_and_ambiguous_missing_selection(dataset: DemoDatasetService):
    # Empty selection asks which property the customer means
    missing = tool_get_property_location(None, GetPropertyLocationToolInput())
    assert missing.success is False
    assert "which property" in missing.error_message.lower()

    # Remembered selected property resolves exact Project_ID
    state = SessionState(session_id="loc-ctx-1")
    state.set_selected_property({"project_id": "BM-0006", "project_name": "Residential Property 6"})
    selected = state.get_selected_property()
    resolved = dispatch_agent_tool(None, "get_property_location", {"project_id": selected["project_id"]})
    assert resolved.success is True
    assert resolved.data["project_id"] == "BM-0006"


def test_incomplete_address_disables_google_maps_link(dataset: DemoDatasetService):
    dataset.projects["BM-TEMP-INCOMPLETE"] = {
        "Project_ID": "BM-TEMP-INCOMPLETE",
        "Project_Name": "Incomplete Test Project",
        "City": "Bengaluru",
        "Locality": "Whitefield",
        "State": "Karnataka",
        "Full_Address": "Bengaluru",  # too vague / missing street & locality
    }
    try:
        res = dataset.get_property_location("BM-TEMP-INCOMPLETE")
        assert res["success"] is True
        assert res["address_precision_sufficient"] is False
        assert res["google_maps_url"] is None
        assert "not sufficiently detailed" in res["voice_summary"].lower()
    finally:
        dataset.projects.pop("BM-TEMP-INCOMPLETE", None)


def test_nearby_facilities_grounded_and_no_unsolicited_cards_or_galleries(dataset: DemoDatasetService):
    resp = dispatch_agent_tool(
        None,
        "get_property_location",
        {"project_id": "BM-0003", "include_nearby_query": True},
    )
    assert resp.success is True
    assert resp.data["nearby_facilities_verified"] is False
    assert "not available" in resp.data["nearby_facilities_note"].lower()
    assert "not available" in resp.data["voice_summary"].lower()
    # Must never include unsolicited galleries or search recommendation lists
    assert "images" not in resp.data
    assert "properties" not in resp.data
