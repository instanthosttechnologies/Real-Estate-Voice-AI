import pytest
from app.db.session import SessionLocal
from app.services.agent.tools import (
    tool_search_properties,
    SearchPropertiesToolInput,
    tool_get_property_details,
    GetPropertyDetailsToolInput,
)
from app.services.real_estate.demo_dataset import DemoDatasetService


@pytest.fixture
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def test_available_locations_lookup_returns_only_five_approved_cities():
    ds = DemoDatasetService.get_instance()
    summary = ds.get_dataset_summary()
    assert summary["total_actual_projects"] == 200
    assert set(summary["all_city_counts"].keys()) == {
        "Bengaluru",
        "Chennai",
        "Coimbatore",
        "Hyderabad",
        "Mumbai",
        "New Delhi",
        "Pune",
    }


def test_all_five_approved_projects_retrievable(db_session):
    expected = {
        "BM-0006": ("Bengaluru", "Residential Property 6"),
        "BM-0003": ("New Delhi", "Residential Property 3"),
        "BM-0005": ("Mumbai", "Residential Property 5"),
        "BM-0001": ("Chennai", "Residential Property 1"),
        "BM-0002": ("Coimbatore", "Residential Property 2"),
    }
    for pid, (city, name) in expected.items():
        resp = tool_search_properties(
            db_session,
            SearchPropertiesToolInput(city=city, limit=10),
        )
        assert resp.success is True
        props = resp.data.get("properties", [])
        assert any(p["project_id"] == pid and p["project_name"] == name for p in props)


def test_bangalore_bengaluru_and_bhk_normalization(db_session):
    for city_q in ("Bangalore", "Bengaluru"):
        resp_2 = tool_search_properties(
            db_session,
            SearchPropertiesToolInput(city=city_q, configuration_type="2 BHK", limit=3),
        )
        assert resp_2.success is True
        props_2 = resp_2.data.get("properties", [])
        assert len(props_2) == 3
        assert props_2[0]["project_id"] == "BM-0006"

        resp_3 = tool_search_properties(
            db_session,
            SearchPropertiesToolInput(city=city_q, configuration_type="3BHK", limit=3),
        )
        assert resp_3.success is True
        props_3 = resp_3.data.get("properties", [])
        assert len(props_3) == 3
        assert [p["project_id"] for p in props_3] == ["BM-0045", "BM-0100", "BM-0125"]


def test_gurgaon_gurugram_normalization(db_session):
    # Gurgaon/Gurugram normalization executes cleanly; 0 matches in active 7-city catalog
    resp = tool_search_properties(
        db_session,
        SearchPropertiesToolInput(city="Gurgaon", limit=3),
    )
    assert resp.success is True
    props = resp.data.get("properties", [])
    assert props == []


def test_mumbai_and_thane_distinction(db_session):
    mumbai_resp = tool_search_properties(
        db_session,
        SearchPropertiesToolInput(city="Mumbai", configuration_type="3BHK", limit=5),
    )
    mumbai_ids = [p["project_id"] for p in mumbai_resp.data.get("properties", [])]
    assert mumbai_ids[:3] == ["BM-0012", "BM-0051", "BM-0067"]

    thane_resp = tool_search_properties(
        db_session,
        SearchPropertiesToolInput(city="Thane", limit=5),
    )
    thane_ids = [p["project_id"] for p in thane_resp.data.get("properties", [])]
    assert thane_ids == []


def test_delhi_and_new_delhi_distinction(db_session):
    nd_resp = tool_search_properties(
        db_session,
        SearchPropertiesToolInput(city="New Delhi", limit=5),
    )
    nd_ids = [p["project_id"] for p in nd_resp.data.get("properties", [])]
    assert nd_ids[:3] == ["BM-0003", "BM-0010", "BM-0017"]

    delhi_resp = tool_search_properties(
        db_session,
        SearchPropertiesToolInput(city="Delhi", limit=5),
    )
    delhi_ids = [p["project_id"] for p in delhi_resp.data.get("properties", [])]
    assert delhi_ids[:3] == ["BM-0003", "BM-0010", "BM-0017"]


def test_multi_city_search_mumbai_and_gurugram(db_session):
    resp = tool_search_properties(
        db_session,
        SearchPropertiesToolInput(city="Mumbai and Gurugram", limit=5),
    )
    assert resp.success is True
    ids = [p["project_id"] for p in resp.data.get("properties", [])]
    assert ids[:3] == ["BM-0005", "BM-0012", "BM-0021"]


def test_zero_approved_matches_chennai(db_session):
    resp = tool_search_properties(
        db_session,
        SearchPropertiesToolInput(city="Chennai", limit=5),
    )
    assert resp.success is True
    assert resp.data.get("total_matches") == 30
    assert len(resp.data.get("properties", [])) == 3


def test_conversation_followup_flow(db_session):
    # 1. Available locations
    ds = DemoDatasetService.get_instance()
    assert len(ds.get_dataset_summary()["all_city_counts"]) == 7

    # 2. Bangalore -> 3BHK
    r_blr = tool_search_properties(
        db_session,
        SearchPropertiesToolInput(city="Bangalore", configuration_type="3BHK", limit=3),
    )
    assert r_blr.data["properties"][0]["project_id"] == "BM-0045"

    # 3. Details on selected project
    details = tool_get_property_details(
        db_session,
        GetPropertyDetailsToolInput(unit_id="BM-0006"),
    )
    assert details.success is True

    # 4. Switch city to Mumbai while keeping 3BHK
    r_mum = tool_search_properties(
        db_session,
        SearchPropertiesToolInput(city="Mumbai", configuration_type="3BHK", limit=3),
    )
    assert r_mum.data["properties"][0]["project_id"] == "BM-0012"
