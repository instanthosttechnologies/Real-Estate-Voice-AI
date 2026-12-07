import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.schemas.agent_tools import SearchPropertiesToolInput, ShowPropertyImagesToolInput
from app.services.agent.tools import tool_search_properties, tool_show_property_images
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.nova_sonic_driver import AmazonNovaSonicDriver
from app.services.voice.session_state import SessionState


@pytest.fixture(scope="module")
def updated_dataset() -> DemoDatasetService:
    svc = DemoDatasetService(
        excel_path=str(BACKEND_ROOT.parent / "BrainMagic_RealEstate_Updated.xlsx")
    )
    svc.load_dataset()
    DemoDatasetService._instance = svc
    return svc


def test_exact_bhk_specific_pricing_never_implies_other_bhk(updated_dataset: DemoDatasetService):
    # Brookfield Point: ₹61.50 lakh is featured 2BHK price
    bp = updated_dataset.get_property_price("BM-0006", bhk=3)
    assert bp["success"] is True
    assert bp["price_available_for_bhk"] is False
    assert bp["estimated_price_range"] is None
    assert "2BHK featured price: ₹61.50 lakhs. 3BHK price: not recorded." in bp["spoken_price_script"]

    # Southpoint Court: ₹41 lakh is featured 1BHK price
    sc = updated_dataset.get_property_price("BM-0013", bhk=3)
    assert sc["price_available_for_bhk"] is False
    assert "1BHK featured price: ₹41 lakhs. 3BHK price: not recorded." in sc["spoken_price_script"]

    # Sapphire Residency: ₹59 lakh is featured 2BHK price
    sr = updated_dataset.get_property_price("BM-0022", bhk=3)
    assert sr["price_available_for_bhk"] is False
    assert "2BHK featured price: ₹59 lakhs. 3BHK price: not recorded." in sr["spoken_price_script"]

    # Palm Residency: ₹1.13 crore IS its featured 3BHK price
    pr = updated_dataset.get_property_price("BM-0003", bhk=3)
    assert pr["price_available_for_bhk"] is True
    assert pr["estimated_price_range"] == "₹1.13 crore"


def test_bengaluru_and_new_delhi_3bhk_match_counts(updated_dataset: DemoDatasetService):
    # Bengaluru: 15 apartment-sheet + 3 mixed = 18 residential
    blr_apts = tool_search_properties(
        None,
        SearchPropertiesToolInput(city="Bengaluru", property_type="apartment", configuration_type="3BHK"),
    )
    assert blr_apts.data["total_matches"] == 16
    assert blr_apts.data["total_exact_matches"] == 3  # initially shown 3

    blr_res = tool_search_properties(
        None,
        SearchPropertiesToolInput(city="Bengaluru", property_type="residential", configuration_type="3BHK"),
    )
    assert blr_res.data["total_matches"] == 18

    # New Delhi: 15 apartment-sheet + 3 mixed = 18 residential
    del_apts = tool_search_properties(
        None,
        SearchPropertiesToolInput(city="New Delhi", property_type="apartment", configuration_type="3BHK"),
    )
    assert del_apts.data["total_matches"] == 16

    del_res = tool_search_properties(
        None,
        SearchPropertiesToolInput(city="New Delhi", property_type="residential", configuration_type="3BHK"),
    )
    assert del_res.data["total_matches"] == 18


def test_exclude_project_ids_returns_alternatives_without_duplicates(updated_dataset: DemoDatasetService):
    first = tool_search_properties(
        None,
        SearchPropertiesToolInput(city="Bengaluru", property_type="apartment", configuration_type="3BHK"),
    )
    first_ids = [p["project_id"] for p in first.data["properties"]]
    assert len(first_ids) == 3

    second = tool_search_properties(
        None,
        SearchPropertiesToolInput(
            city="Bengaluru",
            property_type="apartment",
            configuration_type="3BHK",
            exclude_project_ids=first_ids,
        ),
    )
    second_ids = [p["project_id"] for p in second.data["properties"]]
    assert len(second_ids) == 3
    assert set(first_ids).isdisjoint(set(second_ids))


def test_image_grouping_missing_amenities_and_no_false_official_claims(updated_dataset: DemoDatasetService, monkeypatch):
    monkeypatch.setenv("ILLUSTRATIVE_DEMO_IMAGES", "true")
    # Palm Residency: its listed amenities use only original local SVG illustrations.
    palm_amen = tool_show_property_images(
        None, ShowPropertyImagesToolInput(project_id="BM-0003", image_filter="amenities")
    )
    assert palm_amen.success is True
    assert palm_amen.data["has_images"] is True
    assert len(palm_amen.data["images"]) == 4
    assert all(i["image_verification_status"] == "APPROVED_ILLUSTRATIVE_LOCAL" for i in palm_amen.data["images"])
    assert "verified official photographs" not in palm_amen.data["message"].lower()
    assert "illustrative reference" in palm_amen.anti_hallucination_guidance.lower()

    # Ivory Crest: swimming pool available, covered parking unavailable
    ivory_pool = tool_show_property_images(
        None, ShowPropertyImagesToolInput(project_id="BM-0010", image_filter="swimming pool")
    )
    assert ivory_pool.data["has_images"] is True
    assert len(ivory_pool.data["images"]) == 1
    assert "illustrative reference" in ivory_pool.data["message"].lower()
    assert "verified official photographs" not in ivory_pool.data["message"].lower()

    # Unverified remote workbook exterior/interior references are not displayed.
    horizon_pics = tool_show_property_images(
        None, ShowPropertyImagesToolInput(project_id="BM-0017", image_filter="exterior and interior")
    )
    assert horizon_pics.data["has_images"] is False
    assert horizon_pics.data["image_intent"] == "EXTERIOR_AND_INTERIOR"
    assert horizon_pics.data["images"] == []


