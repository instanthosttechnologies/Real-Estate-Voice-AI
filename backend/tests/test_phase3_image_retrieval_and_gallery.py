import asyncio
import json
import uuid

import pytest

from app.schemas.agent_tools import ShowPropertyImagesToolInput
from app.services.agent.tools import tool_show_property_images
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.base import (
    ToolUseRequestPayload,
    TranscriptDeltaPayload,
    VoiceEventType,
    VoiceServerEvent,
)
from app.services.voice.orchestrator import VoiceSessionOrchestrator


class _ImgDriver:
    provider_name = "mock"
    model_id = "test"

    def __init__(self, events):
        self.events = list(events)
        self.tool_results = []

    async def receive_events(self, _session_id):
        for evt in self.events:
            yield evt

    async def send_tool_result(self, **kwargs):
        self.tool_results.append(kwargs)

    async def end_session(self, _session_id):
        return None


def _enable_dev_images(monkeypatch):
    monkeypatch.setattr("app.services.real_estate.demo_dataset.settings.ENVIRONMENT", "development")
    monkeypatch.setattr("app.services.real_estate.demo_dataset.settings.DEMO_DATASET_MODE", True)
    monkeypatch.setattr("app.services.real_estate.demo_dataset.settings.ILLUSTRATIVE_DEMO_IMAGES", True)


def test_complete_200_property_image_routing_audit(monkeypatch):
    _enable_dev_images(monkeypatch)
    svc = DemoDatasetService.get_instance()
    assert len(svc.projects) == 200

    fe_total = 0
    ext_total = 0
    int_total = 0
    amen_total = 0

    for pid, proj in svc.projects.items():
        fe = svc.get_property_images(pid, image_filter="FRONT_ELEVATION")
        ext = svc.get_property_images(pid, image_filter="EXTERIOR")
        intr = svc.get_property_images(pid, image_filter="INTERIOR")
        amen = svc.get_property_images(pid, image_filter="amenities")
        all_imgs = svc.get_property_images(pid, image_filter="ALL_IMAGES_EXPLICIT")

        assert fe["reference_count"] == 1
        assert all(img["category"] == "front_elevation" and img["project_id"] == pid for img in fe["images"])
        assert ext["reference_count"] == 2
        assert all(img["category"] == "exterior" and img["project_id"] == pid for img in ext["images"])
        assert all(img["category"] == "interior" and img["project_id"] == pid for img in intr["images"])
        assert amen["reference_count"] == 4
        assert all(img["category"] == "amenity" and img["project_id"] == pid for img in amen["images"])
        assert all_imgs["reference_count"] == (
            fe["reference_count"] + ext["reference_count"] + intr["reference_count"] + amen["reference_count"]
        )

        fe_total += fe["reference_count"]
        ext_total += ext["reference_count"]
        int_total += intr["reference_count"]
        amen_total += amen["reference_count"]

    assert fe_total == 200
    assert ext_total == 400
    assert int_total == 376
    assert amen_total == 800
    assert fe_total + ext_total + int_total + amen_total == 1776


def test_southpoint_court_individual_and_combined_image_requests(monkeypatch):
    _enable_dev_images(monkeypatch)
    svc = DemoDatasetService.get_instance()

    # Exterior only: preserves both slots even with shared URL
    ext = svc.get_property_images("BM-0013", image_filter="EXTERIOR")
    assert ext["reference_count"] == 2
    assert ext["unique_url_count"] == 1
    assert [img["label"] for img in ext["images"]] == ["Exterior View 1", "Exterior View 2"]

    # Interior only
    intr = svc.get_property_images("BM-0013", image_filter="INTERIOR")
    assert intr["reference_count"] == 2
    assert [img["category"] for img in intr["images"]] == ["interior", "interior"]

    # Combined Exterior + Interior: 4 references, 3 unique URLs
    comb = svc.get_property_images("BM-0013", image_filter="EXTERIOR_AND_INTERIOR")
    assert comb["reference_count"] == 4
    assert comb["unique_url_count"] == 3
    assert [img["category"] for img in comb["images"]] == ["exterior", "exterior", "interior", "interior"]

    # Front elevation + Interior
    fe_int = svc.get_property_images("BM-0013", image_filter="FRONT_ELEVATION_AND_INTERIOR")
    assert fe_int["reference_count"] == 3
    assert [img["category"] for img in fe_int["images"]] == ["front_elevation", "interior", "interior"]

    # Exterior + Amenities
    ext_amen = svc.get_property_images("BM-0013", image_filter="EXTERIOR_AND_AMENITIES")
    assert ext_amen["reference_count"] == 6
    assert [img["category"] for img in ext_amen["images"]].count("exterior") == 2
    assert [img["category"] for img in ext_amen["images"]].count("amenity") == 4

    # All applicable images
    all_imgs = svc.get_property_images("BM-0013", image_filter="ALL_IMAGES_EXPLICIT")
    assert all_imgs["reference_count"] == 9


def test_nonapplicable_plot_interiors_never_fallback(monkeypatch):
    _enable_dev_images(monkeypatch)
    svc = DemoDatasetService.get_instance()
    # Find a Residential Plots or Industrial Plots property without interiors
    plot_pid = next(
        pid for pid, p in svc.projects.items()
        if "plot" in str(p.get("Project_Type") or "").lower()
    )
    res = svc.get_property_images(plot_pid, image_filter="INTERIOR")
    assert res["has_images"] is False
    assert res["images"] == []
    assert res["unavailable_reason"]


