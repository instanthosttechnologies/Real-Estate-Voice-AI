"""Focused automated verification suite for Phase V4-H01 Language Architecture & Hindi Foundation."""
import pytest

from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.real_estate.utterance import (
    detect_explicit_language_switch,
    extract_property_ordinal,
    normalize_property_terms,
)
from app.services.voice.languages import (
    DEFAULT_LANGUAGE,
    LANGUAGE_REGISTRY,
    get_supported_languages,
    is_supported_language,
    resolve_language_config,
)
from app.services.voice.mock_driver import MockVoiceDriver
from app.services.voice.orchestrator import VoiceSessionOrchestrator


def test_v4_h01_default_language_is_english():
    assert DEFAULT_LANGUAGE == "en-IN"
    cfg = resolve_language_config(None)
    assert cfg.locale == "en-IN"
    assert cfg.provider_locale == "en-US"
    assert cfg.default_voice_id == "matthew"
    assert cfg.start_button_label == "Start Conversation"


def test_v4_h01_hindi_language_selection_and_supported_list():
    cfg = resolve_language_config("hi-IN")
    assert cfg.locale == "hi-IN"
    assert cfg.native_label == "हिंदी"
    assert cfg.provider_locale == "hi-IN"
    assert cfg.default_voice_id == "kiara"
    assert cfg.alternate_voice_id == "arjun"
    assert cfg.start_button_label == "बातचीत शुरू करें"

    supported = get_supported_languages()
    locales = [s["locale"] for s in supported]
    assert locales == ["en-IN", "hi-IN"]
    assert is_supported_language("en-IN") is True
    assert is_supported_language("hi-IN") is True
    assert is_supported_language("hinglish") is True
    assert is_supported_language("fr-FR") is False


def test_v4_h01_unsupported_language_fallback_and_strict_rejection():
    fallback = resolve_language_config("fr-FR")
    assert fallback.locale == "en-IN"
    with pytest.raises(ValueError):
        resolve_language_config("fr-FR", strict=True)


def test_v4_h01_spotlight_introductions_and_greetings():
    en_cfg = LANGUAGE_REGISTRY["en-IN"]
    hi_cfg = LANGUAGE_REGISTRY["hi-IN"]

    assert en_cfg.spotlight_intro == (
        "Welcome to Brainmagic! I'm your property assistant. "
        "Let's explore properties that match your preferences. "
        "When you find one you like, I can help you schedule a site visit. "
        "Select Start Conversation to begin."
    )
    assert "compare options" not in en_cfg.spotlight_intro.lower()
    assert en_cfg.assistant_greeting == "How can I help you today?"

    assert hi_cfg.spotlight_intro == (
        "ब्रेनमैजिक में आपका स्वागत है! मैं आपका प्रॉपर्टी असिस्टेंट हूँ। "
        "आइए, आपकी पसंद और ज़रूरतों के अनुसार प्रॉपर्टी खोजते हैं। "
        "जब आपको कोई प्रॉपर्टी पसंद आए, तो मैं आपकी साइट विज़िट बुक करने में मदद कर सकता हूँ। "
        "शुरू करने के लिए बातचीत शुरू करें बटन चुनें।"
    )
    assert hi_cfg.assistant_greeting == "बताइए, आज मैं आपकी कैसे मदद कर सकता हूँ?"


def test_v4_h01_hindi_romanized_and_hinglish_query_normalization():
    # Devanagari Chennai 3 BHK flat
    q1 = normalize_property_terms("चेन्नई में तीन बीएचके फ्लैट दिखाइए।")
    assert "chennai" in q1
    assert "three" in q1
    assert "bhk" in q1
    assert "apartment" in q1

    # Devanagari Bangalore villa
    q2 = normalize_property_terms("मुझे बैंगलोर में विला चाहिए।")
    assert "bangalore" in q2
    assert "villa" in q2

    # Hindi budget normalization (crore & lakh)
    q3 = normalize_property_terms("एक करोड़ के अंदर प्रॉपर्टी दिखाइए।")
    assert "one" in q3 and "crore" in q3 and "under" in q3

    q4 = normalize_property_terms("पचास लाख से अस्सी लाख के बीच फ्लैट चाहिए।")
    assert "50" in q4 and "80" in q4 and "lakh" in q4 and "apartment" in q4

    # Romanized Hindi / Hinglish with amenity
    q5 = normalize_property_terms("Mujhe Chennai mein swimming pool wala apartment chahiye.")
    assert "chennai" in q5 and "swimming pool" in q5 and "apartment" in q5

    # Hindi ordinal resolution
    assert extract_property_ordinal("दूसरी प्रॉपर्टी दिखाइए") == 2
    assert extract_property_ordinal("dusri option") == 2
    assert extract_property_ordinal("तीसरा विला") == 3


def test_v4_h01_explicit_language_switch_and_canonical_property_lookup():
    assert detect_explicit_language_switch("Hindi mein baat kariye") == "hi-IN"
    assert detect_explicit_language_switch("Speak in Hindi please") == "hi-IN"
    assert detect_explicit_language_switch("हिंदी में जवाब दीजिए") == "hi-IN"
    assert detect_explicit_language_switch("Speak in English") == "en-US"

    # Canonical dataset records remain intact (no duplicated Hindi dataset)
    svc = DemoDatasetService.get_instance()
    chn = svc.search_properties(city="Chennai", property_type="Villa", limit=5)
    assert len(chn) >= 1
    assert all(p.get("city", "").lower() == "chennai" for p in chn)
    assert all(p.get("project_id") and p.get("project_name") for p in chn)


@pytest.mark.asyncio
async def test_v4_h01_language_persistence_and_interruption_continuity():
    driver = MockVoiceDriver()
    orch = VoiceSessionOrchestrator(
        session_id="v4_h01_hi_sess",
        driver=driver,
        db=None,
        language="hi-IN",
        voice_id="kiara",
        english_only=False,
    )
    assert orch.language == "hi-IN"
    assert orch.voice_id == "kiara"

    # Preserve Hindi language state and search context across interruption
    orch.session_state.requirements.preferred_city = "Chennai"
    orch.session_state.requirements.property_type = "Apartment"
    await orch.handle_interruption()
    assert orch.language == "hi-IN"
    assert orch.voice_id == "kiara"
    assert orch.session_state.requirements.preferred_city == "Chennai"
    assert orch.session_state.requirements.property_type == "Apartment"
