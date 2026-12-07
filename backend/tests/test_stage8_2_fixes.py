from app.services.agent.dispatcher import dispatch_agent_tool
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.bedrock_streaming import BedrockNovaSonicParser
from app.services.voice.orchestrator import VoiceSessionOrchestrator


def _svc() -> DemoDatasetService:
    DemoDatasetService._instance = None
    return DemoDatasetService.get_instance()


def test_bengaluru_3bhk_total_count_15_and_pagination():
    _svc()
    resp = dispatch_agent_tool(
        None,
        "search_properties",
        {"city": "Bangalore", "configuration_type": "3BHK", "property_type": "Apartment"},
    )
    assert resp.success is True
    assert resp.data["total_matches"] == 16
    assert len(resp.data["properties"]) == 3
    summary = VoiceSessionOrchestrator._recommendation_summary(
        resp.data["properties"],
        {"city": "Bangalore", "configuration_type": "3BHK", "property_type": "Apartment"},
        "en-US",
        total_matches=resp.data["total_matches"],
    )
    assert "16 matching" in summary
    assert "first 3" in summary

    all_resp = dispatch_agent_tool(
        None,
        "search_properties",
        {"city": "Bangalore", "configuration_type": "3BHK", "property_type": "Apartment", "show_all": True},
    )
    assert len(all_resp.data["properties"]) == 16
    assert sum(1 for p in all_resp.data["properties"] if p["source_sheet"] == "Apartments") == 15


def test_bhk_specific_price_not_misquoted():
    _svc()
    # BM-0006 Brookfield Point has Featured_BHK = 2 BHK (price 6,150,000), 3 BHK in BHK_Options
    resp = dispatch_agent_tool(
        None,
        "search_properties",
        {"city": "Bengaluru", "configuration_type": "3BHK", "property_type": "Apartment"},
    )
    brookfield = next(p for p in resp.data["properties"] if p["project_id"] == "BM-0006")
    assert brookfield["price_for_requested_bhk"] is False
    assert brookfield["exact_price_verified"] is False
    assert "2BHK featured price: ₹61.50 lakhs. 3BHK price: not recorded." in brookfield["spoken_price_script"]

    price_3 = dispatch_agent_tool(None, "get_property_price", {"unit_id": "BM-0006", "bhk": 3})
    assert price_3.data["price_available_for_bhk"] is False
    assert "3BHK price: not recorded." in price_3.data["spoken_price_script"]

    price_2 = dispatch_agent_tool(None, "get_property_price", {"unit_id": "BM-0006", "bhk": 2})
    assert price_2.data["price_available_for_bhk"] is True
    assert "61.50" in price_2.data["spoken_price_script"]


def test_amenity_gallery_and_no_false_display_claim(monkeypatch):
    monkeypatch.setenv("ILLUSTRATIVE_DEMO_IMAGES", "true")
    _svc()
    amen_resp = dispatch_agent_tool(
        None,
        "show_property_images",
        {"project_name": "Brookfield Point", "image_filter": "amenities"},
    )
    assert amen_resp.success is True
    assert amen_resp.data["project_id"] == "BM-0006"
    assert len(amen_resp.data["images"]) == 1
    assert all(img["category"] == "amenity" and img["amenity_name"] for img in amen_resp.data["images"])
    assert all(img["url"].startswith("/property-images/amenities/") for img in amen_resp.data["images"])
    assert "illustrative reference pictures" in amen_resp.anti_hallucination_guidance.lower()


def test_parser_skips_speculative_duplicates_and_unknown_content_end():
    roles = {}
    BedrockNovaSonicParser.parse_event(
        {
            "event": {
                "contentStart": {
                    "contentName": "spec_1",
                    "role": "ASSISTANT",
                    "additionalModelFields": '{"generationStage":"SPECULATIVE"}',
                }
            }
        },
        "s1",
        content_roles=roles,
    )
    assert BedrockNovaSonicParser.parse_event(
        {"event": {"textOutput": {"contentName": "spec_1", "content": "Duplicate"}}},
        "s1",
        content_roles=roles,
    ) is None
    assert BedrockNovaSonicParser.parse_event(
        {"event": {"contentEnd": {"contentName": "unknown_audio_block"}}},
        "s1",
        content_roles=roles,
    ) is None