def test_all_17_amenities_and_multiple_amenity_requests(monkeypatch):
    _enable_dev_images(monkeypatch)
    svc = DemoDatasetService.get_instance()
    assert len(svc._LOCAL_AMENITY_ASSETS) == 17

    # Residential multiple amenities: clubhouse + jogging track on BM-0013
    res_club_jog = svc.get_property_images("BM-0013", image_filter="multi_amenity:clubhouse,jogging-track")
    assert res_club_jog["reference_count"] == 2
    assert {img["amenity_name"] for img in res_club_jog["images"]} == {"Clubhouse", "Jogging Track"}

    # Industrial multiple amenities: truck parking + loading dock on BM-0185
    ind_res = svc.get_property_images("BM-0185", image_filter="multi_amenity:truck-parking,loading-dock")
    assert ind_res["reference_count"] == 2
    assert {img["amenity_name"] for img in ind_res["images"]} == {"Truck Parking", "Loading Dock"}

    # Commercial multiple amenities: conference hall + co-working lounge on a commercial property
    comm_pid = next(
        pid for pid, p in svc.projects.items()
        if p.get("Primary_Category") == "Commercial"
        and {"Conference Hall", "Co-working Lounge"}.issubset({p.get(f"Amenity_{i}") for i in range(1, 5)})
    )
    comm_res = svc.get_property_images(comm_pid, image_filter="multi_amenity:conference-hall,co-working-lounge")
    assert comm_res["reference_count"] == 2
    assert {img["amenity_name"] for img in comm_res["images"]} == {"Conference Hall", "Co-working Lounge"}


def test_pending_image_request_resumes_after_property_clarification_and_same_pictures(monkeypatch):
    _enable_dev_images(monkeypatch)
    events = [
        # Customer asks for interiors & exteriors BEFORE selecting a property
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="img-ctx",
            transcript_payload=TranscriptDeltaPayload(role="user", delta="Show me the interiors and exteriors.", is_final=True, turn_id="u1"),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="img-ctx",
            transcript_payload=TranscriptDeltaPayload(role="assistant", delta="Which property would you like to see?", is_final=True, turn_id="a1"),
        ),
        # Customer replies with short property name
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="img-ctx",
            transcript_payload=TranscriptDeltaPayload(role="user", delta="Residential Property 13.", is_final=True, turn_id="u2"),
        ),
        # Model calls show_property_images without image_filter (or with default front_elevation)
        VoiceServerEvent(
            event_type=VoiceEventType.TOOL_USE_REQUEST,
            session_id="img-ctx",
            tool_request_payload=ToolUseRequestPayload(
                tool_name="show_property_images",
                tool_use_id="img-1",
                arguments={"project_name": "Residential Property 13", "image_filter": "front_elevation"},
            ),
        ),
        # Now customer asks for the same pictures for the second property
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="img-ctx",
            transcript_payload=TranscriptDeltaPayload(role="user", delta="Show me the same pictures for the second property.", is_final=True, turn_id="u3"),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.TOOL_USE_REQUEST,
            session_id="img-ctx",
            tool_request_payload=ToolUseRequestPayload(
                tool_name="show_property_images",
                tool_use_id="img-2",
                arguments={"project_name": "the second property"},
            ),
        ),
    ]
    driver = _ImgDriver(events)
    orch = VoiceSessionOrchestrator(
        session_id="img-ctx",
        driver=driver,
        db=None,
        customer_id=None,
        user_role="customer",
        english_only=True,
    )
    orch.is_active = True
    orch._record_audit_log = lambda **_kw: None

    async def no_close():
        orch.is_active = False
        orch._is_closed = True

    orch.close = no_close
    orch.session_state.set_search_context(
        criteria={"city": "Bengaluru", "property_category": "residential"},
        recommended=[
            {"project_id": "BM-0013", "project_name": "Residential Property 13"},
            {"project_id": "BM-0006", "project_name": "Residential Property 6"},
        ],
        all_matches=[
            {"project_id": "BM-0013", "project_name": "Residential Property 13"},
            {"project_id": "BM-0006", "project_name": "Residential Property 6"},
        ],
        total_matches=2,
    )
    orch.session_state.explicitly_selected_property_id = None

    sent = []
    asyncio.run(orch.run_pipeline(lambda m: asyncio.sleep(0, result=sent.append(json.loads(m))), lambda _b: asyncio.sleep(0)))

    # First gallery: Residential Property 13 (BM-0013) resumed EXTERIOR_AND_INTERIOR (4 refs, 3 unique)
    img_events = [e for e in sent if e.get("type") == "tool_call_complete" and e.get("tool_name") == "show_property_images"]
    assert len(img_events) == 2
    assert img_events[0]["data"]["project_id"] == "BM-0013"
    assert img_events[0]["data"]["reference_count"] == 4
    assert img_events[0]["data"]["unique_url_count"] == 3
    assert [i["category"] for i in img_events[0]["data"]["images"]] == ["exterior", "exterior", "interior", "interior"]

    # Second gallery: Residential Property 6 (BM-0006) reused EXTERIOR_AND_INTERIOR
    assert img_events[1]["data"]["project_id"] == "BM-0006"
    assert img_events[1]["data"]["image_intent"] == "EXTERIOR_AND_INTERIOR"
    assert img_events[1]["data"]["reference_count"] == 4

    # Category switch clears pending image request and last_image_filter
    orch.session_state.pending_image_request = {"image_filter": "EXTERIOR_AND_INTERIOR", "status": "pending_property"}
    from app.services.real_estate.conversation_engine import extract_multi_attribute_requirements
    orch.session_state.requirements.property_category = "residential"
    res = extract_multi_attribute_requirements("Actually, show me commercial property now.", orch.session_state)
    assert res["category_switched"] is True
    # Unknown property name must fail cleanly rather than falling back to BM-0013/BM-0006
    resp_unknown = tool_show_property_images(None, ShowPropertyImagesToolInput(project_name="Nonexistent Tower XYZ"))
    assert resp_unknown.success is False
