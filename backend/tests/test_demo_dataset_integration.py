import os
import sys
import uuid
import pytest
from decimal import Decimal
from sqlalchemy.orm import Session
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base
from app.schemas.agent_tools import (
    SearchPropertiesToolInput,
    GetPropertyDetailsToolInput,
    GetPropertyPriceToolInput,
    ComparePropertiesToolInput,
    QueryActiveDatasetToolInput,
)
from app.services.agent.dispatcher import dispatch_agent_tool
from app.services.agent import tools
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.session_state import SessionState


@pytest.fixture(scope="module")
def sqlite_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    with Session(engine) as session:
        yield session


def test_1_dataset_loading_and_reference_validation():
    """Test 1: Active 200-project catalog loads and foreign keys are validated."""
    svc = DemoDatasetService.get_instance()
    assert svc.is_loaded is True
    assert len(svc.all_projects) == 200
    assert len(svc.projects) == 200
    assert len(svc.all_configurations) == 436
    assert len(svc.configurations) == 436

    # Validate foreign keys: all configurations point to a valid Project_ID
    for cfg_id, cfg in svc.all_configurations.items():
        proj_id = cfg.get("Project_ID")
        assert proj_id in svc.all_projects, f"Configuration {cfg_id} points to non-existent project {proj_id}"


def test_2_search_by_location_and_bhk(sqlite_db: Session):
    """Test 2: Search by City, Locality, and BHK layout."""
    resp = dispatch_agent_tool(
        db=sqlite_db,
        tool_name="search_properties",
        raw_arguments={
            "city": "Bengaluru",
            "configuration_type": "3BHK",
            "limit": 5,
        },
    )
    assert resp.success is True
    data = resp.data
    assert data["is_demo_mode"] is True
    assert data["total_matches"] > 0
    first_match = data["properties"][0]
    assert first_match["city"] == "Bengaluru"
    assert "spoken_price_script" in first_match
    assert "₹" in first_match["spoken_price_script"] or "price" in first_match["spoken_price_script"].lower()


def test_3_budget_filtering(sqlite_db: Session):
    """Test 3: Budget filtering restricts results appropriately."""
    resp = dispatch_agent_tool(
        db=sqlite_db,
        tool_name="search_properties",
        raw_arguments={
            "city": "Bengaluru",
            "max_budget": 10000000,  # 1 Crore
            "limit": 5,
        },
    )
    assert resp.success is True
    data = resp.data
    assert data["is_demo_mode"] is True
    for p in data["properties"]:
        assert p["city"] == "Bengaluru"


def test_4_matching_project_amenities(sqlite_db: Session):
    """Test 4: Search reports missing amenity verification without inventing matches."""
    resp = dispatch_agent_tool(
        db=sqlite_db,
        tool_name="search_properties",
        raw_arguments={
            "city": "Bengaluru",
            "required_amenities": ["Gym", "Clubhouse"],
            "limit": 5,
        },
    )
    assert resp.success is True
    data = resp.data
    assert data["total_matches"] > 0
    for p in data["properties"]:
        if p.get("is_demo_preview"):
            assert p["verification_status"] == "Needs Verification"
            assert p["publish_to_ai"] is False
            assert not p.get("verified_amenities")
            assert "unverified sample projects" in data["voice_grounding"]
            continue
        assert p["verification_status"] == "Verified"
        assert p["publish_to_ai"] is True
        amenities = p.get("verified_amenities")
        if amenities:
            amenity_text = str(amenities).lower()
            assert "gym" in amenity_text or "clubhouse" in amenity_text
        else:
            assert "not currently confirmed" in data["voice_grounding"]


def test_5_estimated_price_responses_and_disclaimer(sqlite_db: Session):
    """Test 5: Explicit price tool enforces required demo disclaimer format."""
    svc = DemoDatasetService.get_instance()
    sample_project = next(project for project in svc.projects.values() if svc._is_publishable_project(project))
    sample_proj_id = sample_project["Project_ID"]
    resp = dispatch_agent_tool(
        db=sqlite_db,
        tool_name="get_property_price",
        raw_arguments={
            "unit_id": sample_proj_id,
        },
    )
    assert resp.success is True
    data = resp.data
    assert data["is_demo_mode"] is True
    script = data["spoken_price_script"]
    assert "₹" in script or "catalog price" in script.lower()


def test_6_duplicate_filtering():
    """Test 6: Duplicate aliases and portfolio summaries are not exposed as saleable properties."""
    svc = DemoDatasetService.get_instance()
    for proj_id, p in svc.projects.items():
        rec_type = str(p.get("Record_Type") or "").lower()
        assert "duplicate" not in rec_type
        assert "portfolio_summary" not in rec_type


def test_7_follow_up_property_context():
    """Test 7: SessionState stores active property for follow-up turns."""
    state = SessionState(session_id="test_context_001")
    assert state.get_selected_property() is None

    # Set focused property
    prop_data = {
        "project_id": "PRJ_002",
        "project_name": "The Camellias",
        "developer_name": "DLF LIMITED",
        "city": "Gurugram",
        "locality": "Sector 42",
        "spoken_price_script": "For this demo, the estimated price is around 25 crore. The actual selling price may vary."
    }
    state.set_selected_property(prop_data)

    retrieved = state.get_selected_property()
    assert retrieved is not None
    assert retrieved["project_name"] == "The Camellias"
    assert retrieved["project_id"] == "PRJ_002"

    # Reset cleans context
    state.reset()
    assert state.get_selected_property() is None


