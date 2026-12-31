"""32+ distinct automated regression scenarios for V4 multilingual Unicode PDF generation."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_verified_platform_customer
from app.db.session import get_db
from app.main import app
from app.models.appointment import Appointment
from app.models.customer import Customer
from app.services.multilingual_pdf import (
    build_conversation_pdf_bytes,
    build_unicode_site_visit_pdf_bytes,
    contains_devanagari,
    safe_filename_part,
    sanitize_pdf_text,
)


def _extract_pdf(pdf_bytes: bytes) -> tuple[int, str]:
    assert pdf_bytes.startswith(b"%PDF-"), "Missing PDF header"
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        text = "\n".join(page.get_text("text") for page in doc)
        return len(doc), text
    finally:
        doc.close()


def _make_customer(email: str, name: str = "Test Customer") -> Customer:
    return Customer(
        id=uuid.uuid4(),
        full_name=name,
        email=email,
        phone="+919876543210",
        is_verified=True,
    )


def _make_appointment(customer_id: uuid.UUID, visiting_id: str, property_name: str = "Godrej Aristocrat", city: str = "Gurugram") -> Appointment:
    return Appointment(
        id=str(uuid.uuid4()),
        visiting_id=visiting_id,
        customer_id=customer_id,
        customer_name="E2E PDF Visitor",
        contact_number="+919876543210",
        project_id="PROJ-001",
        property_name=property_name,
        property_address=f"Sector 49, {city}",
        city=city,
        visit_date=date(2027, 1, 10),
        visit_time="11:00 AM - 12:00 PM",
        appointment_type="Site Visit",
        booking_status="confirmed",
        booking_source="voice_ai",
    )


# ---------------------------------------------------------------------------
# 1–10: Conversation PDF language, currency, speakers & rich parts
# ---------------------------------------------------------------------------
def test_01_english_only_conversation():
    pdf = build_conversation_pdf_bytes(
        entries=[
            {"role": "user", "speaker": "Customer", "timestamp": "10:00 AM", "text": "I want a 2BHK apartment in Chennai under 1 crore."},
            {"role": "assistant", "speaker": "Robot", "timestamp": "10:01 AM", "text": "Here are verified 2BHK options in Chennai."},
        ],
        session_id="conv-en-01",
        customer_name="Aarav Sharma",
        customer_email="aarav@example.com",
    )
    pages, text = _extract_pdf(pdf)
    assert pages == 1
    assert "BRAINMAGIC REAL ESTATE AI" in text
    assert "conv-en-01" in text
    assert "Aarav Sharma" in text
    assert "2BHK apartment in Chennai" in text
    assert "Page 1 of 1" in text


def test_02_hindi_devanagari_only_conversation():
    pdf = build_conversation_pdf_bytes(
        entries=[
            {"role": "user", "speaker": "ग्राहक", "timestamp": "10:00", "text": "मुझे चेन्नई में दो बेडरूम का फ्लैट चाहिए।"},
            {"role": "assistant", "speaker": "रोबोट", "timestamp": "10:01", "text": "चेन्नई में उपलब्ध दो बेडरूम के आवासीय विकल्प यहाँ दिए गए हैं।"},
        ],
        session_id="conv-hi-02",
        customer_name="प्रिया शर्मा",
    )
    pages, text = _extract_pdf(pdf)
    assert pages == 1
    assert contains_devanagari(text), f"Devanagari missing from extracted PDF text: {text!r}"
    # Verify non-ligature Hindi substrings appear cleanly alongside shaped HarfBuzz glyphs
    assert "म" in text and "क" in text and "ह" in text
    assert len([ch for ch in text if "\u0900" <= ch <= "\u097F"]) >= 25


def test_03_mixed_english_and_hindi_conversation():
    pdf = build_conversation_pdf_bytes(
        entries=[
            {"role": "user", "speaker": "Customer", "text": "मुझे Pune में 3BHK flat चाहिए with swimming pool."},
            {"role": "assistant", "speaker": "Robot", "text": "Pune में आपके लिए 2 verified options हैं, starting ₹1.20 Cr."},
        ],
        session_id="conv-mix-03",
    )
    _, text = _extract_pdf(pdf)
    assert "Pune" in text
    assert "3BHK" in text
    assert contains_devanagari(text)
    assert "₹" in text or "1.20 Cr" in text


def test_04_roman_hindi_hinglish_conversation():
    pdf = build_conversation_pdf_bytes(
        entries=[
            {"role": "user", "text": "Mujhe Bengaluru mein 2BHK ghar chahiye gym ke saath."},
            {"role": "assistant", "text": "Ji zaroor, Bengaluru ke best options dikha raha hoon."},
        ],
        session_id="conv-hl-04",
    )
    _, text = _extract_pdf(pdf)
    assert "Mujhe Bengaluru mein 2BHK ghar chahiye" in text
    assert "Ji zaroor" in text


def test_05_indian_rupee_currency_symbols():
    pdf = build_conversation_pdf_bytes(
        entries=[
            {"role": "assistant", "text": "Price range: ₹85,00,000 – ₹1,45,00,000 (₹1.45 Cr all-inclusive)."},
        ],
        session_id="conv-inr-05",
    )
    _, text = _extract_pdf(pdf)
    assert "₹" in text
    assert "85,00,000" in text
    assert "1,45,00,000" in text


def test_06_long_property_description_wrapping():
    long_desc = (
        "Luxury waterfront residential tower featuring panoramic sea views, rooftop infinity pool, "
        "EV charging bays, double-height clubhouse lobby, rainwater harvesting, and 24x7 biometric security. "
    ) * 5
    pdf = build_conversation_pdf_bytes(
        entries=[{"role": "assistant", "text": long_desc}],
        session_id="conv-wrap-06",
    )
    pages, text = _extract_pdf(pdf)
    assert pages >= 1
    assert "waterfront residential tower" in text
    assert "biometric security" in text


def test_07_multipage_long_conversation():
    entries = [
        {"role": "user" if i % 2 == 0 else "assistant", "timestamp": f"10:{i % 60:02d}", "text": f"Turn {i}: मुझे बेंगलुरु में प्रॉपर्टी के बारे में जानकारी चाहिए। Details for option #{i} priced at ₹{90 + i} Lakh."}
        for i in range(45)
    ]
    pdf = build_conversation_pdf_bytes(entries=entries, session_id="conv-mp-07")
    pages, text = _extract_pdf(pdf)
    assert pages >= 2, f"Expected multi-page PDF, got {pages}"
    assert f"Page 1 of {pages}" in text
    assert f"Page {pages} of {pages}" in text
    assert "Turn 44:" in text


def test_08_conversation_with_catalogue_rich_part():
    pdf = build_conversation_pdf_bytes(
        entries=[
            {
                "role": "assistant",
                "text": "Here are top matches.",
                "richParts": [
                    {
                        "kind": "catalogue",
                        "properties": [
                            {"project_id": "P-101", "project_name": "Prestige Lakeside", "city": "Bengaluru", "configuration": "3BHK", "indicative_price_display": "₹1.80 Cr"},
                            {"project_id": "P-101", "project_name": "Prestige Lakeside", "city": "Bengaluru"},  # duplicate dedup check
                            {"project_id": "P-102", "project_name": "सनराइज रेजीडेंसी", "city": "पुणे", "configuration": "2BHK"},
                        ],
                    }
                ],
            }
        ],
        session_id="conv-cat-08",
    )
    _, text = _extract_pdf(pdf)
    assert "Property recommendations discussed" in text
    assert text.count("P-101") == 1
    assert "P-102" in text
    assert contains_devanagari(text)


def test_09_conversation_with_property_detail_rich_part():
    pdf = build_conversation_pdf_bytes(
        entries=[
            {
                "role": "assistant",
                "text": "Property details shared below.",
                "richParts": [{"kind": "property", "property": {"project_id": "P-202", "project_name": "Godrej Aristocrat", "locality": "Sector 49", "city": "Gurugram"}}],
            }
        ],
        session_id="conv-prop-09",
    )
    _, text = _extract_pdf(pdf)
    assert "Property details discussed" in text
    assert "Godrej Aristocrat" in text
    assert "Sector 49" in text


def test_10_conversation_with_visitor_pass_rich_part():
    pdf = build_conversation_pdf_bytes(
        entries=[
            {
                "role": "assistant",
                "text": "आपकी साइट विजिट की पुष्टि हो गई है।",
                "richParts": [
                    {
                        "kind": "visitor_pass",
                        "booking": {
                            "visiting_id": "VIS-HI-20270110",
                            "booking_status": "confirmed",
                            "property_name": "ओबेरॉय स्काई गार्डन",
                            "property_address": "मुंबई, महाराष्ट्र",
                            "visit_date": "2027-01-10",
                            "visit_time": "11:00 AM - 12:00 PM",
                            "assigned_agent": "रोहित वर्मा",
                        },
                    }
                ],
            }
        ],
        session_id="conv-vp-10",
    )
    _, text = _extract_pdf(pdf)
    assert "VIS-HI-20270110" in text
    assert contains_devanagari(text)
    assert "2027-01-10" in text


# ---------------------------------------------------------------------------
# 11–18: Site Visit / Appointment PDF scenarios
# ---------------------------------------------------------------------------
def test_11_site_visit_pdf_english():
    pdf = build_unicode_site_visit_pdf_bytes(
        {
            "visiting_id": "VIS-EN-001",
            "booking_status": "confirmed",
            "property_name": "DLF Camellias",
            "property_address": "Golf Course Road, Gurugram",
            "city": "Gurugram",
            "customer_name": "Rohan Kapoor",
            "contact_number": "+919811112222",
            "customer_email": "rohan@example.com",
            "visit_date": "2027-01-12",
            "visit_time": "10:00 AM - 11:00 AM",
            "assigned_agent": "Anita Nair",
        }
    )
    _, text = _extract_pdf(pdf)
    assert "DIGITAL VISITOR PASS" in text
    assert "VIS-EN-001" in text
    assert "DLF Camellias" in text
    assert "Rohan Kapoor" in text


def test_12_site_visit_pdf_hindi():
    pdf = build_unicode_site_visit_pdf_bytes(
        {
            "visiting_id": "VIS-HI-002",
            "booking_status": "confirmed",
            "property_name": "सूर्या रेजीडेंसी",
            "property_address": "कोरेगांव पार्क, पुणे",
            "city": "पुणे",
            "customer_name": "अनिता जोशी",
            "visit_date": "2027-01-15",
            "visit_time": "शाम 4:00 - 5:00 बजे",
        }
    )
    _, text = _extract_pdf(pdf)
    assert "VIS-HI-002" in text
    assert contains_devanagari(text)


def test_13_site_visit_pdf_mixed_language():
    pdf = build_unicode_site_visit_pdf_bytes(
        {
            "visiting_id": "VIS-MIX-003",
            "booking_status": "confirmed",
            "property_name": "Green Valley / ग्रीन वैली",
            "property_address": "OMR Road, चेन्नई",
            "city": "Chennai",
            "customer_name": "Vikram / विक्रम",
            "visit_date": "2027-01-18",
            "visit_time": "02:00 PM - 03:00 PM",
        }
    )
    _, text = _extract_pdf(pdf)
    assert "Green Valley" in text
    assert contains_devanagari(text)


def test_14_site_visit_pdf_rescheduled_status():
    pdf = build_unicode_site_visit_pdf_bytes(
        {"visiting_id": "VIS-RES-004", "booking_status": "rescheduled", "property_name": "Lodha Park", "city": "Mumbai"}
    )
    _, text = _extract_pdf(pdf)
    assert "RESCHEDULED" in text


def test_15_site_visit_pdf_cancelled_status():
    pdf = build_unicode_site_visit_pdf_bytes(
        {"visiting_id": "VIS-CAN-005", "booking_status": "cancelled", "property_name": "Lodha Park", "city": "Mumbai"}
    )
    _, text = _extract_pdf(pdf)
    assert "CANCELLED" in text


def test_16_site_visit_long_customer_name_and_address():
    long_name = "Dr. Venkatasubramanian Krishnamurthy-Raghavan Iyer III"
    long_addr = "Flat 4208, Tower B, Phase 3, Outer Ring Road Tech Corridor, Near Metro Pillar 148, Bellandur, Bengaluru, Karnataka 560103"
    pdf = build_unicode_site_visit_pdf_bytes(
        {"visiting_id": "VIS-LONG-006", "customer_name": long_name, "property_address": long_addr, "property_name": "Sobha Dream Acres", "city": "Bengaluru"}
    )
    _, text = _extract_pdf(pdf)
    assert "Venkatasubramanian" in text
    assert "560103" in text


def test_17_site_visit_with_notes_and_rupee():
    pdf = build_unicode_site_visit_pdf_bytes(
        {"visiting_id": "VIS-NOTE-007", "property_name": "Hiranandani Gardens", "customer_notes": "Budget ₹2.50 Cr, prefers east-facing unit."}
    )
    _, text = _extract_pdf(pdf)
    assert "₹" in text
    assert "2.50 Cr" in text


def test_18_site_visit_minimal_fields_no_crash():
    pdf = build_unicode_site_visit_pdf_bytes({})
    pages, text = _extract_pdf(pdf)
    assert pages == 1
    assert "Not recorded" in text


# ---------------------------------------------------------------------------
# 19–26: Privacy, OTP redaction, credential scrubbing & empty handling
# ---------------------------------------------------------------------------
def test_19_empty_transcript_rejected():
    with pytest.raises(ValueError):
        build_conversation_pdf_bytes(entries=[])


def test_20_whitespace_only_transcript_rejected():
    with pytest.raises(ValueError):
        build_conversation_pdf_bytes(entries=[{"role": "user", "text": "   \n\t  "}])


def test_21_english_otp_redacted():
    cleaned = sanitize_pdf_text("Your OTP is 482913 and verification code: 918273.")
    assert "482913" not in cleaned
    assert "918273" not in cleaned
    assert "[REDACTED]" in cleaned


def test_22_hindi_otp_redacted():
    cleaned = sanitize_pdf_text("आपका ओटीपी 739104 है और सत्यापन कोड: 554433 है।")
    assert "739104" not in cleaned
    assert "554433" not in cleaned
    assert "[REDACTED]" in cleaned


def test_23_reverse_otp_phrase_redacted():
    cleaned = sanitize_pdf_text("654321 is your OTP for site visit confirmation.")
    assert "654321" not in cleaned
    assert "[REDACTED]" in cleaned


def test_24_jwt_and_bearer_redacted():
    fake_jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyMSJ9.signaturepart123"
    cleaned = sanitize_pdf_text(f"Auth: Bearer {fake_jwt}")
    assert "eyJhbGci" not in cleaned
    assert "[REDACTED]" in cleaned


def test_25_credentials_and_diag_tags_redacted():
    cleaned = sanitize_pdf_text("[BookingDiag step=otp] password=MySecretValue api_key=sk_test_123")
    assert "MySecretValue" not in cleaned
    assert "sk_test_123" not in cleaned
    assert "BookingDiag" not in cleaned


def test_26_safe_filename_part_strips_traversal():
    assert ".." not in safe_filename_part("../../etc/passwd")
    assert "/" not in safe_filename_part("a/b/c")
    assert safe_filename_part("", "fallback") == "fallback"


# ---------------------------------------------------------------------------
# 27–32: Authenticated API endpoints, ownership & authorization
# ---------------------------------------------------------------------------
def test_27_conversation_pdf_endpoint_requires_auth():
    client = TestClient(app)
    resp = client.post("/api/v1/customer/pdf/conversation", json={"entries": [{"role": "user", "text": "Hello"}]})
    assert resp.status_code in (401, 403)


def test_28_site_visit_pdf_endpoint_requires_auth():
    client = TestClient(app)
    resp = client.post("/api/v1/customer/pdf/site-visit", json={"visiting_id": "VIS-1"})
    assert resp.status_code in (401, 403)


def test_29_appointment_pdf_endpoint_requires_auth():
    client = TestClient(app)
    resp = client.get("/api/v1/customer/appointments/nonexistent/pdf")
    assert resp.status_code in (401, 403)


def test_30_conversation_pdf_endpoint_authenticated_unicode_and_otp_redaction():
    cust = _make_customer("pdf.owner@example.com", "Kavita Mehta")
    app.dependency_overrides[get_verified_platform_customer] = lambda: cust
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/v1/customer/pdf/conversation",
            json={
                "session_id": "sess-api-30",
                "entries": [
                    {"role": "user", "text": "मुझे पुणे में 2BHK फ्लैट चाहिए। Budget ₹95 Lakh."},
                    {"role": "assistant", "text": "Your OTP is 887766. Do not share it."},
                ],
            },
        )
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/pdf"
        assert "conversation-sess-api-30.pdf" in resp.headers["content-disposition"]
        assert resp.headers.get("x-content-type-options") == "nosniff"
        _, text = _extract_pdf(resp.content)
        assert contains_devanagari(text)
        assert "₹" in text
        assert "887766" not in text
    finally:
        app.dependency_overrides.clear()


def test_31_conversation_pdf_endpoint_rejects_empty_transcript():
    cust = _make_customer("pdf.empty@example.com")
    app.dependency_overrides[get_verified_platform_customer] = lambda: cust
    try:
        client = TestClient(app)
        resp = client.post("/api/v1/customer/pdf/conversation", json={"entries": []})
        assert resp.status_code == 400
    finally:
        app.dependency_overrides.clear()


@pytest.fixture()
def db_session():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.db.base import Base
    import app.models  # noqa: F401

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    sess = TestingSession()
    try:
        yield sess
    finally:
        sess.close()
        engine.dispose()


def test_32_cross_customer_appointment_pdf_blocked_403(db_session):
    owner = _make_customer("owner@example.com", "Owner One")
    other = _make_customer("other@example.com", "Other Two")
    db_session.add_all([owner, other])
    db_session.commit()
    appt = _make_appointment(owner.id, "VIS-OWN-032")
    db_session.add(appt)
    db_session.commit()

    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_verified_platform_customer] = lambda: other
    try:
        client = TestClient(app)
        # GET by ID must be 403
        r1 = client.get(f"/api/v1/customer/appointments/{appt.id}/pdf")
        assert r1.status_code == 403
        # POST site-visit referencing owner's visiting_id must also be 403
        r2 = client.post("/api/v1/customer/pdf/site-visit", json={"visiting_id": "VIS-OWN-032"})
        assert r2.status_code == 403
        # Missing appointment must be 404
        r3 = client.get("/api/v1/customer/appointments/does-not-exist-id/pdf")
        assert r3.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_33_owner_can_download_own_appointment_pdf(db_session):
    owner = _make_customer("realowner@example.com", "Real Owner")
    db_session.add(owner)
    db_session.commit()
    appt = _make_appointment(owner.id, "VIS-MINE-033", property_name="सूर्या हाइट्स", city="पुणे")
    db_session.add(appt)
    db_session.commit()

    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_verified_platform_customer] = lambda: owner
    try:
        client = TestClient(app)
        resp = client.get(f"/api/v1/customer/appointments/{appt.id}/pdf")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/pdf"
        _, text = _extract_pdf(resp.content)
        assert "VIS-MINE-033" in text
        assert contains_devanagari(text)
    finally:
        app.dependency_overrides.clear()


def test_34_fabricated_site_visit_pdf_blocked(db_session):
    """Ensure client-supplied unpersisted bookings cannot generate a confirmed Visitor Pass."""
    cust = _make_customer("fabricator@example.com", "No Booking User")
    db_session.add(cust)
    db_session.commit()

    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_verified_platform_customer] = lambda: cust
    try:
        client = TestClient(app)
        # Missing both id and visiting_id -> 400
        r_missing = client.post("/api/v1/customer/pdf/site-visit", json={"property_name": "Fake Tower", "booking_status": "confirmed"})
        assert r_missing.status_code == 400
        # Malformed UUID -> 400
        r_bad_uuid = client.post("/api/v1/customer/pdf/site-visit", json={"id": "not-a-valid-uuid", "booking_status": "confirmed"})
        assert r_bad_uuid.status_code == 400
        # Unmatched visiting_id -> 404 (never fabricate)
        r_unmatched = client.post("/api/v1/customer/pdf/site-visit", json={"visiting_id": "VIS-DOES-NOT-EXIST", "booking_status": "confirmed"})
        assert r_unmatched.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_35_html_escaping_and_entry_limits():
    """Verify HTML tags/external URLs are escaped and oversized payloads are rejected."""
    pdf = build_conversation_pdf_bytes(
        entries=[
            {"role": "user", "text": '<script>alert("xss")</script> <img src="https://evil.invalid/p.png">'},
        ],
        session_id="conv-xss-35",
    )
    pages, text = _extract_pdf(pdf)
    assert pages == 1
    assert "<script>" in text  # rendered literally as escaped text, not executed

    with pytest.raises(ValueError, match="maximum allowed entries"):
        build_conversation_pdf_bytes(entries=[{"role": "user", "text": "x"}] * 501)

    with pytest.raises(ValueError, match="maximum length"):
        build_conversation_pdf_bytes(entries=[{"role": "user", "text": "a" * 16_001}])
