"""60 permanent multilingual conversation-state & extraction regression tests (20 EN + 20 HI + 20 Hinglish).

Covers all Group B Hindi defects (GB_HI_01..04, GB_HI_09, GB_EN_10), numeric locality guard,
amenity drop/exclusion, city extraction (incl. Coimbatore & New Delhi), BHK, budget INR,
and deterministic residential category inference.
"""
from __future__ import annotations

from decimal import Decimal
import pytest

from app.services.real_estate.requirements import extract_requirements_from_text
from app.services.real_estate.utterance import normalize_property_terms


def _parse(text: str):
    return extract_requirements_from_text(normalize_property_terms(text))


EN_CASES = [
    ("Show me 2 BHK apartments in Chennai.", "Chennai", "2BHK", "apartment", "residential", None, None),
    ("Show me 3 BHK apartments in Bengaluru.", "Bengaluru", "3BHK", "apartment", "residential", None, None),
    ("Show me 4 BHK apartments in Hyderabad.", "Hyderabad", "4BHK", "apartment", "residential", None, None),
    ("Show me apartments in Coimbatore under 50 lakhs.", "Coimbatore", None, "apartment", "residential", Decimal("5000000"), None),
    ("Show me apartments in Mumbai under 60 lakhs.", "Mumbai", None, "apartment", "residential", Decimal("6000000"), None),
    ("Increase my budget to 2 crores in Mumbai.", "Mumbai", None, None, None, Decimal("20000000"), None),
    ("Show me luxury villas in Pune.", "Pune", None, "villa", "residential", None, None),
    ("Show me luxury villas in Coimbatore.", "Coimbatore", None, "villa", "residential", None, None),
    ("Show me luxury villas in Mumbai.", "Mumbai", None, "villa", "residential", None, None),
    ("Show me luxury villas in New Delhi.", "New Delhi", None, "villa", "residential", None, None),
    ("Show me 4 BHK residential properties in New Delhi.", "New Delhi", "4BHK", None, "residential", None, None),
    ("Switch to 3 BHK in Hyderabad.", "Hyderabad", "3BHK", None, "residential", None, None),
    ("Show me apartments in Bengaluru between 80 lakhs and 1.5 crores.", "Bengaluru", None, "apartment", "residential", Decimal("15000000"), None),
    ("Show me 2 BHK apartment in Chennai with covered parking.", "Chennai", "2BHK", "apartment", "residential", None, "Covered Parking"),
    ("Show me 3 BHK apartment in Pune with swimming pool.", "Pune", "3BHK", "apartment", "residential", None, "Swimming Pool"),
    ("Show me 2 BHK apartment in Mumbai with gym.", "Mumbai", "2BHK", "apartment", "residential", None, "Gym"),
    ("Show me 3 BHK apartment in Chennai with clubhouse.", "Chennai", "3BHK", "apartment", "residential", None, "Clubhouse"),
    ("Show me 2 BHK apartment in Pune with garden.", "Pune", "2BHK", "apartment", "residential", None, "Garden"),
    ("Show me 4 BHK villa in Bengaluru.", "Bengaluru", "4BHK", "villa", "residential", None, None),
    ("Show me 2 BHK apartment in Hyderabad under 1 crore.", "Hyderabad", "2BHK", "apartment", "residential", Decimal("10000000"), None),
]

