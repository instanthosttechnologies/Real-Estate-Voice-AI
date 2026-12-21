from app.services.agent.dispatcher import dispatch_agent_tool
from app.services.voice.session_state import SessionState


def test_phase8_bangalore_residential_price_extremum_and_memory(monkeypatch):
    monkeypatch.setenv("ILLUSTRATIVE_DEMO_IMAGES", "true")
    state = SessionState(session_id="phase8_mem_001")
    other_state = SessionState(session_id="phase8_mem_002")

    resp = dispatch_agent_tool(
        None, "search_properties", {"city": "Bangalore", "property_type": "residential"}
    )
    assert resp.success is True
    assert resp.data["total_matches"] == 23
    assert len(resp.data["all_matches"]) == 23

    state.set_search_context(
        criteria={"city": "Bangalore", "property_type": "residential"},
        recommended=resp.data["properties"][:3],
        all_matches=resp.data["all_matches"],
        price_summary=resp.data["price_summary"],
        total_matches=resp.data["total_matches"],
    )

    # Session isolation
    assert other_state.last_search_total_matches == 0
    assert other_state.selected_property is None

    # Highest priced
    highest = state.resolve_price_extremum("highest")
    assert highest is not None
    assert highest["project_name"] == "Brookfield Villa Enclave"
    assert highest["locality"] == "Yelahanka"
    assert highest["area_sqft"] == 4550
    assert state.selected_property["project_name"] == "Brookfield Villa Enclave"

    # Lowest priced
    lowest = state.resolve_price_extremum("lowest")
    assert lowest is not None
    assert lowest["project_name"] == "Springvale Crest"
    assert lowest["locality"] == "Electronic City"
    assert lowest["area_sqft"] == 600
    assert state.selected_property["project_id"] == "BM-0029"

    # Interior of selected lowest-priced property (Springvale Crest)
    img_resp = dispatch_agent_tool(
        None,
        "show_property_images",
        {"project_id": state.selected_property["project_id"], "image_filter": "interior"},
    )
    assert img_resp.success is True
    assert img_resp.data["project_id"] == "BM-0029"
    assert img_resp.data["has_images"] is True

    # Zero-match search clears stale selected_property
    state.set_search_context(criteria={"city": "Gurugram"}, recommended=[], all_matches=[], total_matches=0)
    assert state.selected_property is None
    assert state.last_search_total_matches == 0
