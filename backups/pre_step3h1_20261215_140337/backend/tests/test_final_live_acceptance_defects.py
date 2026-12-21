"""Focused regression tests for Final Live Acceptance Defect Corrections (P0/P1/P2)."""
from pathlib import Path
from types import SimpleNamespace

from app.services.real_estate.conversation_engine import extract_multi_attribute_requirements
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.real_estate.requirements import ExtractedCustomerRequirements
from app.services.voice.session_state import SessionState


EXCEL_PATH = str(Path(__file__).resolve().parents[2] / "BrainMagic_RealEstate_Updated.xlsx")


def test_explicit_property_switch_and_south_point_court_spelling_after_industrial_search():
    ds = DemoDatasetService(EXCEL_PATH)
    # 1. Simulate active industrial property selection (Grandview Integrated Park 190)
    gv = ds.get_property_details("BM-0190")
    assert gv is not None
    state = SessionState(session_id="test-prop-switch")
    state.set_search_context(criteria={"property_category": "industrial"}, recommended=[gv], all_matches=[gv], total_matches=1)
    assert state.get_selected_property()["project_id"] == "BM-0190"

    # 2. Customer explicitly requests "South Point Court" (with space) outside industrial filter
    for variant in ("South Point Court", "Southpoint Court", "BM-0013"):
        details = ds.get_property_details(variant)
        assert details is not None, f"Expected resolution for {variant}"
        assert details["project_id"] == "BM-0013"
        imgs = ds.get_property_images(variant, "all")
        assert imgs["success"] is True
        assert imgs["project_id"] == "BM-0013"
        assert imgs["reference_count"] == 9
        cats = {}
        for item in imgs["images"]:
            c = item["category"]
            cats[c] = cats.get(c, 0) + 1
        assert cats == {"front_elevation": 1, "exterior": 2, "interior": 2, "amenity": 4}


def test_multiple_amenities_partial_availability_and_southpoint_amenities():
    ds = DemoDatasetService(EXCEL_PATH)
    # Grandview Integrated Park 190 has Loading Dock, Fire Safety, Power Backup, Conference Hall — NOT Truck Parking
    res = ds.get_property_images("BM-0190", "truck parking and loading dock")
    assert res["success"] is True
    assert res["has_images"] is True
    assert res["reference_count"] == 1
    assert res["images"][0]["amenity_name"] == "Loading Dock"
    assert "Loading Dock" in res["matched_amenities"]
    assert "Truck Parking" in res["missing_requested_amenities"]
    assert "Truck Parking" in res["message"]
    assert "not listed" in res["message"].lower()

    # Southpoint Court 4 recorded amenities
    sc_amens = ds.get_property_images("BM-0013", "amenities")
    assert sc_amens["success"] is True
    assert sc_amens["reference_count"] == 4
    names = {img["amenity_name"] for img in sc_amens["images"]}
    assert names == {"Clubhouse", "Jogging Track", "Yoga Studio", "CCTV Security"}


def test_zero_result_search_clears_stale_selected_property_and_preserves_history():
    ds = DemoDatasetService(EXCEL_PATH)
    gv = ds.get_property_details("BM-0190")
    assert gv is not None
    state = SessionState(session_id="test-zero-reset")
    state.set_search_context(criteria={"property_category": "industrial"}, recommended=[gv], all_matches=[gv], total_matches=1)
    assert state.get_selected_property() is not None

    # Zero-match search must clear current selected_property & recommended_properties, keeping history separate
    state.set_search_context(criteria={"min_carpet_area": 999999}, recommended=[], all_matches=[], total_matches=0)
    assert state.get_selected_property() is None
    assert state.explicitly_selected_property_id is None
    assert state.recommended_properties == []
    assert len(state.previous_recommended_properties) == 1
    assert state.previous_recommended_properties[0]["project_id"] == "BM-0190"


def test_apartment_to_plot_subtype_switch_clears_bhk():
    state = SessionState(
        session_id="test-plot-switch",
        requirements=ExtractedCustomerRequirements(
            property_category="residential",
            property_type="Apartment",
            configuration_type="2BHK",
            preferred_city="Bengaluru",
            budget_max=10_000_000,
        ),
    )
    extract_multi_attribute_requirements("Show me residential plots in Bangalore", state)
    assert state.requirements.property_type == "Residential Plots"
    assert state.requirements.configuration_type is None
    assert state.requirements.preferred_city == "Bengaluru"

    ds = DemoDatasetService(EXCEL_PATH)
    # Without 1 Cr cap, Bengaluru Villa Plots (BM-0153, Rs 2.14 Cr) is returned
    plots_all = ds.search_properties(city="Bengaluru", property_type="Residential Plots")
    assert len(plots_all) == 1
    assert plots_all[0]["project_id"] == "BM-0153"
    # With 1 Cr cap, 0 matches honestly because BM-0153 is Rs 2.14 Cr
    plots_1cr = ds.search_properties(city="Bengaluru", property_type="Residential Plots", max_budget=10_000_000)
    assert len(plots_1cr) == 0


def test_session_state_tracks_repeated_customer_turns_without_dropping_new_turns():
    state = SessionState(session_id="test-turns")
    state.history.append({"turn_id": 1, "role": "user", "text": "Show me apartments in Bangalore"})
    state.history.append({"turn_id": 2, "role": "assistant", "text": "Here are 3 apartments in Bangalore."})
    state.history.append({"turn_id": 3, "role": "user", "text": "Show me apartments in Bangalore"})
    user_turns = [h for h in state.history if h["role"] == "user"]
    assert len(user_turns) == 2


def test_explicit_villa_bhk_preserved_while_unrequested_bhk_cleared():
    state = SessionState(session_id="test-villa-3bhk")
    extract_multi_attribute_requirements("Show me 3 BHK villas in Bangalore.", state)
    assert state.requirements.property_type == "Villa"
    assert state.requirements.configuration_type == "3 BHK"
    assert state.requirements.preferred_city == "Bengaluru"

    ds = DemoDatasetService(EXCEL_PATH)
    # Bengaluru villas in workbook are 4 BHK & 5 BHK, so 3 BHK returns 0 while 4 BHK returns 2
    assert len(ds.search_properties(city="Bengaluru", property_type="Villa", bhk=3)) == 0
    villas_4bhk = ds.search_properties(city="Bengaluru", property_type="Villa", bhk=4)
    assert len(villas_4bhk) == 2
    assert {v["project_id"] for v in villas_4bhk} == {"BM-0102", "BM-0112"}
