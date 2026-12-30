"""Configuration and constants for V4 Automated Bilingual Regression Framework."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict

PROJECT_ROOT = Path(r"D:\Brain Magic\RealEstate_Voice_AI_English_Hindi_Development")
BACKEND_DIR = PROJECT_ROOT / "backend"
FRONTEND_DIR = PROJECT_ROOT / "frontend"
PYTHON_EXE = PROJECT_ROOT / ".venv_nova_sdk" / "Scripts" / "python.exe"
MASTER_EXCEL_PATH = PROJECT_ROOT / "BrainMagic_RealEstate_Updated.xlsx"
EXPECTED_EXCEL_SHA256 = "2055f59fbc068626bc5fc86f6ba54d455b35ffd3896c1968a4d4fdb4cbfaf162"

EVIDENCE_ROOT = PROJECT_ROOT / "V4_Verification" / "Automated_Regression"
EVIDENCE_SUBDIRS = [
    "English",
    "Hindi",
    "Hinglish",
    "Authentication",
    "Booking",
    "API",
    "WebSocket",
    "Database",
    "Browser",
    "PDF",
    "Audio_Evidence",
    "Test_Reports",
    "Defect_Reports",
    "Logs",
]

# Verified directly from frontend/src/lib/voice-client.ts & backend/app/services/voice/base.py
AUDIO_SAMPLE_RATE = 24000
AUDIO_CHANNELS = 1
AUDIO_SAMPLE_WIDTH_BYTES = 2  # 16-bit signed little-endian PCM (s16le)
AUDIO_CHUNK_SAMPLES = 4096
AUDIO_CHUNK_BYTES = AUDIO_CHUNK_SAMPLES * AUDIO_SAMPLE_WIDTH_BYTES  # 8192 bytes (~170.7ms)
SILENCE_KEEPALIVE_SAMPLES = 3840  # 160ms of 24kHz PCM silence
WS_VOICE_PATH_TEMPLATE = "/api/v1/ws/voice/{session_id}"

# Fixed weighted scoring model (Phase 23) — MUST sum to exactly 100
SCORING_WEIGHTS: Dict[str, int] = {
    "Application startup and shutdown": 3,
    "New customer registration": 4,
    "Existing customer login": 4,
    "Email OTP functionality": 5,
    "English voice conversation": 10,
    "Hindi voice conversation": 10,
    "Hinglish understanding": 5,
    "Property search and dataset accuracy": 10,
    "Conversation memory": 8,
    "Date and time recognition": 5,
    "Appointment booking": 8,
    "Site visit booking": 6,
    "PDF generation and download": 5,
    "Admin portal functionality": 5,
    "API and WebSocket functionality": 4,
    "Database integrity": 3,
    "Security and error handling": 3,
    "Responsive UI": 2,
}
assert sum(SCORING_WEIGHTS.values()) == 100, "Scoring weights must sum to 100"

VALID_EXECUTION_MODES = ("Offline", "LiveSmoke", "Complete", "FailedOnly", "ReportOnly")

# Live voice guardrails (Phase 20) — NEVER exceeded without explicit owner approval
LIVE_MAX_CONCURRENT_SESSIONS = 1
LIVE_MAX_SESSION_SECONDS = 300
LIVE_MAX_RETRIES = 0
AWS_PROFILE_EXPECTED = "realestate-nova"
AWS_REGION_EXPECTED = "ap-northeast-1"
BEDROCK_MODEL_EXPECTED = "amazon.nova-2-5-sonic"

# Known PostgreSQL fallback port outside Windows excluded TCP ranges
PG_TEST_PORT = 55432


@dataclass(frozen=True)
class RunConfig:
    mode: str = "Offline"
    allow_paid_aws: bool = False
    allow_real_email: bool = False
    approved_budget_usd: float = 0.0
    reference_iso_date: str = "2026-12-29T10:00:00+05:30"
    backend_port: int = 8201
    frontend_port: int = 3101
