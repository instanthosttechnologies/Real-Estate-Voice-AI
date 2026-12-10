
from decimal import Decimal

from app.services.real_estate.requirements import (
    ExtractedCustomerRequirements,
)

from app.services.real_estate.search_state_guard import (
    build_authoritative_list_arguments,
)


def test_show_all_preserves_authoritative_requirements():

    req = ExtractedCustomerRequirements(
        preferred_city="Bengaluru",
        property_category="residential",
        property_type="Apartment",
        allowed_bhks=[2, 3],
        budget_max=Decimal("10000000"),
        desired_nearby_facilities=["School"],
    )

    before = req.model_dump()

    args = build_authoritative_list_arguments(
        req,
        {
            "city": "Chennai",
            "max_budget": 30000000,
            "property_type": "Villa",
            "furnishing": "Fully furnished",
            "property_status": "Ready to Move",
            "allowed_bhks": [4],
        },
        "Show me all matching properties",
    )

    assert args["city"] == "Bengaluru"
    assert args["property_type"] == "Apartment"
    assert args["max_budget"] == 10000000
    assert args["allowed_bhks"] == [2, 3]
    assert args["nearby_facilities"] == ["School"]
    assert args["show_all"] is True

    assert "furnishing" not in args
    assert "property_status" not in args

    assert req.model_dump() == before


def test_unrestricted_villas_remove_stale_arguments():

    req = ExtractedCustomerRequirements(
        preferred_city="Chennai",
        property_category="residential",
        property_type="Villa",
        no_preference_fields=[
            "budget_max",
            "budget_min",
            "configuration_type",
            "furnishing",
            "property_status",
            "desired_amenities",
            "desired_nearby_facilities",
        ],
    )

    args = build_authoritative_list_arguments(
        req,
        {
            "city": "Bengaluru",
            "property_type": "Apartment",
            "max_budget": 30000000,
            "min_budget": 10000000,
            "furnishing": "Fully furnished",
            "property_status": "Ready to Move",
            "required_amenities": ["Gym"],
            "nearby_facilities": ["School"],
            "configuration_type": "4 BHK",
            "allowed_bhks": [4],
            "project_name": "Westbrook Villas",
            "exclude_project_ids": ["BM-0101"],
        },
        "Don't apply any filters show me all villas in Chennai",
    )

    assert args == {
        "city": "Chennai",
        "property_category": "residential",
        "property_type": "Villa",
        "show_all": True,
    }


def test_explicit_preferences_are_preserved():

    req = ExtractedCustomerRequirements(
        preferred_city="Chennai",
        property_type="Villa",
        property_status="Ready to Move",
        furnishing="Fully furnished",
        min_area_sqft=1500,
        max_area_sqft=4000,
    )

    args = build_authoritative_list_arguments(
        req,
        {},
        "Show me all matching villas",
    )

    assert args["property_status"] == "Ready to Move"
    assert args["furnishing"] == "Fully furnished"
    assert args["min_carpet_area"] == 1500
    assert args["max_carpet_area"] == 4000


def test_all_residential_does_not_restore_villa_filter():

    req = ExtractedCustomerRequirements(
        preferred_city="Chennai",
        property_category="residential",
    )

    args = build_authoritative_list_arguments(
        req,
        {
            "property_type": "Villa",
            "furnishing": "Fully furnished",
        },
        "Show me all residential properties in Chennai",
    )

    assert "property_type" not in args
    assert "furnishing" not in args
    assert args["property_category"] == "residential"


def test_ordinary_requests_keep_existing_workflow():

    req = ExtractedCustomerRequirements(
        preferred_city="Chennai",
        property_type="Villa",
    )

    for question in [
        "Show me the front elevation",
        "I want to visit Harbor Meadows",
        "Which property is fully furnished",
        "Show me another villa",
        "What is the price",
        "Show me all pictures",
    ]:
        assert build_authoritative_list_arguments(
            req, {}, question
        ) is None
