"""Centralized language registry for Brainmagic Real Estate Agentic Voice AI (V4-H01).

Supported application locales initially:
- English: en-IN (default)
- Hindi:   hi-IN

Maps application locale identifiers separately to provider-supported locale and
voice identifiers so future languages can be registered without restructuring.
"""
from dataclasses import dataclass
from typing import Dict, Optional


DEFAULT_LANGUAGE = "en-IN"


@dataclass(frozen=True)
class LanguageConfig:
    locale: str
    display_name: str
    native_label: str
    provider_locale: str
    default_voice_id: str
    alternate_voice_id: str
    start_button_label: str
    spotlight_intro: str
    assistant_greeting: str


LANGUAGE_REGISTRY: Dict[str, LanguageConfig] = {
    "en-IN": LanguageConfig(
        locale="en-IN",
        display_name="English",
        native_label="English",
        provider_locale="en-US",
        default_voice_id="matthew",
        alternate_voice_id="tiffany",
        start_button_label="Start Conversation",
        spotlight_intro=(
            "Welcome to Brainmagic! I'm your property assistant. "
            "Let's explore properties that match your preferences. "
            "When you find one you like, I can help you schedule a site visit. "
            "Select Start Conversation to begin."
        ),
        assistant_greeting="How can I help you today?",
    ),
    "hi-IN": LanguageConfig(
        locale="hi-IN",
        display_name="Hindi",
        native_label="हिंदी",
        provider_locale="hi-IN",
        default_voice_id="kiara",
        alternate_voice_id="arjun",
        start_button_label="बातचीत शुरू करें",
        spotlight_intro=(
            "ब्रेनमैजिक में आपका स्वागत है! मैं आपका प्रॉपर्टी असिस्टेंट हूँ। "
            "आइए, आपकी पसंद और ज़रूरतों के अनुसार प्रॉपर्टी खोजते हैं। "
            "जब आपको कोई प्रॉपर्टी पसंद आए, तो मैं आपकी साइट विज़िट बुक करने में मदद कर सकता हूँ। "
            "शुरू करने के लिए बातचीत शुरू करें बटन चुनें।"
        ),
        assistant_greeting="बताइए, आज मैं आपकी कैसे मदद कर सकता हूँ?",
    ),
}

_LANGUAGE_ALIASES: Dict[str, str] = {
    "en": "en-IN",
    "en-in": "en-IN",
    "en-us": "en-IN",
    "english": "en-IN",
    "hi": "hi-IN",
    "hi-in": "hi-IN",
    "hindi": "hi-IN",
    "hinglish": "hi-IN",
}


def resolve_language_config(language: Optional[str], strict: bool = False) -> LanguageConfig:
    """Resolve an application locale string to a supported LanguageConfig.

    When strict=False (default), unsupported values safely fall back to en-IN.
    When strict=True, unsupported non-empty values raise ValueError.
    """
    raw = str(language or "").strip().lower()
    if not raw:
        return LANGUAGE_REGISTRY[DEFAULT_LANGUAGE]
    canonical = _LANGUAGE_ALIASES.get(raw)
    if canonical and canonical in LANGUAGE_REGISTRY:
        return LANGUAGE_REGISTRY[canonical]
    if strict:
        raise ValueError(f"Unsupported language locale: {language!r}. Supported: {list(LANGUAGE_REGISTRY.keys())}")
    return LANGUAGE_REGISTRY[DEFAULT_LANGUAGE]


def is_supported_language(language: Optional[str]) -> bool:
    raw = str(language or "").strip().lower()
    return raw in _LANGUAGE_ALIASES


def get_supported_languages() -> list[dict[str, str]]:
    return [
        {
            "locale": cfg.locale,
            "display_name": cfg.display_name,
            "native_label": cfg.native_label,
            "start_button_label": cfg.start_button_label,
        }
        for cfg in LANGUAGE_REGISTRY.values()
    ]
