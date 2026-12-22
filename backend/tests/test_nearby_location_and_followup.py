"""Phase 2, 3, 4 & 6 Tests: Nearby Location Intelligence, Follow-up Enhancement & Villa Offer Audit."""
from pathlib import Path
from sqlalchemy import create_engine, inspect

from app.models.nearby_facility import PropertyNearbyFacility
from app.schemas.agent_tools import (
    GetPropertyLocationToolInput,
    GetPropertyOffersToolInput,
    SearchPropertiesToolInput,
)
from app.services.agent.tools import (
    tool_get_property_location,
    tool_get_property_offers,
    tool_search_properties,
)
from app.services.real_estate.conversation_engine import (
    extract_multi_attribute_requirements,
    select_next_question,
)
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.session_state import SessionState


EXCEL_PATH = str(Path(__file__).resolve().parents[2] / "BrainMagic_RealEstate_Updated.xlsx")


def test_nearby_facility_schema_migration_idempotent(tmp_path):
    db_file = tmp_path / "isolated_nearby.sqlite3"
    engine = create_engine(f"sqlite:///{db_file}")
    PropertyNearbyFacility.__table__.create(bind=engine, checkfirst=True)
    PropertyNearbyFacility.__table__.create(bind=engine, checkfirst=True)
    insp = inspect(engine)
    assert "property_nearby_facilities" in insp.get_table_names()
    cols = {c["name"] for c in insp.get_columns("property_nearby_facilities")}
    assert {"project_id", "facility_name", "facility_type", "distance_km", "verification_status", "is_illustrative"}.issubset(cols)
    engine.dispose()


def test_all_200_projects_nearby_coverage_and_illustrative_unknown_distance():
    ds = DemoDatasetService(EXCEL_PATH)
    assert len(ds.projects) == 200
    total_units = sum(int(p.get("Available_Units") or 0) for p in ds.projects.values())
    assert total_units == 400

    covered = 0
    total_rels = 0
    for pid, proj in ds.projects.items():
        nf = proj.get("Nearby_Facilities") or []
        assert len(nf) >= 1, f"Expected nearby entries for {pid}"
        for item in nf:
            assert item["is_illustrative"] is False
            assert item["verification_status"] == "Verified Locality Reference (Approximate)"
            assert isinstance(item["distance_km"], float)
            assert str(item.get("source_url") or "").startswith("https://www.openstreetmap.org/")
            total_rels += 1
        covered += 1
    assert covered == 200
    assert total_rels == 1814


def test_nearby_facility_search_single_and_multiple_filters():
    ds = DemoDatasetService(EXCEL_PATH)
    hospital_matches = ds.search_properties(city="Bengaluru", nearby_facilities=["Hospital"], limit=50)
    assert len(hospital_matches) > 0
    for m in hospital_matches:
        types = {f["type"] for f in m["nearby_facilities"]}
        assert "Hospital" in types

    school_matches = ds.search_properties(city="Bengaluru", nearby_facilities=["School"], limit=50)
    assert len(school_matches) == 33
    for m in school_matches:
        types = {f["type"] for f in m["nearby_facilities"]}
        assert "School" in types

    blr_apt_school_1cr = ds.search_properties(
        city="Bengaluru",
        property_type="Apartment",
        allowed_bhks=[2, 3],
        max_budget=10_000_000,
        nearby_facilities=["School"],
        limit=50,
    )
    assert {m["project_id"] for m in blr_apt_school_1cr} == {
        "BM-0006", "BM-0022", "BM-0038", "BM-0054", "BM-0070", "BM-0086"
    }

    both_matches = ds.search_properties(city="Bengaluru", nearby_facilities=["School", "Hospital"], limit=50)
    assert len(both_matches) > 0
    for m in both_matches:
        types = {f["type"] for f in m["nearby_facilities"]}
        assert {"School", "Hospital"}.issubset(types)

    res_tool = tool_search_properties(
        None,
        SearchPropertiesToolInput(
            city="Bangalore",
            property_type="Apartment",
            allowed_bhks=[2, 3],
            max_budget=10_000_000,
            nearby_facilities=["School"],
            limit=10,
        ),
    )
    assert res_tool.success is True
    assert res_tool.data.get("total_matches") == 6
    assert {p["project_id"] for p in res_tool.data.get("all_matches", [])} == {
        "BM-0006", "BM-0022", "BM-0038", "BM-0054", "BM-0070", "BM-0086"
    }
    for item in res_tool.data.get("properties", []):
        assert any(f["type"] == "School" for f in item.get("nearby_facilities", []))


