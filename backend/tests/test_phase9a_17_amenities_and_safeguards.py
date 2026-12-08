from app.core.config import settings
from app.services.agent.dispatcher import dispatch_agent_tool
from app.services.real_estate.demo_dataset import DemoDatasetService

ALL_17_AMENITIES = [
    "Swimming Pool", "Gym", "Landscaped Garden", "Children Play Area",
    "Clubhouse", "Jogging Track", "Yoga Studio", "CCTV Security",
    "Covered Parking", "Truck Parking", "Loading Dock", "Power Backup",
    "Co-working Lounge", "Conference Hall", "Fire Safety", "Food Court",
    "Green Buffer",
]


def test_all_17_amenity_intents_route_accurately(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setenv("ILLUSTRATIVE_DEMO_IMAGES", "true")
    svc = DemoDatasetService.get_instance()

    for amenity in ALL_17_AMENITIES:
        # Find a project that actually lists this amenity in its images
        target_pid = None
        for pid, imgs in svc.project_images.items():
            if any(amenity.lower() in str(i.get("Amenity_Name") or "").lower() for i in imgs):
                target_pid = pid
                break
        assert target_pid is not None, f"No project found with amenity: {amenity}"

        resp = dispatch_agent_tool(
            None,
            "show_property_images",
            {"project_id": target_pid, "image_filter": amenity},
        )
        assert resp.success is True
        assert resp.data["has_images"] is True
        assert all(i["project_id"] == target_pid for i in resp.data["images"])
        assert all(amenity.lower() in str(i.get("amenity_name") or "").lower() for i in resp.data["images"])


def test_search_tool_paths_consistent_for_bangalore_residential():
    r1 = dispatch_agent_tool(None, "search_properties", {"city": "Bangalore", "property_type": "residential"})
    r2 = dispatch_agent_tool(None, "query_active_dataset", {"query": "residential properties in Bangalore", "city": "Bangalore", "property_type": "residential"})
    r3 = dispatch_agent_tool(None, "query_business_dataset", {"query": "residential properties in Bangalore"})
    assert r1.success and r2.success and r3.success
    assert r1.data["total_matches"] == 23
    assert len(r1.data["all_matches"]) == 23


def test_production_blocks_illustrative_demo_inventory(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setenv("ILLUSTRATIVE_DEMO_IMAGES", "true")
    resp = dispatch_agent_tool(None, "show_property_images", {"project_id": "BM-0013", "image_filter": "exterior"})
    assert resp.success is True
    assert resp.data["has_images"] is False
    assert resp.data["images"] == []


import asyncio
import json
from app.api.v1.customer import list_customer_properties
from app.services.voice.base import (
    ToolUseRequestPayload,
    TranscriptDeltaPayload,
    VoiceEventType,
    VoiceServerEvent,
)
from app.services.voice.orchestrator import VoiceSessionOrchestrator


class _OrchestratorTestDriver:
    provider_name = "mock"
    model_id = "test"

    def __init__(self, events):
        self.events = events
        self.tool_results = []

    async def receive_events(self, _session_id):
        for event in self.events:
            yield event

    async def send_tool_result(self, **kwargs):
        self.tool_results.append(kwargs)

    async def end_session(self, _session_id):
        return None


def _run_orchestrator_events(events, monkeypatch):
    driver = _OrchestratorTestDriver(events)
    orch = VoiceSessionOrchestrator(
        session_id="phase9a_orch_test",
        driver=driver,
        db=None,
        english_only=True,
    )
    orch.is_active = True

    async def no_close():
        orch.is_active = False
        orch._is_closed = True

    monkeypatch.setattr(orch, "close", no_close)
    sent = []

    async def send_text(msg):
        sent.append(json.loads(msg))

    async def send_bytes(_data):
        return None

    asyncio.run(orch.run_pipeline(send_text, send_bytes))
    return orch, driver, sent


def test_orchestrator_all_three_search_tools_update_and_clear_memory(monkeypatch):
    monkeypatch.setenv("ILLUSTRATIVE_DEMO_IMAGES", "true")
    for tool_name, args in (
        ("search_properties", {"city": "Bangalore", "property_type": "residential"}),
        ("query_active_dataset", {"query": "residential properties in Bangalore", "city": "Bangalore", "property_type": "residential"}),
        ("query_business_dataset", {"query": "residential properties in Bangalore", "filters": {"city": "Bangalore"}}),
    ):
        search_evt = VoiceServerEvent(
            event_type=VoiceEventType.TOOL_USE_REQUEST,
            session_id="phase9a_orch_test",
            tool_request_payload=ToolUseRequestPayload(
                tool_name=tool_name,
                tool_use_id=f"search-{tool_name}",
                arguments=dict(args),
            ),
        )
        zero_evt = VoiceServerEvent(
            event_type=VoiceEventType.TOOL_USE_REQUEST,
            session_id="phase9a_orch_test",
            tool_request_payload=ToolUseRequestPayload(
                tool_name=tool_name,
                tool_use_id=f"zero-{tool_name}",
                arguments={"city": "Gurugram", "query": "properties in Gurugram"} if tool_name != "search_properties" else {"city": "Gurugram"},
            ),
        )
        orch, _, _ = _run_orchestrator_events([search_evt], monkeypatch)
        assert orch.session_state.last_search_total_matches >= 23
        assert len(orch.session_state.last_search_all_matches) >= 23
        assert orch.session_state.selected_property is not None

        orch_zero, _, _ = _run_orchestrator_events([search_evt, zero_evt], monkeypatch)
        assert orch_zero.session_state.last_search_total_matches == 0
        assert orch_zero.session_state.selected_property is None


def test_orchestrator_price_extremum_and_context_persistence(monkeypatch):
    monkeypatch.setenv("ILLUSTRATIVE_DEMO_IMAGES", "true")
    events = [
        VoiceServerEvent(
            event_type=VoiceEventType.TOOL_USE_REQUEST,
            session_id="phase9a_orch_test",
            tool_request_payload=ToolUseRequestPayload(
                tool_name="search_properties",
                tool_use_id="s1",
                arguments={"city": "Bangalore", "property_type": "residential"},
            ),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="phase9a_orch_test",
            transcript_payload=TranscriptDeltaPayload(
                role="user",
                delta="Tell me about the highest priced property",
                is_final=True,
                turn_id="t1",
            ),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.TOOL_USE_REQUEST,
            session_id="phase9a_orch_test",
            tool_request_payload=ToolUseRequestPayload(
                tool_name="get_property_details",
                tool_use_id="d1",
                arguments={"unit_id": "highest priced"},
            ),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="phase9a_orch_test",
            transcript_payload=TranscriptDeltaPayload(
                role="user",
                delta="Now show me the interior of the lowest priced property",
                is_final=True,
                turn_id="t2",
            ),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.TOOL_USE_REQUEST,
            session_id="phase9a_orch_test",
            tool_request_payload=ToolUseRequestPayload(
                tool_name="show_property_images",
                tool_use_id="i1",
                arguments={"project_name": "lowest priced"},
            ),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.TOOL_USE_REQUEST,
            session_id="phase9a_orch_test",
            tool_request_payload=ToolUseRequestPayload(
                tool_name="get_property_location",
                tool_use_id="l1",
                arguments={"project_name": "this"},
            ),
        ),
    ]
    orch, driver, _ = _run_orchestrator_events(events, monkeypatch)
    assert driver.tool_results[1]["result"]["data"]["project_name"] == "Brookfield Villa Enclave"
    assert driver.tool_results[2]["result"]["data"]["project_id"] == "BM-0029"
    assert driver.tool_results[2]["result"]["data"]["has_images"] is True
    assert driver.tool_results[3]["result"]["data"]["project_id"] == "BM-0029"
    assert orch.session_state.selected_property["project_id"] == "BM-0029"


def test_orchestrator_all_17_amenities_and_multi_amenity_voice_routing(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setenv("ILLUSTRATIVE_DEMO_IMAGES", "true")
    svc = DemoDatasetService.get_instance()

    for amenity in ALL_17_AMENITIES:
        target_pid = next(
            (
                pid
                for pid, imgs in svc.project_images.items()
                if any(amenity.lower() in str(i.get("Amenity_Name") or "").lower() for i in imgs)
            ),
            None,
        )
        assert target_pid is not None
        events = [
            VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id="phase9a_orch_test",
                transcript_payload=TranscriptDeltaPayload(
                    role="user",
                    delta=f"Show me the {amenity} photos",
                    is_final=True,
                    turn_id="t-amen",
                ),
            ),
            VoiceServerEvent(
                event_type=VoiceEventType.TOOL_USE_REQUEST,
                session_id="phase9a_orch_test",
                tool_request_payload=ToolUseRequestPayload(
                    tool_name="show_property_images",
                    tool_use_id=f"img-{amenity}",
                    arguments={"project_id": target_pid},
                ),
            ),
        ]
        _, driver, _ = _run_orchestrator_events(events, monkeypatch)
        data = driver.tool_results[0]["result"]["data"]
        assert data["has_images"] is True
        assert all(amenity.lower() in str(i.get("amenity_name") or "").lower() for i in data["images"])

    # Multi-amenity request through voice routing
    multi_pid = None
    amen_pair = None
    allowed_set = {a.lower() for a in ALL_17_AMENITIES}
    for pid, imgs in svc.project_images.items():
        distinct = sorted({
            str(i.get("Amenity_Name") or "").strip()
            for i in imgs
            if str(i.get("Amenity_Name") or "").strip().lower() in allowed_set
        })
        if len(distinct) >= 2:
            multi_pid = pid
            amen_pair = (distinct[0], distinct[1])
            break
    assert multi_pid is not None and amen_pair is not None
    _, driver, _ = _run_orchestrator_events(
        [
            VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id="phase9a_orch_test",
                transcript_payload=TranscriptDeltaPayload(
                    role="user",
                    delta=f"Show me the {amen_pair[0]} and {amen_pair[1]}",
                    is_final=True,
                    turn_id="t-multi",
                ),
            ),
            VoiceServerEvent(
                event_type=VoiceEventType.TOOL_USE_REQUEST,
                session_id="phase9a_orch_test",
                tool_request_payload=ToolUseRequestPayload(
                    tool_name="show_property_images",
                    tool_use_id="img-multi",
                    arguments={"project_id": multi_pid},
                ),
            ),
        ],
        monkeypatch,
    )
    multi_data = driver.tool_results[0]["result"]["data"]
    assert multi_data["has_images"] is True
    names = {str(i.get("amenity_name") or "").lower() for i in multi_data["images"]}
    assert amen_pair[0].lower() in names and amen_pair[1].lower() in names


def test_production_blocks_synthetic_development_across_all_endpoints(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setattr(settings, "DEVELOPMENT_UNVERIFIED_PROPERTY_PREVIEW", True)
    monkeypatch.setenv("ILLUSTRATIVE_DEMO_IMAGES", "true")

    svc = DemoDatasetService.get_instance()
    synthetic_id = "BM-SYNTH-9999"
    synthetic_proj = {
        "Project_ID": synthetic_id,
        "Project_Name": "Synthetic Test Heights",
        "Record_Type": "Synthetic_Development",
        "Verification_Status": "Unverified",
        "Publish_To_AI": False,
        "City": "Bengaluru",
        "Locality": "Whitefield",
        "Property_Category": "Residential",
        "Primary_Category": "Residential",
        "Project_Type": "Apartment",
        "is_updated_catalog": True,
        "Availability_Status": "Available",
        "price": 9500000,
        "Price_Formatted": "₹95 lakhs",
    }
    monkeypatch.setitem(svc.projects, synthetic_id, synthetic_proj)
    monkeypatch.setitem(svc.project_name_index, "synthetic test heights", synthetic_id)

    assert svc._development_preview_enabled() is False

    s_resp = dispatch_agent_tool(None, "search_properties", {"city": "Bengaluru", "project_name": "Synthetic Test Heights"})
    assert all(p.get("project_id") != synthetic_id for p in (s_resp.data or {}).get("all_matches", []))

    q1_resp = dispatch_agent_tool(None, "query_active_dataset", {"query": "Synthetic Test Heights in Bengaluru", "city": "Bengaluru"})
    assert all(p.get("project_id") != synthetic_id for p in (q1_resp.data or {}).get("all_matches", []))

    q2_resp = dispatch_agent_tool(None, "query_business_dataset", {"query": "Synthetic Test Heights", "filters": {"project_name": "Synthetic Test Heights"}})
    assert all(p.get("project_id") != synthetic_id for p in (q2_resp.data or {}).get("all_matches", []))

    det_resp = dispatch_agent_tool(None, "get_property_details", {"unit_id": synthetic_id})
    assert det_resp.success is False

    price_resp = dispatch_agent_tool(None, "get_property_price", {"unit_id": synthetic_id})
    assert price_resp.success is False

    img_resp = dispatch_agent_tool(None, "show_property_images", {"project_id": synthetic_id, "image_filter": "exterior"})
    assert (not img_resp.success) or (img_resp.data or {}).get("has_images") is False
    assert ((img_resp.data or {}).get("images") or []) == []

    loc_resp = dispatch_agent_tool(None, "get_property_location", {"project_id": synthetic_id})
    assert loc_resp.success is False

    pub_resp = list_customer_properties(city="Bengaluru", limit=1000)
    assert all(p.get("project_id") != synthetic_id for p in pub_resp["properties"])

    # Also verify real approved workbook catalog remains intact when DEMO_DATASET_MODE=True in production
    real_search = dispatch_agent_tool(None, "search_properties", {"city": "Bengaluru", "property_type": "residential"})
    assert real_search.success is True
    assert real_search.data["total_matches"] == 23


def test_southpoint_court_combined_and_exterior_reference_counts(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setenv("ILLUSTRATIVE_DEMO_IMAGES", "true")

    # 1. Direct exterior-only returns both Exterior View 1 and Exterior View 2 (2 refs, 1 unique URL)
    ext_resp = dispatch_agent_tool(
        None, "show_property_images", {"project_id": "BM-0013", "image_filter": "exterior"}
    )
    assert ext_resp.success is True
    assert ext_resp.data["reference_count"] == 2
    assert ext_resp.data["unique_url_count"] == 1
    assert [i["label"] for i in ext_resp.data["images"]] == ["Exterior View 1", "Exterior View 2"]

    # 2. Combined interiors and exteriors via orchestrator (even if TOOL_USE_REQUEST arrives before is_final=True)
    events = [
        VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="phase9a_orch_test",
            transcript_payload=TranscriptDeltaPayload(
                role="user",
                delta="Could you show the interiors and exteriors?",
                is_final=False,
                turn_id="t-comb",
            ),
        ),
        VoiceServerEvent(
            event_type=VoiceEventType.TOOL_USE_REQUEST,
            session_id="phase9a_orch_test",
            tool_request_payload=ToolUseRequestPayload(
                tool_name="show_property_images",
                tool_use_id="img-comb",
                arguments={"project_id": "BM-0013"},
            ),
        ),
    ]
    _, driver, _ = _run_orchestrator_events(events, monkeypatch)
    comb_data = driver.tool_results[0]["result"]["data"]
    assert comb_data["image_intent"] == "EXTERIOR_AND_INTERIOR"
    assert comb_data["reference_count"] == 4
    assert [i["category"] for i in comb_data["images"]] == ["exterior", "exterior", "interior", "interior"]

    # 3. Front elevation and interiors
    fe_int = dispatch_agent_tool(
        None, "show_property_images", {"project_id": "BM-0013", "image_filter": "front elevation and interiors"}
    )
    assert fe_int.data["image_intent"] == "FRONT_ELEVATION_AND_INTERIOR"
    assert [i["category"] for i in fe_int.data["images"]] == ["front_elevation", "interior", "interior"]
