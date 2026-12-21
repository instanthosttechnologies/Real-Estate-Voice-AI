"""Targeted regression tests for the four post-consolidation corrections."""
import uuid
from datetime import date, timedelta

from app.models.customer import Customer
from app.models.appointment import Appointment
from app.schemas.agent_tools import BookSiteVisitToolInput
from app.services.agent.tools import tool_book_site_visit
from app.services.real_estate.appointment_booking_service import book_appointment
from app.services.real_estate.conversation_engine import extract_multi_attribute_requirements
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.orchestrator import VoiceSessionOrchestrator
from app.services.voice.session_state import SessionState


def test_correction1_strict_allowed_bhks_and_categories():
    svc = DemoDatasetService.get_instance()
    # Strict 4 or 5 BHK villa search in Chennai must never include 3 BHK properties
    matches = svc.search_properties(
        city="Chennai",
        property_type="Villa",
        allowed_bhks=[4, 5],
        limit=len(svc.projects),
    )
    for m in matches:
        fbhk = str(m.get("featured_bhk") or "")
        assert "3 bhk" not in fbhk.lower(), f"Unexpected 3 BHK in strict [4, 5] BHK search: {m.get('project_name')} ({fbhk})"

    # Residential, commercial, industrial filtering must remain strict
    for cat in ("Residential", "Commercial", "Industrial"):
        cat_matches = svc.search_properties(property_category=cat, limit=10)
        for m in cat_matches:
            assert str(m.get("property_category") or "").strip().lower() == cat.lower()


def test_correction1_follow_up_villa_turns_preserve_allowed_bhks():
    state = SessionState(session_id="test_corr1")
    req = state.requirements
    # Turn 1: Bangalore
    extract_multi_attribute_requirements("Show me properties in Bangalore", state)
    assert req.preferred_city and ("bangalore" in req.preferred_city.lower() or "bengaluru" in req.preferred_city.lower())

    # Turn 2: Change to Chennai + 4 or 5 BHK villas
    extract_multi_attribute_requirements("Show me four or five BHK villas in Chennai only", state)
    assert req.preferred_city and req.preferred_city.lower() == "chennai"
    assert req.allowed_bhks == [4, 5]

    # Turn 3: Follow-up without repeating BHK must keep allowed_bhks=[4, 5]
    extract_multi_attribute_requirements("Show me all matching options", state)
    assert req.allowed_bhks == [4, 5]

    # Turn 4: Explicit relaxation clears BHK constraint
    extract_multi_attribute_requirements("Any BHK is fine", state)
    assert req.allowed_bhks == []
    assert "configuration_type" in req.no_preference_fields


def test_correction2_ordinal_resolution_tracks_latest_comparison_order():
    state = SessionState(session_id="test_corr2")
    prop_a = {"project_id": "P_ALPHA", "project_name": "Alpha Villas", "locality": "Anna Nagar"}
    prop_b = {"project_id": "P_BETA", "project_name": "Beta Garden Villas", "locality": "Tambaram"}
    prop_c = {"project_id": "P_GAMMA", "project_name": "Gamma Enclave", "locality": "OMR"}

    # Initial search list order: [Gamma, Beta, Alpha]
    state.set_recommended_properties([prop_c, prop_b, prop_a])
    assert state.select_property_by_ordinal(2)["project_id"] == "P_BETA"

    # Spoken/displayed comparison order: [Alpha, Beta]
    state.set_compared_properties([prop_a, prop_b])
    assert state.active_reference_context == "comparison"
    # Second compared property MUST be Beta, not Alpha or Gamma
    assert state.select_property_by_ordinal(2)["project_id"] == "P_BETA"
    assert state.select_property_by_ordinal(1)["project_id"] == "P_ALPHA"
    assert state.select_property_by_ordinal(-1)["project_id"] == "P_BETA"
    # Out-of-bounds returns None instead of guessing
    assert state.select_property_by_ordinal(3) is None

    # New recommendation list switches context back to recommendation
    state.set_recommended_properties([prop_c, prop_a])
    assert state.active_reference_context == "recommendation"
    assert state.select_property_by_ordinal(2)["project_id"] == "P_ALPHA"


