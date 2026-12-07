"""Client-demo regressions observed in the supplied 200-project workbook."""
from app.core.config import settings
from app.services.real_estate.demo_dataset import DemoDatasetService


def test_chennai_3bhk_includes_apartment_mixed_use_options(monkeypatch):
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    svc = DemoDatasetService.get_instance()
    matches = svc.search_properties(city="Chennai", bhk=3, property_type="Apartment", limit=200)
    ids = [record["project_id"] for record in matches]
    assert len(ids) == len(set(ids)) == 14
    assert "BM-0015" in ids  # Harbor Meadows
    assert "BM-0122" in ids  # Apartment + Retail, still has 3 BHK units


def test_unverified_remote_catalog_exterior_references_are_not_served(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setenv("ILLUSTRATIVE_DEMO_IMAGES", "true")
    svc = DemoDatasetService.get_instance()
    assert len(svc.projects) == 200
    for pid in svc.projects:
        result = svc.get_property_images(pid, image_filter="front elevation")
        assert result["has_images"] is False, pid
        assert result["images"] == []


def test_gallery_uses_only_listed_local_amenity_illustrations(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setenv("ILLUSTRATIVE_DEMO_IMAGES", "true")
    svc = DemoDatasetService.get_instance()
    result = svc.get_property_images("BM-0013", image_filter="amenities pictures")
    assert result["has_images"] is True
    assert len(result["images"]) == 4
    assert {i["amenity_name"] for i in result["images"]} == {"clubhouse", "jogging track", "yoga studio", "cctv security"}
    assert all(i["url"].startswith("/property-images/amenities/") for i in result["images"])
