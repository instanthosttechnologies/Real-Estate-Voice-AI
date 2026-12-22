from unittest.mock import MagicMock

from app.services.agent.dispatcher import dispatch_agent_tool
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.orchestrator import VoiceSessionOrchestrator


def _project_ids(resp) -> list[str]:
    assert resp.success is True
    props = resp.data.get("properties") or resp.data.get("exact_matches") or resp.data.get("records") or []
    return [str(p.get("project_id")) for p in props]


def test_dataset_audit_five_verified_publishable_projects():
    svc = DemoDatasetService.get_instance()
    summary = svc.get_dataset_summary()
    assert summary["total_actual_projects"] == 200
    publishable_ids = {
        pid for pid, proj in svc.projects.items()
        if svc._is_publishable_project(proj)
    }
    assert len(publishable_ids) == 200


def test_query_a_3bhk_in_bangalore_across_all_search_tools():
    for tool_name, args in [
        ("search_properties", {"city": "Bangalore", "configuration_type": "3BHK"}),
        ("search_properties", {"city": "Bangalore", "property_type": "3BHK"}),
        ("search_properties", {"location_query": "Bangalore", "configuration_type": "3 BHK"}),
        ("query_active_dataset", {"query": "Show me 3BHK properties in Bangalore", "city": "Bangalore", "configuration": "3BHK"}),
        ("query_business_dataset", {"query": "Show me 3BHK properties in Bangalore"}),
    ]:
        resp = dispatch_agent_tool(None, tool_name, args)
        assert _project_ids(resp)[:3] == ["BM-0045", "BM-0100", "BM-0125"], f"{tool_name}({args}) failed"


def test_query_b_three_bedroom_apartment_in_bengaluru():
    for args in [
        {"city": "Bengaluru", "configuration_type": "three-bedroom", "property_type": "apartment"},
        {"city": "Bengaluru", "property_type": "three-bedroom apartment"},
    ]:
        resp = dispatch_agent_tool(None, "search_properties", args)
        assert _project_ids(resp)[:3] == ["BM-0045", "BM-0100", "BM-0125"]


def test_query_c_3bhk_without_city_returns_verified_matches():
    for tool_name, args in [
        ("search_properties", {"configuration_type": "3BHK"}),
        ("search_properties", {"property_type": "3BHK"}),
        ("search_properties", {"city": "", "configuration_type": "3 BHK"}),
        ("query_active_dataset", {"query": "Show me 3BHK rooms", "configuration": "3BHK"}),
        ("query_business_dataset", {"query": "Show me 3BHK rooms"}),
    ]:
        resp = dispatch_agent_tool(None, tool_name, args)
        ids = _project_ids(resp)
        assert len(ids) >= 3
        assert all(pid.startswith("BM-") for pid in ids)


def test_query_d_gurugram_properties():
    resp = dispatch_agent_tool(None, "search_properties", {"city": "Gurugram"})
    assert _project_ids(resp) == []


def test_query_e_show_all_verified_property_projects():
    resp = dispatch_agent_tool(None, "search_properties", {"show_all": True})
    ids = _project_ids(resp)
    assert len(ids) == 200
    summary = VoiceSessionOrchestrator._recommendation_summary(
        resp.data["properties"][:3], {"show_all": True}, "en-US"
    )
    assert "matching" in summary.lower()


def test_query_f_mumbai_vs_thane_distinction():
    mumbai_resp = dispatch_agent_tool(None, "search_properties", {"city": "Mumbai"})
    assert _project_ids(mumbai_resp)[:3] == ["BM-0005", "BM-0012", "BM-0021"]
    assert mumbai_resp.data["properties"][0]["project_name"] == "Residential Property 5"

    thane_resp = dispatch_agent_tool(None, "search_properties", {"city": "Thane"})
    assert _project_ids(thane_resp) == []


def test_query_g_bangalore_3bhk_details_no_hallucination():
    search_resp = dispatch_agent_tool(
        None,
        "search_properties",
        {"city": "Bangalore", "configuration_type": "3BHK"},
    )
    assert _project_ids(search_resp)[:3] == ["BM-0045", "BM-0100", "BM-0125"]
    detail_resp = dispatch_agent_tool(
        None,
        "get_property_details",
        {"unit_id": "BM-0045"},
    )
    assert detail_resp.success is True
    assert detail_resp.data["project_id"] == "BM-0045"
    assert detail_resp.data["project_name"] == "Residential Property 45"
    assert detail_resp.data["city"] == "Bengaluru"


def test_recommendation_summary_no_city_does_not_say_in_that_area():
    summary = VoiceSessionOrchestrator._recommendation_summary(
        [], {"configuration_type": "6BHK"}, "en-US"
    )
    assert "that area" not in summary
    assert "specify a city" in summary