def test_correction3_and_4_visitor_pass_and_advisor_scoping():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.db.base import Base

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    cust_a = Customer(
        full_name="Customer A",
        email="cust_a_four_corr@example.com",
        phone="+919876543210",
        is_verified=True,
    )
    cust_b = Customer(
        full_name="Customer B",
        email="cust_b_four_corr@example.com",
        phone="+919876543211",
        is_verified=True,
    )
    db.add_all([cust_a, cust_b])
    db.commit()
    db.refresh(cust_a)
    db.refresh(cust_b)

    # Schema must NOT default assigned_agent_name to "Senior Sales Advisor"
    schema_default = BookSiteVisitToolInput()
    assert schema_default.assigned_agent_name is None

    visit_day = date.today() + timedelta(days=3)

    # Booking 1: no explicit advisor -> must NOT invent "Senior Sales Advisor"
    appt_unassigned = book_appointment(
        db,
        customer_name=cust_a.full_name,
        property_name="Parkside Garden Villas",
        visit_date=visit_day,
        visit_time="10:00 AM",
        customer_id=cust_a.id,
        assigned_agent=None,
    )
    assert appt_unassigned.assigned_agent is None

    orch_a = VoiceSessionOrchestrator(session_id="sess_a", driver=None, db=db)
    orch_a.customer_id = cust_a.id
    orch_a.is_verified = True
    orch_a.user_role = "customer"
    orch_a._confirmed_bookings.append({
        "visiting_id": appt_unassigned.visiting_id,
        "property_name": appt_unassigned.property_name,
        "visit_date": appt_unassigned.visit_date.isoformat(),
        "visit_time": appt_unassigned.visit_time,
        "assigned_agent": None,
        "property_consultant": "Ramesh Menon",
        "confirmation_email_sent": True,
    })

    summary_ok = orch_a.get_customer_visitor_pass_and_advisor_summary("how to download visit report")
    assert summary_ok["authorized"] is True
    assert summary_ok["confirmed_booking_found"] is True
    assert summary_ok["visitor_pass_available"] is True
    assert appt_unassigned.visiting_id in summary_ok["voice_summary"]
    assert "Download Site Visit PDF" in summary_ok["voice_summary"]
    assert f"Visitor_Pass_{appt_unassigned.visiting_id}.pdf" in summary_ok["voice_summary"]
    assert "no specific site visit advisor has been assigned" in summary_ok["voice_summary"].lower()
    assert "Ramesh Menon" in summary_ok["voice_summary"]

    # Failed email delivery case
    orch_a._confirmed_bookings[-1]["confirmation_email_sent"] = False
    summary_mail_fail = orch_a.get_customer_visitor_pass_and_advisor_summary("visitor pass")
    assert "could not be delivered" in summary_mail_fail["voice_summary"].lower()
    assert "Download Site Visit PDF" in summary_mail_fail["voice_summary"]

    # Customer B has no booking -> must NOT see Customer A's visitor pass or advisor
    orch_b = VoiceSessionOrchestrator(session_id="sess_b", driver=None, db=db)
    orch_b.customer_id = cust_b.id
    orch_b.is_verified = True
    orch_b.user_role = "customer"
    summary_b = orch_b.get_customer_visitor_pass_and_advisor_summary("visitor pass")
    assert summary_b["confirmed_booking_found"] is False
    assert summary_b["visitor_pass_available"] is False
    assert appt_unassigned.visiting_id not in summary_b["voice_summary"]

    # Booking 2 for Customer B with explicit assigned advisor
    appt_assigned = book_appointment(
        db,
        customer_name=cust_b.full_name,
        property_name="Olive Villas",
        visit_date=visit_day + timedelta(days=1),
        visit_time="11:00 AM",
        customer_id=cust_b.id,
        assigned_agent="Ananya Krishnan",
    )
    assert appt_assigned.assigned_agent == "Ananya Krishnan"
    summary_b2 = orch_b.get_customer_visitor_pass_and_advisor_summary("who is my advisor")
    assert summary_b2["confirmed_booking_found"] is True
    assert summary_b2["assigned_agent"] == "Ananya Krishnan"
    assert "Ananya Krishnan" in summary_b2["voice_summary"]


def test_correction_locality_and_city_voice_announcement_and_fallback():
    from app.services.real_estate.demo_dataset import DemoDatasetService

    # 1. General search_properties preserves both city and locality for natural announcement,
    #    while omitting full street address unless explicitly requested via details/location.
    sample_bangalore_1 = {
        "project_id": "P_BLR_1",
        "project_name": "Stonebridge Garden Villas",
        "city": "Bengaluru",
        "locality": "Electronic City",
        "full_address": "101 Tech Park Road, Electronic City, Bengaluru",
    }
    sample_bangalore_2 = {
        "project_id": "P_BLR_2",
        "project_name": "Westbrook Villas",
        "city": "Bengaluru",
        "locality": "Yelahanka",
        "full_address": "22 Lake View Road, Yelahanka, Bengaluru",
    }
    sample_no_locality = {
        "project_id": "P_CHE_NOLOC",
        "project_name": "Coastal Enclave",
        "city": "Chennai",
        "locality": None,
        "full_address": "Chennai",
    }
    search_payload = {
        "tool_name": "search_properties",
        "success": True,
        "data": {
            "properties": [dict(sample_bangalore_1), dict(sample_bangalore_2), dict(sample_no_locality)],
            "voice_summary": "I found 3 matching villa listings.",
        },
    }
    sanitized_search = VoiceSessionOrchestrator._customer_safe_tool_result(search_payload)
    props = sanitized_search["data"]["properties"]
    assert props[0]["city"] == "Bengaluru" and props[0]["locality"] == "Electronic City"
    assert props[1]["city"] == "Bengaluru" and props[1]["locality"] == "Yelahanka"
    assert props[2]["city"] == "Chennai" and props[2]["locality"] is None
    for vp in props:
        assert "full_address" not in vp
        assert "address" not in vp

    # 2. Explicit details/location request preserves full_address
    details_payload = {
        "tool_name": "get_property_details",
        "success": True,
        "data": dict(sample_bangalore_1),
    }
    sanitized_details = VoiceSessionOrchestrator._customer_safe_tool_result(details_payload)
    assert sanitized_details["data"]["locality"] == "Electronic City"
    assert sanitized_details["data"]["full_address"] == "101 Tech Park Road, Electronic City, Bengaluru"

    # 3. Switching between Bangalore and Chennai + strict BHK/budget filtering
    svc = DemoDatasetService.get_instance()
    blr_villas = svc.search_properties(city="Bangalore", property_type="Villa", allowed_bhks=[4, 5], limit=10)
    chn_villas = svc.search_properties(city="Chennai", property_type="Villa", allowed_bhks=[4, 5], limit=10)
    for m in blr_villas:
        assert "bengaluru" in str(m.get("city") or "").lower() or "bangalore" in str(m.get("city") or "").lower()
    for m in chn_villas:
        assert "chennai" in str(m.get("city") or "").lower()
        assert "3 bhk" not in str(m.get("featured_bhk") or "").lower()
