import pytest
from app.db.session import SessionLocal
from app.services.agent.tools import (
    tool_search_properties,
    SearchPropertiesToolInput,
)
from app.services.real_estate.demo_dataset import DemoDatasetService


@pytest.fixture
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def test_villa_in_chennai_zero_matches_no_fallback(db_session):
    """Villa in Chennai has 0 matches; must NOT silently fall back to unrelated Chennai properties."""
    resp = tool_search_properties(
        db_session,
        SearchPropertiesToolInput(city="Chennai", property_type="Villa", limit=3),
    )
    assert resp.success is True
    assert resp.data["total_exact_matches"] == 0
    assert resp.data["exact_matches"] == []
    assert "villas" in resp.data["voice_grounding"].lower()
    assert "chennai" in resp.data["voice_grounding"].lower()


def test_villa_in_city_with_matches(db_session):
    """Villa in Bengaluru returns verified Villa match (Arvind The Park)."""
    ds = DemoDatasetService.get_instance()
    villas = ds.search_properties(city="Bengaluru", property_type="Villa", limit=5)
    assert len(villas) >= 1
    assert any("villa" in str(v.get("project_type", "")).lower() for v in villas)


def test_commercial_properties_in_chennai(db_session):
    """Commercial properties in Chennai return verified Commercial Actual_Project listings."""
    resp = tool_search_properties(
        db_session,
        SearchPropertiesToolInput(city="Chennai", property_type="Commercial", limit=5),
    )
    assert resp.success is True
    assert resp.data["total_exact_matches"] >= 1
    for rec in resp.data["exact_matches"]:
        raw = rec.get("raw_attributes") or {}
        assert raw.get("Record_Type") == "Actual_Project"
        assert "chennai" in str(raw.get("City", "")).lower()


def test_industrial_properties_in_chennai(db_session):
    """Industrial properties in Chennai return verified Industrial Actual_Project listings."""
    ds = DemoDatasetService.get_instance()
    ind_chennai = ds.search_properties(city="Chennai", category="industrial", limit=5)
    assert len(ind_chennai) >= 1
    names = [p["project_name"] for p in ind_chennai]
    assert "Origins Chennai" in names or "Lodha Industrial Park – Oragadam" in names


def test_customer_accepts_alternative_apartment_in_chennai(db_session):
    """When customer agrees to switch to Apartment in Chennai, verified apartments are returned."""
    resp = tool_search_properties(
        db_session,
        SearchPropertiesToolInput(city="Chennai", property_type="Apartment", limit=3),
    )
    assert resp.success is True
    assert resp.data["total_exact_matches"] >= 1
    for rec in resp.data["exact_matches"]:
        raw = rec.get("raw_attributes") or {}
        assert raw.get("Record_Type") == "Actual_Project"
        assert "apartment" in str(raw.get("Property_Type", "")).lower()


def test_no_portfolio_summary_or_duplicate_alias_in_results(db_session):
    """Customer-facing search never returns Portfolio_Summary or Duplicate_Alias records."""
    resp = tool_search_properties(
        db_session,
        SearchPropertiesToolInput(city="Gurugram", property_type="Residential", limit=10),
    )
    assert resp.success is True
    for rec in resp.data["exact_matches"]:
        raw = rec.get("raw_attributes") or {}
        assert raw.get("Record_Type") == "Actual_Project"
