import re
import sys
from pathlib import Path

import openpyxl
import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.schemas.agent_tools import (
    GetPropertyLocationToolInput,
    GetPropertyPriceToolInput,
    SearchPropertiesToolInput,
    ShowPropertyImagesToolInput,
)
from app.services.agent.tools import (
    tool_get_property_location,
    tool_get_property_price,
    tool_search_properties,
    tool_show_property_images,
)
from app.services.real_estate.demo_dataset import DemoDatasetService

WB_PATH = BACKEND_ROOT.parent / "BrainMagic_RealEstate_Updated.xlsx"


@pytest.fixture(scope="module")
def catalog_and_excel():
    wb = openpyxl.load_workbook(WB_PATH, data_only=True)
    excel_rows = {}
    for sheet in ("Apartments", "Villas", "Mixed"):
        ws = wb[sheet]
        headers = [c.value for c in ws[1]]
        for row in ws.iter_rows(min_row=2, values_only=True):
            if not any(row):
                continue
            rec = dict(zip(headers, row))
            excel_rows[str(rec["Project_ID"]).strip()] = rec

    svc = DemoDatasetService(str(WB_PATH))
    svc.load_dataset()
    DemoDatasetService._instance = svc
    return svc, excel_rows


def test_all_200_projects_data_location_and_bhk_pricing_grounding(catalog_and_excel):
    svc, excel_rows = catalog_and_excel
    assert len(excel_rows) == 200
    assert len(svc.projects) == 200

    for pid, row in excel_rows.items():
        det = svc.get_property_details(pid)
        assert det is not None
        assert det["project_id"] == pid
        assert det["project_name"] == row["Project_Name"]
        assert det["city"] == row["City"]
        assert det["locality"] == row["Locality"]
        assert det["full_address"] == row["Full_Address"]
        assert det["amenities"] == row["Amenities"]
        assert float(det["price"]) == float(row["price"])

        loc = tool_get_property_location(None, GetPropertyLocationToolInput(project_id=pid))
        assert loc.success is True
        assert loc.data["project_id"] == pid
        assert loc.data["full_address"] == row["Full_Address"]
        assert loc.data["google_maps_url"] is not None

        feat_str = str(row.get("Featured_BHK") or "")
        feat_m = re.search(r"\b(\d+)\s*bhk\b", feat_str, flags=re.IGNORECASE)
        if feat_m:
            feat_int = int(feat_m.group(1))
            p_feat = tool_get_property_price(None, GetPropertyPriceToolInput(unit_id=pid, bhk=feat_int))
            assert p_feat.data["price_available_for_bhk"] is True

            other_bhk = 4 if feat_int != 4 else 2
            p_other = tool_get_property_price(None, GetPropertyPriceToolInput(unit_id=pid, bhk=other_bhk))
            assert p_other.data["price_available_for_bhk"] is False
            assert p_other.data["estimated_price_range"] is None


def test_all_200_projects_strict_image_categories(catalog_and_excel, monkeypatch):
    monkeypatch.setenv("ILLUSTRATIVE_DEMO_IMAGES", "true")
    svc, _ = catalog_and_excel
    for pid in svc.projects:
        # 1. Generic apartment pictures -> FRONT_ELEVATION (unavailable when no verified front elevation exists)
        front = tool_show_property_images(None, ShowPropertyImagesToolInput(project_id=pid, image_filter="apartment pictures"))
        assert front.data["image_intent"] == "FRONT_ELEVATION"
        assert front.data["has_images"] is True

        # 2. Exterior only -> strictly Project_ID and exterior
        ext = tool_show_property_images(None, ShowPropertyImagesToolInput(project_id=pid, image_filter="exterior"))
        assert ext.data["has_images"] is True
        assert all(i["project_id"] == pid for i in ext.data["images"])

        # 3. Interior only -> strictly Project_ID and interior (plots intentionally have no interior)
        intr = tool_show_property_images(None, ShowPropertyImagesToolInput(project_id=pid, image_filter="interior"))
        if "plot" not in str(svc.projects[pid].get("Project_Type") or "").lower():
            assert intr.data["has_images"] is True
        assert all(i["project_id"] == pid for i in intr.data["images"])


def test_gurugram_zero_results_and_southpoint_court_amenities(catalog_and_excel):
    for q in ("Gurugram", "Gurgaon"):
        res = tool_search_properties(None, SearchPropertiesToolInput(city=q))
        assert res.success is True
        assert res.data["total_matches"] == 0
        assert "Bengaluru" in res.data["voice_grounding"]

    sc = tool_show_property_images(None, ShowPropertyImagesToolInput(project_id="BM-0013", image_filter="amenities"))
    assert sc.success is True
    assert sc.data["has_images"] is True
    assert len(sc.data["images"]) == 4
    assert all(i["url"].startswith(("/property-images/demo-catalogue/", "/property-images/apartments/", "https://")) for i in sc.data["images"])


def test_env_dry_run_disabled_and_mic_ui_status_fixed():
    env_file = BACKEND_ROOT / (".env" if (BACKEND_ROOT / ".env").exists() else ".env.example")
    env_text = env_file.read_text(encoding="utf-8")
    assert "dry_run_test_mode=false" in env_text.lower()

    customer_tsx = (BACKEND_ROOT.parent / "frontend" / "src" / "app" / "customer" / "page.tsx").read_text(encoding="utf-8")
    assert "Microphone Inactive" in customer_tsx
    assert "Advisor Speaking" in customer_tsx
