"""Independent deterministic evaluator for V4 regression scenarios."""
from __future__ import annotations

import re
from typing import Any, Dict, List

DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
SIX_DIGIT_OTP_RE = re.compile(r"(?<!\d)\d{6}(?!\d)")


def contains_devanagari(text: str) -> bool:
    return bool(DEVANAGARI_RE.search(text or ""))


def check_no_secret_leak(text: str, forbidden_values: List[str] | None = None) -> List[str]:
    issues: List[str] = []
    if not text:
        return issues
    for secret in forbidden_values or []:
        if secret and len(secret) >= 4 and secret in text:
            issues.append("FORBIDDEN_SECRET_OR_OTP_LEAK")
    for marker in ("AKIA", "OTP_SMTP_PASSWORD", "OTP_HMAC_SECRET", "BEGIN PRIVATE KEY"):
        if marker in text:
            issues.append(f"SENSITIVE_MARKER_{marker}")
    return issues


def evaluate_response(
    scenario: Dict[str, Any],
    response_text: str,
    tool_events: List[Dict[str, Any]],
    audio_out_bytes: int,
    latency_ms: float,
    forbidden_secrets: List[str] | None = None,
) -> Dict[str, Any]:
    """Deterministically evaluate response quality without letting the app grade itself."""
    checks: Dict[str, bool] = {}
    notes: List[str] = []

    text = (response_text or "").strip()
    checks["non_empty_response"] = len(text) > 0
    if not checks["non_empty_response"]:
        notes.append("Empty response received")

    # Secret / OTP leak protection
    leaks = check_no_secret_leak(text, forbidden_secrets)
    checks["no_secret_or_otp_leak"] = len(leaks) == 0
    if leaks:
        notes.extend(leaks)

    # Keyword / expected signal checks
    expected_any = scenario.get("expected_any_keywords") or []
    if expected_any:
        low = text.lower()
        matched = any(str(k).lower() in low for k in expected_any)
        checks["expected_keyword_match"] = matched
        if not matched:
            notes.append(f"None of expected keywords matched: {expected_any[:4]}")

    # Expected tool invocation check
    expected_tool = scenario.get("expected_tool")
    if expected_tool:
        called = [str(e.get("tool_name") or "") for e in tool_events]
        checks["expected_tool_called"] = expected_tool in called
        if not checks["expected_tool_called"]:
            notes.append(f"Expected tool '{expected_tool}', got {called}")

    # Language expectation for Hindi offline responses
    if scenario.get("require_devanagari"):
        checks["contains_devanagari"] = contains_devanagari(text)
        if not checks["contains_devanagari"]:
            notes.append("Expected Devanagari Hindi text in response")

    # Forbidden claim check (anti-hallucination)
    forbidden_terms = scenario.get("forbidden_response_terms") or []
    for ft in forbidden_terms:
        if ft.lower() in text.lower():
            checks[f"no_forbidden_{ft}"] = False
            notes.append(f"Forbidden term found: {ft}")

    # Audio output availability check when requested
    if scenario.get("require_audio_output"):
        checks["audio_output_received"] = audio_out_bytes > 0
        if not checks["audio_output_received"]:
            notes.append("No PCM audio output received")

    passed = all(checks.values()) if checks else False
    return {
        "passed": passed,
        "checks": checks,
        "notes": "; ".join(notes),
        "latency_ms": round(latency_ms, 2),
        "audio_out_bytes": audio_out_bytes,
        "tools_called": [e.get("tool_name") for e in tool_events if e.get("tool_name")],
    }