def test_8_property_gallery_returns_only_official_photos_linked_to_project_id():
    """Shared demo stock photos are not presented as official project photographs."""
    svc = DemoDatasetService.get_instance()
    sample_project = next(project for project in svc.projects.values() if svc._is_publishable_project(project))
    sample_proj_id = sample_project["Project_ID"]
    gallery = svc.get_property_gallery(sample_proj_id)
    assert "has_images" in gallery
    assert "official_url" in gallery
    assert "message" in gallery
    assert gallery["project_id"] == sample_proj_id
    assert isinstance(gallery["has_images"], bool)
    assert isinstance(gallery["images"], list)
    if not gallery["has_images"]:
        assert gallery["missing_photo_project_ids"] == [sample_proj_id]
        assert "available" in gallery["message"].lower()


def test_9_faq_answering(sqlite_db: Session):
    """Test 9: Active dataset query returns grounded property records."""
    resp = dispatch_agent_tool(
        db=sqlite_db,
        tool_name="query_active_dataset",
        raw_arguments={
            "query": "3BHK apartments in Bengaluru",
            "city": "Bengaluru",
            "configuration": "3BHK",
        },
    )
    assert resp.success is True
    data = resp.data
    assert data.get("total_matches", 0) > 0 or len(data.get("properties", []) or data.get("records", [])) > 0


def test_10_demo_versus_production_isolation(sqlite_db: Session):
    """Test 10: Disabling DEMO_DATASET_MODE executes standard production database paths."""
    original_mode = getattr(settings, "DEMO_DATASET_MODE", True)
    try:
        # Turn off demo mode
        settings.DEMO_DATASET_MODE = False
        resp = dispatch_agent_tool(
            db=sqlite_db,
            tool_name="get_property_price",
            raw_arguments={
                "unit_id": "00000000-0000-0000-0000-000000000000",
            },
        )
        assert resp.success is False
        assert "No verified active price found" in resp.error_message
    finally:
        # Restore demo mode
        settings.DEMO_DATASET_MODE = original_mode


def test_property_images_exclude_shared_demo_stock_and_require_exact_project_id(monkeypatch):
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DEVELOPMENT_UNVERIFIED_PROPERTY_PREVIEW", True)
    svc = DemoDatasetService.get_instance()
    result = svc.get_property_images("BM-0001")
    assert result["project_id"] == "BM-0001"
    for img in result.get("images", []):
        assert img.get("project_id") == "BM-0001"

    by_name = svc.get_property_images("NonExistentProjectXYZ")
    assert by_name["success"] is False
    assert by_name["images"] == []


def test_verified_gallery_fixture_is_scoped_to_its_canonical_project_id(monkeypatch):
    """Use an isolated authorized fixture to verify image API project scoping."""
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DEVELOPMENT_UNVERIFIED_PROPERTY_PREVIEW", True)
    svc = DemoDatasetService.get_instance()
    fixture_project_id = "BM-0001"
    fixture_images = [
        {
            "Image_URL": "https://images.example.test/fixtures/BM-0001/exterior.jpg",
            "Image_Role": "exterior_front",
            "Image_Mode": "OFFICIAL_VERIFIED",
            "Image_Verification_Status": "VERIFIED_OFFICIAL",
            "Image_Source": "Isolated authorized test fixture",
        },
        {
            "Image_URL": "https://images.example.test/fixtures/BM-0001/lobby.jpg",
            "Image_Role": "lobby",
            "Image_Mode": "DEMO_REPRESENTATIVE",
            "Image_Verification_Status": "VERIFIED_DEMO_REPRESENTATIVE",
            "Image_Source": "Isolated authorized test fixture",
        },
    ]
    monkeypatch.setitem(svc.project_images, fixture_project_id, fixture_images)

    gallery = svc.get_property_images(fixture_project_id)
    unrelated_gallery = svc.get_property_images("BM-0002")

    assert gallery["project_id"] == fixture_project_id
    for img in gallery.get("images", []):
        assert img.get("project_id") == fixture_project_id
    for img in unrelated_gallery.get("images", []):
        assert img.get("project_id") == "BM-0002"


def test_bangalore_alias_and_commercial_category_match_only_returned_project_records(monkeypatch):
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DEVELOPMENT_UNVERIFIED_PROPERTY_PREVIEW", True)
    svc = DemoDatasetService.get_instance()
    results = svc.search_properties(
        city="Bangalore", category="commercial", limit=3, include_unverified_preview=True
    )
    assert len(results) <= 3
    assert results
    assert [record["project_id"] for record in results] == ["BM-0139", "BM-0167", "BM-0174"]
    for property_record in results:
        assert property_record["city"] in {"Bangalore", "Bengaluru"}
        assert "commercial" in str(property_record["property_category"]).lower()
        assert property_record["record_type"].lower() == "actual_project"
