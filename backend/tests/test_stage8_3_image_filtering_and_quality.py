from app.services.agent.dispatcher import dispatch_agent_tool
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.base import VoiceEventType
from app.services.voice.bedrock_streaming import BedrockNovaSonicParser


def _svc() -> DemoDatasetService:
    DemoDatasetService._instance = None
    return DemoDatasetService.get_instance()


def test_palm_residency_exact_excel_facts():
    _svc()
    det = dispatch_agent_tool(None, "get_property_details", {"unit_id": "BM-0003"})
    assert det.success is True
    d = det.data
    assert d["project_name"] == "Palm Residency"
    assert d["city"] == "New Delhi"
    assert d["locality"] == "Mayur Vihar"
    assert float(d["price"]) == 11300000.0
    assert "RCC-framed structure" in d["key_features"]
    assert "Clubhouse" in d["amenities"]
    assert "Jogging Track" in d["amenities"]
    assert "Yoga Studio" in d["amenities"]
    assert "CCTV Security" in d["amenities"]


def test_intent_based_image_filtering_and_villa_switch():
    _svc()
    # 1-2. Generic apartment pictures -> FRONT_ELEVATION only (unavailable if unverified, never assumes Exterior_1_URL)
    std = dispatch_agent_tool(None, "show_property_images", {"project_id": "BM-0003"})
    assert std.success is True
    assert std.data["image_intent"] == "FRONT_ELEVATION"
    assert std.data["has_images"] is False

    # Explicit exterior + interior request -> 2 exterior + 2 interior only (no amenities)
    ext_int = dispatch_agent_tool(None, "show_property_images", {"project_id": "BM-0003", "image_filter": "exterior and interior"})
    assert len(ext_int.data["images"]) == 4
    assert {i["category"] for i in ext_int.data["images"]} == {"exterior", "interior"}
    assert all(i["project_id"] == "BM-0003" for i in ext_int.data["images"])

    # 3. Interior only; bedroom-only rejects ambiguous generic interiors
    interior = dispatch_agent_tool(None, "show_property_images", {"project_id": "BM-0003", "image_filter": "interior"})
    assert len(interior.data["images"]) == 2
    assert all(i["category"] == "interior" for i in interior.data["images"])

    bedroom = dispatch_agent_tool(None, "show_property_images", {"project_id": "BM-0003", "image_filter": "bedroom"})
    assert bedroom.data["image_intent"] == "BEDROOM"
    assert bedroom.data["has_images"] is False  # No verified bedroom-only metadata in workbook

    # 4. Exterior only
    exterior = dispatch_agent_tool(None, "show_property_images", {"project_id": "BM-0003", "image_filter": "exterior"})
    assert len(exterior.data["images"]) == 2
    assert all(i["category"] == "exterior" for i in exterior.data["images"])

    # 5. Mismatched stock amenity images excluded (Jogging Track cyclists, CCTV warehouse, Clubhouse restaurant, Yoga beach)
    amen = dispatch_agent_tool(None, "show_property_images", {"project_id": "BM-0003", "image_filter": "amenities"})
    assert amen.success is True
    assert amen.data["images"] == []  # None of the 4 mismatched URLs are shown as valid

    # 6. Request missing amenity on BM-0003 -> never falls back to exterior
    missing_pool = dispatch_agent_tool(None, "show_property_images", {"project_id": "BM-0003", "image_filter": "swimming pool"})
    assert missing_pool.data["images"] == []

    # 7-10. Switch to Villa BM-0101 -> exterior+interior photos + price, zero BM-0003 images
    villa_imgs = dispatch_agent_tool(None, "show_property_images", {"project_id": "BM-0101", "image_filter": "exterior and interior"})
    assert len(villa_imgs.data["images"]) == 4
    assert all(i["project_id"] == "BM-0101" for i in villa_imgs.data["images"])

    villa_price = dispatch_agent_tool(None, "get_property_price", {"unit_id": "BM-0101"})
    assert villa_price.success is True
    assert "1.29" in villa_price.data["spoken_price_script"] or "1.28" in villa_price.data["spoken_price_script"]


def test_interrupted_json_never_emitted_as_transcript_delta():
    evt = BedrockNovaSonicParser.parse_event(
        {"event": {"textOutput": {"contentName": "c1", "role": "ASSISTANT", "content": '{"interrupted": true}'}}},
        "s1",
        content_roles={},
    )
    assert evt is not None
    assert evt.event_type == VoiceEventType.INTERRUPTED
    assert evt.transcript_payload is None
