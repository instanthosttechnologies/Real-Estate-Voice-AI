import pytest
from app.core.config import settings
from app.services.real_estate.demo_dataset import DemoDatasetService


def test_illustrative_demo_mode_enabled_in_development(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setattr(settings, "ILLUSTRATIVE_DEMO_IMAGES", True)
    svc = DemoDatasetService.get_instance()

    for filt in (None, "clubhouse", "jogging track", "yoga studio", "cctv security"):
        res = svc.get_property_images("BM-0013", image_filter=filt)
        assert res["has_images"] is True
        assert res["total_images"] >= 1
        for img in res["images"]:
            assert img["image_mode"] == "ILLUSTRATIVE_DEMO"
            assert img["is_illustrative"] is True
            assert "not a photograph of the actual property" in img["disclaimer"].lower()
            assert img["url"].startswith("/property-images/amenities/")
            assert img["image_verification_status"] == "APPROVED_ILLUSTRATIVE_LOCAL"
    assert {img["amenity_name"] for img in res["images"]} == {"cctv security"}


def test_local_category_assets_cover_all_audited_missing_categories(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setattr(settings, "ILLUSTRATIVE_DEMO_IMAGES", True)
    svc = DemoDatasetService.get_instance()
    for category in svc._LOCAL_AMENITY_ASSETS:
        assert svc._local_amenity_asset(category) == (
            f"/property-images/amenities/{category}/{category}.svg"
        )


def test_unverified_remote_catalog_images_are_not_returned(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setattr(settings, "ILLUSTRATIVE_DEMO_IMAGES", True)
    svc = DemoDatasetService.get_instance()
    result = svc.get_property_images("BM-0013")
    assert result["images"]
    assert all(not image["url"].startswith("http") for image in result["images"])


def test_production_never_enables_illustrative_demo_automatically(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setattr(settings, "ILLUSTRATIVE_DEMO_IMAGES", True)
    svc = DemoDatasetService.get_instance()

    res = svc.get_property_images("BM-0013", image_filter="exterior")
    assert res["has_images"] is False
    assert res["images"] == []


def test_illustrative_amenity_respects_selected_property_amenities(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setattr(settings, "ILLUSTRATIVE_DEMO_IMAGES", True)
    svc = DemoDatasetService.get_instance()

    # Find a project without swimming pool in its Amenity_1..4 URLs/names
    no_pool_pid = None
    for pid in svc.projects:
        imgs = svc.project_images.get(pid, [])
        has_pool = any("swimming pool" in str(i.get("Amenity_Name") or "").lower() for i in imgs)
        if not has_pool:
            no_pool_pid = pid
            break

    if no_pool_pid:
        res = svc.get_property_images(no_pool_pid, image_filter="swimming pool")
        assert res["has_images"] is False
        assert res["images"] == []


def test_development_image_mode_requires_explicit_opt_in(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setattr(settings, "ILLUSTRATIVE_DEMO_IMAGES", False)
    svc = DemoDatasetService.get_instance()
    result = svc.get_property_images("BM-0015", image_filter="exterior")
    assert result["has_images"] is False
    assert result["images"] == []


def test_specific_room_does_not_return_generic_interior_as_a_room(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setattr(settings, "ILLUSTRATIVE_DEMO_IMAGES", True)
    svc = DemoDatasetService.get_instance()
    result = svc.get_property_images("BM-0015", image_filter="kitchen")
    assert all(image.get("category") == "kitchen" for image in result["images"])