def test_whitefield_locality_filter_returns_exact_5_not_33(updated_dataset: DemoDatasetService):
    res = tool_search_properties(
        None,
        SearchPropertiesToolInput(city="Bengaluru", location_query="Whitefield", show_all=True),
    )
    assert res.success is True
    assert res.data["total_matches"] == 5
    assert all("whitefield" in str(p.get("locality") or "").lower() for p in res.data["properties"])


def test_strict_image_intent_classification_and_duplicate_exterior_guard(updated_dataset: DemoDatasetService, monkeypatch):
    monkeypatch.setenv("ILLUSTRATIVE_DEMO_IMAGES", "true")
    # 1. Generic "Show apartment pictures" -> FRONT_ELEVATION only (unavailable if unverified)
    front = tool_show_property_images(
        None, ShowPropertyImagesToolInput(project_id="BM-0006", image_filter="Show apartment pictures")
    )
    assert front.data["image_intent"] == "FRONT_ELEVATION"
    assert front.data["has_images"] is False
    assert front.data["images"] == []

    # 2. Kitchen / Bedroom / Living room -> strict unavailable when no verified room-specific image exists
    for room_q, exp_intent in [("kitchen", "KITCHEN"), ("bedroom", "BEDROOM"), ("living room", "LIVING_ROOM")]:
        r_room = tool_show_property_images(
            None, ShowPropertyImagesToolInput(project_id="BM-0006", image_filter=room_q)
        )
        assert r_room.data["image_intent"] == exp_intent
        assert r_room.data["has_images"] is False

    # 3. "Show all property images" -> ALL_IMAGES_EXPLICIT returns all available verified categories
    all_imgs = tool_show_property_images(
        None, ShowPropertyImagesToolInput(project_id="BM-0010", image_filter="all property images")
    )
    assert all_imgs.data["image_intent"] == "ALL_IMAGES_EXPLICIT"
    assert all_imgs.data["has_images"] is True
    assert all(i["category"] == "amenity" for i in all_imgs.data["images"])

    # 4. Duplicate exterior URL in BM-0135 Interior_1_URL is marked IMAGE_UNAVAILABLE, never shown as interior
    bm135_int = tool_show_property_images(
        None, ShowPropertyImagesToolInput(project_id="BM-0135", image_filter="interior")
    )
    assert bm135_int.data["images"] == []

    # 5. Invalid Project_ID prevention
    bad_pid = tool_show_property_images(
        None, ShowPropertyImagesToolInput(project_id="BM-9999", image_filter="exterior")
    )
    assert bad_pid.success is False


def test_session_state_tracks_rejected_and_displayed_ids():
    state = SessionState(session_id="test-8-4")
    state.displayed_property_ids.extend(["BM-0006", "BM-0013", "BM-0022"])
    state.rejected_property_ids.append("BM-0006")
    assert "BM-0006" in state.rejected_property_ids
    assert len(state.displayed_property_ids) == 3


def test_nova_sonic_keepalive_sends_silence_and_cleans_up():
    async def _run():
        driver = AmazonNovaSonicDriver(transport=MagicMock())
        sent_events = []

        class _FakeConn:
            async def send_event(self, evt):
                sent_events.append(evt)

            async def close(self):
                pass

        session_id = "keepalive-test-1"
        driver._session_queues[session_id] = asyncio.Queue()
        driver._active_sessions[session_id] = {
            "prompt_name": "p1",
            "audio_content_name": "a1",
            "connection": _FakeConn(),
            "lifecycle_phase": "streaming",
            "last_audio_input_at": datetime.now(timezone.utc) - timedelta(seconds=15),
            "last_interactive_event_at": datetime.now(timezone.utc),
            "stream_lock": asyncio.Lock(),
            "keepalive_frames_sent": 0,
        }
        task = asyncio.create_task(
            driver._keepalive_audio_stream(session_id, idle_threshold_seconds=0.05, check_interval_seconds=0.05)
        )
        driver._active_sessions[session_id]["keepalive_task"] = task
        await asyncio.sleep(0.18)
        await driver.end_session(session_id)

        assert len(sent_events) >= 1
        assert any("audioInput" in (evt.get("event") or {}) for evt in sent_events)
        assert task.done()

    asyncio.run(_run())