def test_nearby_facility_retrieval_by_id_and_name_and_unknown_distance_disclosure():
    loc_res = tool_get_property_location(
        None,
        GetPropertyLocationToolInput(project_id="BM-0013", include_nearby_query=True),
    )
    assert loc_res.success is True
    assert loc_res.data["project_name"] == "Residential Property 13"
    assert len(loc_res.data["nearby_facilities"]) >= 5
    assert loc_res.data["nearby_facilities_verified"] is False
    assert "locality reference point" in loc_res.data["voice_summary"].lower()

    ds = DemoDatasetService(EXCEL_PATH)
    det = ds.get_property_details("Residential Property 13")
    assert det is not None and len(det["nearby_facilities"]) >= 5
    assert "distance_km" in det["nearby_facilities"][0]


def test_followup_questions_skip_budget_removal_and_category_switching():
    state = SessionState(session_id="test-followup-nearby")

    extract_multi_attribute_requirements("I need an apartment in Bangalore near a school and hospital.", state)
    assert state.requirements.preferred_city == "Bengaluru"
    assert set(state.requirements.desired_nearby_facilities) == {"School", "Hospital"}

    # Selected-property question must NOT mutate search filters
    extract_multi_attribute_requirements("Does the second property have any nearby facilities?", state)
    assert set(state.requirements.desired_nearby_facilities) == {"School", "Hospital"}

    # Category switch to industrial clears School, keeps compatible city
    extract_multi_attribute_requirements("Actually show me industrial warehouses instead.", state)
    assert state.requirements.property_category == "industrial"
    assert "School" not in state.requirements.desired_nearby_facilities

    # Industrial follow-up must never ask BHK
    q1 = select_next_question(state)
    assert q1 is None or q1["field"] != "configuration_type"

    # Skip preference prevents repeating the skipped question
    if q1:
        state.requirements.asked_fields.append(q1["field"])
        extract_multi_attribute_requirements("Skip this", state)
        q2 = select_next_question(state)
        assert q2 is None or q2["field"] != q1["field"]

    # Budget removal clears budget_max
    extract_multi_attribute_requirements("Under 70 lakhs", state)
    assert state.requirements.budget_max is not None
    extract_multi_attribute_requirements("No budget limit", state)
    assert state.requirements.budget_max is None


def test_villa_offer_audit_by_id_vs_generic_category():
    # Specific villa with catalog offer returns offer
    res_specific = tool_get_property_offers(
        None,
        GetPropertyOffersToolInput(project_identifier="BM-0102"),
    )
    assert res_specific.success is True
    assert res_specific.data["has_offers"] is True
    assert "Modular kitchen" in res_specific.data["offers"][0]["offer_title"]

    # Category query now returns indicative catalog benefits with clear disclosure
    res_generic = tool_get_property_offers(
        None,
        GetPropertyOffersToolInput(project_identifier="villas"),
    )
    assert res_generic.success is True
    assert res_generic.data["has_offers"] is True
    assert res_generic.data["offer_scope"] == "category"
    assert res_generic.data["is_indicative_catalog_benefit"] is True


def test_bengaluru_villa_switching_multi_bhk_core_typo_and_sqlite_sync(tmp_path):
    from sqlalchemy.orm import sessionmaker
    from app.services.real_estate.nearby_sync import sync_nearby_facilities_to_db

    ds = DemoDatasetService(EXCEL_PATH)
    state = SessionState(session_id="test-villa-switch")

    # 1. Start with 2 BHK apartment in Bengaluru -> switch to villa clears stale 2BHK
    extract_multi_attribute_requirements("I need a two BHK apartment in Bangalore.", state)
    assert state.requirements.configuration_type == "2 BHK"
    extract_multi_attribute_requirements("I need a villa instead of an apartment, budget three core.", state)
    assert str(state.requirements.property_type or "").lower() == "villa"
    assert state.requirements.configuration_type is None
    assert int(state.requirements.budget_max) == 30_000_000
    villas_3cr = ds.search_properties(
        city=state.requirements.preferred_city,
        property_type=state.requirements.property_type,
        max_budget=float(state.requirements.budget_max),
        limit=20,
    )
    assert {v["project_id"] for v in villas_3cr} == {"BM-0102", "BM-0112"}

    # 2. Switch from villas to any property clears property_type="villa"
    extract_multi_attribute_requirements("Show me any property instead of villas.", state)
    assert state.requirements.property_type is None

    # 3. Multi-BHK ("two or three BHK") and facility removal ("forget my school preference")
    extract_multi_attribute_requirements("I need a school nearby and a two or three BHK apartment.", state)
    assert state.requirements.allowed_bhks == [2, 3]
    assert "School" in state.requirements.desired_nearby_facilities
    extract_multi_attribute_requirements("Forget my school preference.", state)
    assert "School" not in state.requirements.desired_nearby_facilities

    # 4. Idempotent SQLite sync of all 1,814 relationships
    db_file = tmp_path / "sync_test.sqlite3"
    eng = create_engine(f"sqlite:///{db_file}")
    Sess = sessionmaker(bind=eng)
    with Sess() as db:
        s1 = sync_nearby_facilities_to_db(db, ds)
        s2 = sync_nearby_facilities_to_db(db, ds)
    assert s1["total"] == 1814 and s1["inserted"] == 1814
    assert s2["total"] == 1814 and s2["inserted"] == 0 and s2["updated"] == 0
    eng.dispose()


