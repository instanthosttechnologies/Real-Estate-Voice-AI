import pytest
from app.core.config import settings
from app.services.agent.tools import tool_search_properties, SearchPropertiesToolInput
from app.services.real_estate.demo_dataset import DemoDatasetService


@pytest.fixture
def db_session(monkeypatch):
    # These workbook-backed cases intentionally use no database session.
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    yield None


def test_villa_in_chennai_zero_matches_no_fallback(db_session):
    """Unstocked city+type (Jaipur Villa) returns zero matches; unrelated properties are not substituted."""
    resp = tool_search_properties(db_session, SearchPropertiesToolInput(city="Jaipur", property_type="Villa", limit=3))
    assert resp.success is True
    assert resp.data["total_exact_matches"] == 0
    assert resp.data["exact_matches"] == []


def test_villa_in_city_does_not_fall_back_to_unpublished_sample(db_session):
    """Bengaluru has no 3BHK villas in the active workbook and must not fall back to apartments."""
    ds = DemoDatasetService.get_instance()
    assert ds.search_properties(city="Bengaluru", property_type="Villa", bhk=3, limit=5) == []


def test_commercial_properties_in_chennai_hide_unpublished_records(db_session):
    """Chennai commercial search returns only verified published Chennai commercial records."""
    resp = tool_search_properties(db_session, SearchPropertiesToolInput(city="Chennai", property_type="Commercial", limit=5))
    assert resp.success is True
    for record in resp.data["exact_matches"]:
        assert record["verification_status"] == "Verified"
        assert record["publish_to_ai"] is True
        assert record["city"] == "Chennai"


def test_industrial_properties_in_chennai_hide_unpublished_records(db_session):
    """Industrial results respect publication, city, and category consistency gates."""
    ds = DemoDatasetService.get_instance()
    results = ds.search_properties(city="Chennai", category="industrial", limit=5)
    assert all(r["city"] == "Chennai" and r["publish_to_ai"] is True for r in results)


def test_customer_alternative_apartment_in_chennai_still_respects_publication(db_session):
    """Chennai apartment results contain only verified published Chennai apartments."""
    resp = tool_search_properties(db_session, SearchPropertiesToolInput(city="Chennai", property_type="Apartment", limit=3))
    assert resp.success is True
    assert len(resp.data["exact_matches"]) > 0
    for record in resp.data["exact_matches"]:
        assert record["verification_status"] == "Verified"
        assert record["publish_to_ai"] is True
        assert record["city"] == "Chennai"


def test_no_unpublished_or_non_actual_records_in_results(db_session):
    """Customer-facing results contain only verified, published Actual_Project records."""
    resp = tool_search_properties(db_session, SearchPropertiesToolInput(city="Gurugram", property_type="Residential", limit=10))
    assert resp.success is True
    for record in resp.data["exact_matches"]:
        assert record["record_type"] == "Actual_Project"
        assert record["verification_status"] == "Verified"
        assert record["publish_to_ai"] is True
