"""Permanent regression tests for V4 live smoke defect fixes (E02, H02, no-match, cleanup)."""
from __future__ import annotations

import shutil
import sqlite3
import tempfile
from pathlib import Path

from app.services.real_estate.utterance import normalize_property_terms
from app.services.voice.orchestrator import VoiceSessionOrchestrator


def test_hindi_stt_variants_chennai_and_assi_normalized():
    """Real Nova Sonic STT variants must normalize identically to standard spelling."""
    norm_h02 = normalize_property_terms("मुझे चन्नई में दो बेडरूम का फ्लैट चाहिए।")
    assert "chennai" in norm_h02
    assert "two" in norm_h02
    assert "bedroom" in norm_h02
    assert "apartment" in norm_h02

    norm_h03 = normalize_property_terms("मेरा बजट असी लाख रुपए है।")
    assert "80" in norm_h03
    assert "lakh" in norm_h03
    assert "rupees" in norm_h03


def test_recommendation_summary_english_no_match_with_budget_and_min_price():
    msg = VoiceSessionOrchestrator._recommendation_summary(
        properties=[],
        arguments={"city": "Chennai", "property_type": "apartment", "max_budget": 8000000},
        language="en-IN",
        min_eligible_price_inr=11200000,
    )
    assert "Chennai" in msg
    assert "apartment" in msg
    assert "budget" in msg
    assert "₹1.12 crore" in msg


def test_recommendation_summary_hindi_no_match_with_budget_and_min_price():
    msg = VoiceSessionOrchestrator._recommendation_summary(
        properties=[],
        arguments={"city": "चेन्नई", "property_type": "apartment", "max_budget": 8000000},
        language="hi-IN",
        min_eligible_price_inr=11200000,
    )
    assert "चेन्नई" in msg
    assert "बजट" in msg
    assert "₹1.12 करोड़" in msg


def test_recommendation_summary_hindi_no_match_without_budget():
    msg = VoiceSessionOrchestrator._recommendation_summary(
        properties=[],
        arguments={"city": "चेन्नई"},
        language="hi-IN",
    )
    assert "चेन्नई" in msg
    assert "प्रकाशित प्रॉपर्टी" in msg


def test_category_inference_instruction_present_in_orchestrator_source():
    src = (
        Path(__file__).resolve().parents[1] / "app" / "services" / "voice" / "orchestrator.py"
    ).read_text(encoding="utf-8")
    assert "Category Inference (CRITICAL):" in src
    assert "फ्लैट" in src
    assert "NEVER ask whether they want residential, commercial, or industrial" in src
    # Verify the SEPARATE Hindi preamble ALSO contains the deterministic residential rule
    assert "श्रेणी अनुमान (CRITICAL" in src
    assert "तुरंत 'search_properties' कॉल करें" in src
    assert "अज्ञात मूल्य नियम:" in src


def test_sqlite_temp_cleanup_succeeds_without_ignoring_errors():
    tmp = Path(tempfile.mkdtemp(prefix="bm_v4_cleanup_test_"))
    db_path = tmp / "disposable.sqlite3"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()
    # Must delete cleanly WITHOUT ignore_cleanup_errors=True
    shutil.rmtree(tmp)
    assert not tmp.exists()


def test_deterministic_residential_category_and_hindi_stt_fixes():
    from decimal import Decimal
    from app.services.real_estate.requirements import extract_requirements_from_text

    # 1. Hindi standard Chennai + flat -> residential, no bogus preferred_location='TWO'
    r1 = extract_requirements_from_text(normalize_property_terms("मुझे चेन्नई में दो बेडरूम का फ्लैट चाहिए।"))
    assert r1.preferred_city == "Chennai"
    assert r1.preferred_location is None
    assert r1.configuration_type == "2BHK"
    assert r1.property_type == "apartment"
    assert r1.property_category == "residential"

    # 2. Hinglish STT variant चिन्नई + बीएच के -> Chennai + 2BHK + residential
    r2 = extract_requirements_from_text(normalize_property_terms("मुझे चिन्नई में दो बीएच के अपार्टमेंट चाहिए।"))
    assert r2.preferred_city == "Chennai"
    assert r2.configuration_type == "2BHK"
    assert r2.property_type == "apartment"
    assert r2.property_category == "residential"

    # 3. English & Hinglish -> residential inferred deterministically
    r3 = extract_requirements_from_text(normalize_property_terms("I am looking for a two-bedroom apartment in Chennai."))
    assert r3.property_category == "residential"
    r4 = extract_requirements_from_text(normalize_property_terms("Mujhe Chennai mein 2 BHK apartment chahiye."))
    assert r4.property_category == "residential"

    # 4. Hindi numeric INR conversion
    b1 = extract_requirements_from_text(normalize_property_terms("मेरा बजट असी लाख रुपए है।"))
    assert b1.budget_max == Decimal("8000000")
    b2 = extract_requirements_from_text(normalize_property_terms("मेरा बजट बढ़ाकर डेढ़ करोड़ रुपये कर दीजिए।"))
    assert b2.budget_max == Decimal("15000000.0")

    # 5. Batch 3 observed Hinglish STT city variants
    assert "coimbatore" in normalize_property_terms("कोइम्बटोर में अवेलेबल प्रॉपर्टीज कौन सी है")
    assert "pune" in normalize_property_terms("पूने में स्विमिंग पूल और जिम वाला फ्लैट चाहिए।")
    assert "new delhi" in normalize_property_terms("न्यू डेली में चार बीएचके रेजिडेंशल प्रॉपर्टी दिखाइए")
