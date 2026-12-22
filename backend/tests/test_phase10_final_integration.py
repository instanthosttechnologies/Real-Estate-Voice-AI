
from decimal import Decimal
from types import SimpleNamespace

from app.services.real_estate.requirements import (
    ExtractedCustomerRequirements,
)

from app.services.real_estate.conversation_engine import (
    extract_multi_attribute_requirements,
)

from app.services.real_estate.search_state_guard import (
    build_authoritative_list_arguments,
)

from app.services.real_estate.phase10_final_guard import (
    explicit_visit_query,
    is_readonly_customer_question,
    protect_search_arguments,
    restore_cleared_requirements,
    resolve_named_visit,
)

from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.orchestrator import VoiceSessionOrchestrator


def new_state():
    return SimpleNamespace(
        requirements=ExtractedCustomerRequirements(),
        selected_property=None,
        explicitly_selected_property_id=None,
        last_search_criteria=None,
        last_search_all_matches=[],
    )


def test_readonly_images_do_not_create_preferences():
    state = new_state()

    state.last_search_criteria = {"city": "Bengaluru"}

    state.selected_property = {"project_id": "BM-0006"}

    before = state.requirements.model_dump()

    for question in (
        "Show me the swimming pool pictures",
        "Show me exterior and interior pictures",
        "Which property is ready to move and fully furnished?",
        "Does this apartment have a gym?",
    ):
        extract_multi_attribute_requirements(question, state)

        assert state.requirements.model_dump() == before


def test_cleared_preferences_cannot_be_restored():
    previous = ExtractedCustomerRequirements(
        preferred_city="Chennai",
        no_preference_fields=[
            "furnishing",
            "property_status",
            "budget_max",
            "configuration_type",
        ],
    )

    current = previous.model_copy(deep=True)

    current.furnishing = "Fully furnished"
    current.property_status = "Ready to Move"
    current.budget_max = Decimal("10000000")
    current.allowed_bhks = [3]

    restore_cleared_requirements(current, previous)

    assert current.furnishing is None
    assert current.property_status is None
    assert current.budget_max is None
    assert current.allowed_bhks == []

    args = {
        "city": "Chennai",
        "furnishing": "Fully furnished",
        "property_status": "Ready to Move",
        "max_budget": 10000000,
        "allowed_bhks": [3],
    }

    protect_search_arguments(current, args)

    assert args == {"city": "Chennai"}


def test_visit_name_extraction():
    assert explicit_visit_query(
        "Before making a decision, I would like to visit Residential Property 15."
    ) == "Residential Property 15"

    assert explicit_visit_query(
        "I want to visit Residential Property 15 tomorrow"
    ) == "Residential Property 15"

    assert explicit_visit_query(
        "I don't want to visit Residential Property 15"
    ) is None

    assert explicit_visit_query(
        "I want to visit this property"
    ) is None


def test_verified_visit_resolution_without_booking():
    class Dataset:
        def resolve_property_with_confidence(self, query):
            assert query == "Residential Property 15"

            return {
                "status": "resolved",
                "confidence": 1.0,
                "project_id": "BM-0015",
            }

        def get_property_details(self, project_id):
            return {
                "project_id": project_id,
                "project_name": "Residential Property 15",
                "verification_status": "verified",
                "publish_to_ai": True,
            }

    result = resolve_named_visit(
        Dataset(),
        "I would like to visit Residential Property 15",
    )

    assert result["project_id"] == "BM-0015"


def test_canonical_image_categories():
    ds = DemoDatasetService.get_instance()

    for category in (
        "FRONT_ELEVATION",
        "EXTERIOR",
        "INTERIOR",
        "EXTERIOR_AND_INTERIOR",
        "FRONT_ELEVATION_AND_AMENITIES",
        "ALL_IMAGES_EXPLICIT",
    ):
        assert ds.classify_image_intent(category) == category

    assert VoiceSessionOrchestrator._resolve_image_filter_from_text(
        "Show me exterior and interior pictures"
    ) == "EXTERIOR_AND_INTERIOR"

    combined = VoiceSessionOrchestrator._resolve_image_filter_from_text(
        "Show front elevation, exterior and interior photos"
    )

    assert combined.startswith("multi_category:")

    assert set(combined.split(":", 1)[1].split(",")) == {
        "front_elevation",
        "exterior",
        "interior",
    }