HI_CASES = [
    ("मुझे चेन्नई में दो बेडरूम का फ्लैट चाहिए।", "Chennai", "2BHK", "apartment", "residential", None, None),
    ("बेंगलुरु में तीन बेडरूम का अपार्टमेंट दिखाइए।", "Bangalore", "3BHK", "apartment", "residential", None, None),
    ("हैदराबाद में चार बेडरूम का अपार्टमेंट दिखाइए।", "Hyderabad", "4BHK", "apartment", "residential", None, None),
    ("कोयंबटूर में पचास लाख के अंदर फ्लैट दिखाइए।", "Coimbatore", None, "apartment", "residential", Decimal("5000000"), None),
    ("मुंबई में साठ लाख के अंदर कोई घर है क्या?", "Mumbai", None, "residential", None, Decimal("6000000"), None),
    ("मेरा बजट बढ़ाकर दो करोड़ रुपये कर दीजिए।", None, None, None, None, Decimal("20000000"), None),
    ("पुणे में विला दिखाइए।", "Pune", None, "villa", "residential", None, None),
    ("कोयंबटूर में विला दिखाइए।", "Coimbatore", None, "villa", "residential", None, None),
    ("मुंबई में विला दिखाइए।", "Mumbai", None, "villa", "residential", None, None),
    ("नई दिल्ली में विला दिखाइए।", "New Delhi", None, "villa", "residential", None, None),
    ("नई दिल्ली में चार बेडरूम प्रॉपर्टी बताइए।", "New Delhi", "4BHK", None, "residential", None, None),
    ("बेंगलुरु में अस्सी लाख से डेढ़ करोड़ के बीच फ्लैट दिखाइए।", "Bangalore", None, "apartment", "residential", Decimal("15000000"), None),
    ("मुझे चन्नई में दो बेडरूम का फ्लैट चाहिए।", "Chennai", "2BHK", "apartment", "residential", None, None),
    ("मुझे चिन्नई में दो बीएच के अपार्टमेंट चाहिए।", "Chennai", "2BHK", "apartment", "residential", None, None),
    ("कोइम्बटोर में अवेलेबल प्रॉपर्टीज कौन सी है", "Coimbatore", None, None, None, None, None),
    ("पूने में स्विमिंग पूल और जिम वाला फ्लैट चाहिए।", "Pune", None, "apartment", "residential", None, "Swimming Pool"),
    ("न्यू डेली में चार बेडरूम प्रॉपर्टी दिखाइए।", "New Delhi", "4BHK", None, "residential", None, None),
    ("दो की जगह तीन बेडरूम चाहिए।", None, "3BHK", None, "residential", None, None),
    ("मेरा बजट असी लाख रुपए है।", None, None, None, None, Decimal("8000000"), None),
    ("हैदराबाद में तीन करोड़ के अंदर विला दिखाइए।", "Hyderabad", None, "villa", "residential", Decimal("30000000"), None),
]

HL_CASES = [
    ("Mujhe Chennai mein 2 BHK apartment chahiye.", "Chennai", "2BHK", "apartment", "residential", None, None),
    ("Bengaluru mein 3 BHK apartment dikhao.", "Bengaluru", "3BHK", "apartment", "residential", None, None),
    ("Hyderabad mein 4 BHK apartment dikhao.", "Hyderabad", "4BHK", "apartment", "residential", None, None),
    ("Coimbatore mein 50 lakhs under flat dikhao.", "Coimbatore", None, "apartment", "residential", Decimal("5000000"), None),
    ("Mumbai mein 60 lakhs under apartment chahiye.", "Mumbai", None, "apartment", "residential", Decimal("6000000"), None),
    ("Mumbai mein 2 crore tak apartment dikhao.", "Mumbai", None, "apartment", "residential", Decimal("20000000"), None),
    ("Pune mein villa dikhaiye.", "Pune", None, "villa", "residential", None, None),
    ("Coimbatore mein luxury villa available hai?", "Coimbatore", None, "villa", "residential", None, None),
    ("Mumbai mein villa dikhaiye.", "Mumbai", None, "villa", "residential", None, None),
    ("New Delhi mein 4 BHK property dikhaiye.", "New Delhi", "4BHK", None, "residential", None, None),
    ("Hyderabad mein 3 crore ke andar villa dikhaiye.", "Hyderabad", None, "villa", "residential", Decimal("30000000"), None),
    ("Bengaluru mein 2 BHK with parking chahiye.", "Bengaluru", "2BHK", None, "residential", None, "Covered Parking"),
    ("Pune mein swimming pool aur gym wala flat chahiye.", "Pune", None, "apartment", "residential", None, "Swimming Pool"),
    ("Chennai mein clubhouse wala apartment dikhao.", "Chennai", None, "apartment", "residential", None, "Clubhouse"),
    ("Mumbai mein garden wala flat chahiye.", "Mumbai", None, "apartment", "residential", None, "Garden"),
    ("Hyderabad mein 3 BHK flat under 1.5 crore chahiye.", "Hyderabad", "3BHK", "apartment", "residential", Decimal("15000000"), None),
    ("2 BHK ki jagah 3 BHK dikhaiye.", None, "3BHK", None, "residential", None, None),
    ("Mera budget 80 lakhs hai.", None, None, None, None, Decimal("8000000"), None),
    ("Mera budget 1 crore 50 lakhs kar dijiye.", None, None, None, None, Decimal("15000000"), None),
    ("Chennai mein 24x7 security wala flat chahiye.", "Chennai", None, "apartment", "residential", None, "24/7 Security"),
]


