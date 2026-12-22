from app.services.agent.dispatcher import dispatch_agent_tool
from app.services.real_estate.demo_dataset import DemoDatasetService


def _svc() -> DemoDatasetService:
    DemoDatasetService._instance = None
    return DemoDatasetService.get_instance()


def test_1_and_2_exactly_200_unique_properties_across_three_sheets():
    svc = _svc()
    assert svc.is_updated_catalog is True
    assert len(svc.projects) == 200
    assert svc.sheet_counts == {"Apartments": 100, "Villas": 20, "Mixed": 80}


def test_3_old_catalog_records_not_returned():
    svc = _svc()
    for old_id in ("PRJ_002", "PRJ_005", "PRJ_008", "PRJ_010", "PRJ_056"):
        assert old_id not in svc.projects
        assert svc.get_property_details(old_id) is None


def test_4_apartments_3bhk_bangalore():
    _svc()
    resp = dispatch_agent_tool(
        None,
        "search_properties",
        {"city": "Bangalore", "configuration_type": "3BHK", "property_type": "Apartment"},
    )
    assert resp.success is True
    props = resp.data["properties"]
    assert len(props) >= 1
    for p in props:
        assert p["city"] == "Bengaluru"
        assert p["source_sheet"] in {"Apartments", "Mixed"}
        assert "3 BHK" in str(p["configuration"])


def test_5_villas_in_chennai():
    _svc()
    resp = dispatch_agent_tool(
        None,
        "search_properties",
        {"city": "Chennai", "property_type": "Villa"},
    )
    assert resp.success is True
    props = resp.data["properties"]
    assert len(props) >= 1
    for p in props:
        assert p["city"] == "Chennai"
        assert p["source_sheet"] == "Villas"
        assert "villa" in str(p["project_type"]).lower()


def test_6_mixed_commercial_and_industrial_searches():
    _svc()
    mixed_resp = dispatch_agent_tool(None, "search_properties", {"property_type": "Mixed", "limit": 5})
    assert mixed_resp.success is True
    assert len(mixed_resp.data["properties"]) >= 1
    assert all(p["source_sheet"] == "Mixed" for p in mixed_resp.data["properties"])

    comm_resp = dispatch_agent_tool(None, "search_properties", {"property_type": "Commercial", "limit": 5})
    assert comm_resp.success is True
    assert len(comm_resp.data["properties"]) >= 1
    assert all(p["property_category"] == "Commercial" for p in comm_resp.data["properties"])

    ind_resp = dispatch_agent_tool(None, "search_properties", {"property_type": "Industrial", "limit": 5})
    assert ind_resp.success is True
    assert len(ind_resp.data["properties"]) >= 1
    assert all(p["property_category"] == "Industrial" for p in ind_resp.data["properties"])


def test_7_and_8_city_state_bhk_and_budget_filters():
    svc = _svc()
    coimbatore = svc.search_properties(city="Coimbatore", limit=5)
    assert len(coimbatore) >= 1 and all(p["city"] == "Coimbatore" for p in coimbatore)

    tn = svc.search_properties(city="Tamil Nadu", limit=5)
    assert len(tn) >= 1 and all(p["state"] == "Tamil Nadu" for p in tn)

    budget_2bhk = svc.search_properties(bhk=2, min_budget=5_000_000, max_budget=7_500_000, limit=10)
    assert len(budget_2bhk) >= 1
    for p in budget_2bhk:
        assert 5_000_000 <= float(p["price"]) <= 7_500_000


def test_9_and_10_prices_amenities_and_offers_match_excel():
    _svc()
    details = dispatch_agent_tool(None, "get_property_details", {"unit_id": "BM-0001"})
    assert details.success is True
    assert details.data["project_name"] == "Residential Property 1"
    assert float(details.data["price"]) == 11200000.0
    assert "Swimming Pool" in details.data["amenities"]

    price_resp = dispatch_agent_tool(None, "get_property_price", {"unit_id": "BM-0001"})
    assert price_resp.success is True
    assert "1.12" in price_resp.data["spoken_price_script"]

    no_offer = dispatch_agent_tool(None, "get_property_offers", {"project_identifier": "BM-0001"})
    assert no_offer.success is True
    assert no_offer.data["has_offers"] is False


def test_11_image_references_belong_to_project_and_filter_by_room_or_amenity(monkeypatch):
    monkeypatch.setenv("ILLUSTRATIVE_DEMO_IMAGES", "true")
    _svc()
    all_imgs = dispatch_agent_tool(
        None, "show_property_images", {"project_id": "BM-0001", "image_filter": "exterior and interior"}
    )
    assert all_imgs.success is True
    assert all_imgs.data["has_images"] is True
    assert len(all_imgs.data["images"]) == 4

    bedroom_imgs = dispatch_agent_tool(
        None, "show_property_images", {"project_id": "BM-0001", "image_filter": "bedroom"}
    )
    assert bedroom_imgs.success is True
    assert bedroom_imgs.data["image_intent"] == "BEDROOM"
    assert bedroom_imgs.data["has_images"] is False

    pool_imgs = dispatch_agent_tool(
        None, "show_property_images", {"project_id": "BM-0001", "image_filter": "swimming pool"}
    )
    assert pool_imgs.success is True
    assert len(pool_imgs.data["images"]) == 1
    assert pool_imgs.data["images"][0]["url"].startswith(("/property-images/demo-catalogue/", "/property-images/apartments/", "https://"))
    assert pool_imgs.data["images"][0]["amenity_name"].lower() == "swimming pool"
