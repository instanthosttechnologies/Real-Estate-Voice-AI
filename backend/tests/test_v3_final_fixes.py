import pathlib, re, sqlite3, subprocess, sys
from pathlib import Path
from app.main import _parse_cors_origins
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.real_estate.property_resolver import PropertyAliasIndex

ROOT = Path(__file__).resolve().parents[2]


def test_d2_cors_parser_accepts_csv_and_json_and_strips_wildcard():
    assert _parse_cors_origins("https://realestate.brainmagicai.com") == [
        "https://realestate.brainmagicai.com"
    ]
    assert _parse_cors_origins("https://a.example.com, https://b.example.com, *") == [
        "https://a.example.com",
        "https://b.example.com",
    ]
    assert _parse_cors_origins('["https://realestate.brainmagicai.com","*"]') == [
        "https://realestate.brainmagicai.com"
    ]
    assert _parse_cors_origins("") == []


def test_d1_all_1776_dataset_images_match_frontend_allowlist():
    svc = DemoDatasetService.get_instance()
    demo_re = re.compile(r"^/property-images/demo-catalogue/[a-f0-9]+\.(?:jpg|jpeg|png|webp)$", re.I)
    apt_re = re.compile(r"^/property-images/apartments/[a-z0-9-]+\.jpg$")
    valid = 0
    for pid, imgs in svc.project_images.items():
        for im in imgs:
            url = str(im.get("Image_URL") or "").strip()
            if not url or url.lower() == "not applicable":
                continue
            assert im.get("Project_ID") == pid
            cat = str(im.get("Image_Category") or "").lower()
            assert demo_re.match(url) or (cat == "front_elevation" and apt_re.match(url)), url
            valid += 1
    assert valid == 1776


def test_official_sequential_200_property_identity_resolution():
    svc = DemoDatasetService.get_instance()
    proj_dict = svc.projects if isinstance(svc.projects, dict) else {p["project_id"]: p for p in svc.projects}
    assert len(proj_dict) == 200
    idx = PropertyAliasIndex(proj_dict)
    for spoken, expected in [
        ("Villa One", "BM-0101"),
        ("Villa 1", "BM-0101"),
        ("Villa Eleven", "BM-0111"),
        ("Villa 11", "BM-0111"),
        ("Villa Twelve", "BM-0112"),
        ("Villa 12", "BM-0112"),
        ("Villa Seventeen", "BM-0117"),
        ("Villa 17", "BM-0117"),
        ("Residential Property One", "BM-0001"),
        ("Residential Property Thirteen", "BM-0013"),
        ("Residential Property Fifteen", "BM-0015"),
        ("Integrated Township One", "BM-0121"),
        ("Warehouse Five", "BM-0200"),
    ]:
        res = idx.resolve(spoken)
        pid = res.get("project_id") or (res.get("property") or {}).get("project_id")
        assert pid == expected, f"{spoken} -> {pid} != {expected}"