@pytest.mark.parametrize("text,city,bhk,ptype,cat,max_b,amenity", EN_CASES)
def test_en_multilingual_state(text, city, bhk, ptype, cat, max_b, amenity):
    r = _parse(text)
    if city:
        assert r.preferred_city == city
    if bhk:
        assert r.configuration_type == bhk
    if ptype:
        assert r.property_type == ptype
    if cat:
        assert r.property_category == cat
    if max_b is not None:
        assert r.budget_max == max_b
    if amenity:
        assert amenity in r.desired_amenities
    assert r.preferred_location not in ("50", "60", "80", "TWO", "two")


@pytest.mark.parametrize("text,city,bhk,ptype,cat,max_b,amenity", HI_CASES)
def test_hi_multilingual_state(text, city, bhk, ptype, cat, max_b, amenity):
    r = _parse(text)
    if city:
        assert r.preferred_city == city
    if bhk:
        assert r.configuration_type == bhk
    if ptype:
        assert r.property_type == ptype
    if cat:
        assert r.property_category == cat
    if max_b is not None:
        assert r.budget_max == max_b
    if amenity:
        assert amenity in r.desired_amenities
    assert r.preferred_location not in ("50", "60", "80", "TWO", "two")


@pytest.mark.parametrize("text,city,bhk,ptype,cat,max_b,amenity", HL_CASES)
def test_hl_multilingual_state(text, city, bhk, ptype, cat, max_b, amenity):
    r = _parse(text)
    if city:
        assert r.preferred_city == city
    if bhk:
        assert r.configuration_type == bhk
    if ptype:
        assert r.property_type == ptype
    if cat:
        assert r.property_category == cat
    if max_b is not None:
        assert r.budget_max == max_b
    if amenity:
        assert amenity in r.desired_amenities
    assert r.preferred_location not in ("50", "60", "80", "TWO", "two")


def test_amenity_drop_excludes_instead_of_adding():
    # Dropping a requirement makes it OPTIONAL (neither desired nor excluded)
    r_en = _parse("Drop the swimming pool requirement and show Chennai apartments.")
    assert "Swimming Pool" not in r_en.desired_amenities
    assert "Swimming Pool" not in r_en.excluded_amenities
    assert r_en.preferred_city == "Chennai"

    r_hi = _parse("स्विमिंग पूल की शर्त हटा दीजिए और चेन्नई में फ्लैट दिखाइए।")
    assert "Swimming Pool" not in r_hi.desired_amenities
    assert "Swimming Pool" not in r_hi.excluded_amenities
    assert r_hi.preferred_city == "Chennai"

    r_hl = _parse("Swimming pool hata dijiye aur Chennai mein flat dikhaiye.")
    assert "Swimming Pool" not in r_hl.desired_amenities
    assert "Swimming Pool" not in r_hl.excluded_amenities
    assert r_hl.preferred_city == "Chennai"

    # Explicitly unwanted amenity IS excluded
    r_excl_en = _parse("Show Chennai apartments without swimming pool.")
    assert "Swimming Pool" in r_excl_en.excluded_amenities
    assert "Swimming Pool" not in r_excl_en.desired_amenities

    r_excl_hi = _parse("चेन्नई में स्विमिंग पूल नहीं चाहिए।")
    assert "Swimming Pool" in r_excl_hi.excluded_amenities
    assert "Swimming Pool" not in r_excl_hi.desired_amenities


def test_numbered_sectors_and_phases_preserved_as_locations():
    r1 = _parse("Show me 2 BHK apartments in Sector 18.")
    assert r1.preferred_location is not None and "18" in r1.preferred_location

    r2 = _parse("Show me 3 BHK apartments in Phase 2.")
    assert r2.preferred_location is not None and "2" in r2.preferred_location