def test_phase7_1_all_bengaluru_localities_have_verified_school():
    ds = DemoDatasetService(EXCEL_PATH)
    expected_localities = {
        "Whitefield",
        "Electronic City",
        "Sarjapur Road",
        "Hennur",
        "Marathahalli",
        "Hebbal",
        "Yelahanka",
    }
    seen = set()
    for proj in ds.projects.values():
        if str(proj.get("City") or "").strip() == "Bengaluru":
            loc = str(proj.get("Locality") or "").strip()
            seen.add(loc)
            nf = proj.get("Nearby_Facilities") or []
            assert any(f.get("type") == "School" for f in nf), f"Missing School for {proj.get('Project_ID')} ({loc})"
    assert expected_localities.issubset(seen)


def test_phase7_1_live_conversation_bengaluru_2_or_3_bhk_school_1cr_replay():
    state = SessionState(session_id="phase7-1-live-replay")
    extract_multi_attribute_requirements("I am looking for an apartment in Bangalore.", state)
    extract_multi_attribute_requirements("I prefer two or three BHK apartments near school.", state)
    extract_multi_attribute_requirements("Around one crore.", state)

    req = state.requirements
    assert req.preferred_city == "Bengaluru"
    assert req.property_type == "Apartment"
    assert req.allowed_bhks == [2, 3]
    assert int(req.budget_max) == 10_000_000
    assert req.desired_nearby_facilities == ["School"]

    res = tool_search_properties(
        None,
        SearchPropertiesToolInput(
            city=req.preferred_city,
            property_type=req.property_type,
            allowed_bhks=req.allowed_bhks,
            max_budget=int(req.budget_max),
            nearby_facilities=req.desired_nearby_facilities,
            limit=10,
        ),
    )
    assert res.success is True
    assert res.data.get("total_matches") == 6
    assert {p["project_id"] for p in res.data.get("all_matches", [])} == {
        "BM-0006", "BM-0022", "BM-0038", "BM-0054", "BM-0070", "BM-0086"
    }


def test_phase7_1_zero_match_grounding_and_school_vs_college_distinction(monkeypatch):
    ds = DemoDatasetService(EXCEL_PATH)
    # Build an isolated synthetic subset where Bengaluru apartments have College only (no School)
    synthetic_projects = {}
    for pid in ("BM-0006", "BM-0022"):
        clone = dict(ds.projects[pid])
        clone["Nearby_Facilities"] = [
            {
                "facility_id": f"SYN-COL-{pid}",
                "name": "Synthetic Engineering College",
                "type": "College",
                "distance_km": 1.2,
                "verification_status": "Verified Locality Reference (Approximate)",
                "is_illustrative": False,
                "source_url": "https://www.openstreetmap.org/node/1",
            }
        ]
        synthetic_projects[pid] = clone

    ds.projects = synthetic_projects
    monkeypatch.setattr(DemoDatasetService, "get_instance", classmethod(lambda cls: ds))

    # 1. School vs College distinction: College must NOT satisfy School
    assert len(ds.search_properties(city="Bengaluru", nearby_facilities=["College"], limit=10)) == 2
    assert len(ds.search_properties(city="Bengaluru", nearby_facilities=["School"], limit=10)) == 0

    # 2. Missing nearby facility data must NOT blame budget
    res = tool_search_properties(
        None,
        SearchPropertiesToolInput(
            city="Bangalore",
            property_type="Apartment",
            allowed_bhks=[2, 3],
            max_budget=10_000_000,
            nearby_facilities=["School"],
        ),
    )
    assert res.success is True
    assert res.data["total_matches"] == 0
    assert res.data["data_completeness_status"] == "missing_or_unmatched_facility_records"
    assert set(res.data["alternative_project_ids"]) == {"BM-0006", "BM-0022"}
    assert "nearby facilities" in res.data["relaxed_constraints"]
    vg = res.data["voice_grounding"].lower()
    assert "school" in vg or "nearby" in vg
    assert "for that budget" not in vg

    # 3. Genuine budget zero-match must still report budget/matching gap cleanly
    res_budget = tool_search_properties(
        None,
        SearchPropertiesToolInput(
            city="Bangalore",
            property_type="Apartment",
            max_budget=100_000,
        ),
    )
    assert res_budget.success is True
    assert res_budget.data["total_matches"] == 0
    assert "missing" not in str(res_budget.data["data_completeness_status"]).lower()
    assert "budget" in res_budget.data["relaxed_constraints"]
