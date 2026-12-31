"""Regression tests for customer-reported V4 post-99.50 bugs."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.services.voice.voice_quality import VoiceQualityManager

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "utterance",
    [
        "मुझे चेन्नई में दो बेडरूम का फ्लैट चाहिए।",
        "नमस्ते",
        "पुणे में विला दिखाइए",
        "कमर्शियल प्रॉपर्टी बताओ",
        "दोबारा बोलिए",
        "चेन्नई में 3 बीएचके",
    ],
)
def test_hindi_devanagari_utterances_not_flagged_unclear(utterance: str):
    mgr = VoiceQualityManager()
    decision = mgr.evaluate_user_utterance(utterance)
    assert decision.action == "accept", f"Hindi utterance falsely rejected: {utterance!r} -> {decision}"
    assert decision.warning_message is None


@pytest.mark.parametrize("noise", ["", "   ", "...", "[inaudible]", "umm", "uhh hmm"])
def test_genuine_noise_still_triggers_unclear_warning(noise: str):
    mgr = VoiceQualityManager()
    decision = mgr.evaluate_user_utterance(noise)
    assert decision.action == "warn_unclear"
    assert decision.warning_message is not None


def test_orchestrator_english_only_guides_hindi_switch():
    src = (REPO_ROOT / "backend" / "app" / "services" / "voice" / "orchestrator.py").read_text(encoding="utf-8")
    assert "select Hindi from the language selector" in src
    assert "do NOT say you can only speak English" in src


def test_customer_page_cleanup_logout_mute_and_language_guards():
    src = (REPO_ROOT / "frontend" / "src" / "app" / "customer" / "page.tsx").read_text(encoding="utf-8")
    # Never logout on generic WS 1008 errors
    assert 'if (err.includes("1008")' not in src
    assert "isGenuineTokenFailure" in src
    # Full cleanup on stop, pagehide, and beforeunload
    assert 'window.addEventListener("pagehide", cleanupActiveVoice)' in src
    assert 'window.addEventListener("beforeunload", cleanupActiveVoice)' in src
    # Warning speech guarded by active/unmuted state
    assert "voiceClientRef.current.getIsMuted()" in src
    assert "allowLanguageSwitch: false" in src


def test_voice_client_suppresses_warnings_when_muted_or_stopped():
    src = (REPO_ROOT / "frontend" / "src" / "lib" / "voice-client.ts").read_text(encoding="utf-8")
    assert "if (this.manualStop || this.isMuted || !this.isConnected)" in src
    assert "window.speechSynthesis.cancel()" in src