def test_actual_catalogue_image_delivery(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setattr(settings, "ILLUSTRATIVE_DEMO_IMAGES", True)

    ds = DemoDatasetService.get_instance()

    from app.schemas.agent_tools import ShowPropertyImagesToolInput
    from app.services.agent.tools import tool_show_property_images

    response = tool_show_property_images(
        None,
        ShowPropertyImagesToolInput(
            project_id="BM-0022",
            image_filter="EXTERIOR_AND_INTERIOR",
        ),
    )

    assert response.success

    images = response.data["images"]

    assert len(images) == 4

    assert {image["category"] for image in images} == {
        "exterior",
        "interior",
    }

    assert all(
        image["project_id"] == "BM-0022"
        for image in images
    )

    front = ds.get_property_images(
        "BM-0022",
        image_filter="FRONT_ELEVATION",
    )

    assert len(front["images"]) == 1
    assert front["images"][0]["category"] == "front_elevation"

    combined = ds.get_property_images(
        "BM-0022",
        image_filter="multi_category:front_elevation,exterior,interior",
    )

    assert len(combined["images"]) == 5

    assert {item["category"] for item in combined["images"]} == {
        "front_elevation",
        "exterior",
        "interior",
    }


def test_persistent_conversation_catalogue_replay():
    ds = DemoDatasetService.get_instance()

    state = new_state()

    def turn(text):
        return extract_multi_attribute_requirements(text, state)

    def verify(question, expected_ids):
        turn(question)

        args = build_authoritative_list_arguments(
            state.requirements,
            {
                "city": "Mumbai",
                "property_type": "Apartment",
                "furnishing": "Fully furnished",
                "property_status": "Ready to Move",
                "max_budget": 5000000,
                "allowed_bhks": [1],
                "nearby_facilities": ["Hospital"],
            },
            question,
        )

        assert args is not None

        mapping = {
            "city": "city",
            "property_type": "property_type",
            "property_category": "property_category",
            "allowed_bhks": "allowed_bhks",
            "max_budget": "max_budget",
            "nearby_facilities": "nearby_facilities",
            "property_status": "property_status",
            "furnishing": "furnishing",
        }

        search_args = {
            target: args[key]
            for key, target in mapping.items()
            if key in args
        }

        records = ds.search_properties(
            **search_args,
            limit=200,
        )

        actual = {
            str(
                item.get("project_id")
                or item.get("Project_ID")
                or (item.get("raw_attributes") or {}).get("Project_ID")
            )
            for item in records
        }

        assert actual == set(expected_ids)
        assert len(records) == len(expected_ids)

        state.last_search_criteria = args
        state.last_search_all_matches = records

    turn("I want an apartment in Bangalore")
    turn("My budget is one crore")
    turn("I prefer two or three BHK")
    turn("I prefer a property near a school")

    verify(
        "Show me all matching properties",
        [
            "BM-0006", "BM-0022", "BM-0038",
            "BM-0054", "BM-0070", "BM-0086",
        ],
    )

    before = state.requirements.model_dump()

    turn("Which property is ready to move and fully furnished")

    assert state.requirements.model_dump() == before

    turn("Actually I prefer villas instead of apartments")
    turn("Increase my budget to three crore")
    turn("Any BHK is fine and forget my school preference")

    verify(
        "Show me all matching villas in Bangalore",
        ["BM-0102", "BM-0112"],
    )

    turn("Actually I prefer Chennai instead of Bangalore")
    turn("I don't have any budget restrictions")

    verify(
        "Show me all available villas in Chennai",
        ["BM-0101", "BM-0106", "BM-0111", "BM-0116"],
    )

    verify(
        "Show me all residential properties in Chennai",
        [
            "BM-0001", "BM-0008", "BM-0015", "BM-0024",
            "BM-0031", "BM-0040", "BM-0047", "BM-0056",
            "BM-0063", "BM-0072", "BM-0079", "BM-0088",
            "BM-0095", "BM-0101", "BM-0106", "BM-0111",
            "BM-0116", "BM-0122", "BM-0129", "BM-0157",
        ],
    )

    turn("I only want fully furnished and ready to move villas")

    verify(
        "Don't apply any filters show me all villas in Chennai",
        ["BM-0101", "BM-0106", "BM-0111", "BM-0116"],
    )

    resolved = ds.resolve_property_with_confidence(
        "Residential Property 15"
    )

    assert resolved["status"] == "resolved"
    assert resolved["project_id"] == "BM-0015"
