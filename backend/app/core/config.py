import os
from pathlib import Path
import secrets
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
DOTENV_PATH = BACKEND_DIR / ".env"


# Prevent botocore from attempting slow EC2 metadata service queries in non-EC2/offline environments
if "AWS_EC2_METADATA_DISABLED" not in os.environ:
    os.environ["AWS_EC2_METADATA_DISABLED"] = "true"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(DOTENV_PATH), ".env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # Core Application
    ENVIRONMENT: str = "development"
    PROJECT_NAME: str = "Real Estate Agentic Voice AI"
    API_V1_STR: str = "/api/v1"
    LOG_LEVEL: str = "INFO"
    ALLOWED_CORS_ORIGINS: str = os.getenv("ALLOWED_CORS_ORIGINS", "")
    REMINDER_DISPATCH_INTERVAL_SECONDS: int = 60

    # Security & JWT
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-insecure-secret-key-replace-in-production-32chars")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15  # Short-lived 15 minutes
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7  # 7 days rotation lifespan
    OTP_REAL_EMAIL_ENABLED: bool = False

    # AES-256-GCM Transcript Encryption Key (Must be 32 raw bytes, or 64 hex characters)
    # Default is a deterministic dev key, can be overridden via ENCRYPTION_MASTER_KEY in .env
    ENCRYPTION_MASTER_KEY: str = os.getenv(
        "ENCRYPTION_MASTER_KEY",
        "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"  # 64-char hex = 32 bytes
    )

    # Database URLs
    # Default uses PostgreSQL asyncpg; SQLite aiosqlite can be used for tests and zero-service environments
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://postgres:postgres@localhost:5432/realestate_ai"
    )
    TEST_DATABASE_URL: str = os.getenv(
        "TEST_DATABASE_URL",
        "sqlite+aiosqlite:///:memory:"
    )

    # Voice AI & 10-Minute Continuous Voice Conversation
    USE_MOCK_VOICE: bool = True  # Mandatory default for zero-cost credential-free dev
    LIVE_TEST_APPROVED: bool = False  # Mandatory safety latch: must be True to allow live Bedrock inference
    DEVELOPMENT_ONLY_AUTO_LOGIN: bool = False  # Explicit opt-in; further restricted to loopback + temp SQLite
    LOCAL_VOICE_TEST_MODE: bool = False  # Temporary zero-auth local voice test mode (loopback only)
    ENABLE_AUTOMATIC_GREETING: bool = os.getenv("ENABLE_AUTOMATIC_GREETING", "true").lower() in ("true", "1", "yes")  # Automatic AI opening greeting enabled for demo mode
    MAX_CONCURRENT_LIVE_SESSIONS: int = 1  # Maximum concurrent live test sessions
    LIVE_TEST_MAX_SESSION_SECONDS: Optional[int] = None  # Optional explicit cap for bounded live tests; None = continuous
    VOICE_SESSION_LOCAL_DEV_DURATION_SECONDS: int = 0  # 0 = continuous while active (no arbitrary short cutoff)
    VOICE_SESSION_CUSTOMER_DURATION_SECONDS: int = 0  # 0 = continuous while active; bounded by AWS stream renewals
    VOICE_SESSION_MAX_DURATION_SECONDS: int = 0  # 0 = no artificial app cap; explicit test/session limits still honored
    AWS_BEDROCK_STREAM_MAX_DURATION_SECONDS: int = 360  # 360s (6 min) max per AWS stream before auto-renewal
    MAX_STREAM_RENEWALS: int = 20  # Allow up to 20 consecutive stream renewals (~2 hours continuous)
    SESSION_EXPIRY_WARNING_SECONDS: int = 30  # Advance warning at 9m30s (570s) before completion at 10m (600s)
    COMPANY_DURABLE_AI_METRICS_ENABLED: bool = False
    COMPANY_AI_RETENTION_ENABLED: bool = False
    COMPANY_AWS_MODEL_AGENTS_ENABLED: bool = False
    COMPANY_AWS_VOICE_AGENTS_ENABLED: bool = False  # Explicit loopback voice consent only
    COMPANY_AWS_PLANNER_MODEL: str = "amazon.nova-2-lite-v1:0"
    COMPANY_AWS_REVIEWER_MODEL: str = "amazon.nova-2-lite-v1:0"
    COMPANY_MCP_BRIDGE_ENABLED: bool = False
    COMPANY_SEMANTIC_SEARCH_ENABLED: bool = False
    COMPANY_AWS_REASONING_REGION: Optional[str] = None
    COMPANY_AWS_EMBEDDING_REGION: Optional[str] = None
    VOICE_ACTIVE_READ_SNAPSHOTS: bool = False  # Explicit fresh-session preference recovery; never steal active claims
    VOICE_SHARED_READ_RECOVERY: bool = False  # Enable only after migration 0013 and multi-worker acceptance
    DRY_RUN_TEST_MODE: bool = True  # Development safety default: never persist voice or appointment test data
    DIAGNOSTIC_MINIMAL_VOICE_MODE: bool = False  # When True, starts Nova Sonic with zero tools and minimal prompt
    BEDROCK_MODEL_ID: str = "amazon.nova-2-5-sonic"
    AWS_PROFILE: Optional[str] = os.getenv("AWS_PROFILE", None)
    DISABLE_AWS_ACCESS: bool = False
    AWS_REGION: str = os.getenv("AWS_REGION", "ap-northeast-1")
    AWS_ACCESS_KEY_ID: Optional[str] = None
    AWS_SECRET_ACCESS_KEY: Optional[str] = None
    AWS_SESSION_TOKEN: Optional[str] = None

    # Nova 2.5 Sonic Voice & Inference Configuration
    NOVA_SONIC_VOICE_ID: str = "matthew"
    NOVA_SONIC_TEMPERATURE: float = 0.7
    NOVA_SONIC_TOP_P: float = 0.9
    NOVA_SONIC_MAX_TOKENS: int = 1024
    NOVA_SONIC_INPUT_SAMPLE_RATE: int = 16000
    NOVA_SONIC_OUTPUT_SAMPLE_RATE: int = 24000
    NOVA_SONIC_ENDPOINTING_SENSITIVITY: str = os.getenv("NOVA_SONIC_ENDPOINTING_SENSITIVITY", "MEDIUM")  # MEDIUM (~2.0s pause) for natural conversational turn-taking

    # Storage Paths
    UPLOAD_DIR: str = os.getenv("UPLOAD_DIR", "storage/uploads")
    AUDIO_STORAGE_DIR: str = os.getenv("AUDIO_STORAGE_DIR", "storage/audio")

    # Demo Mode & Latest Excel Dataset
    DEMO_DATASET_MODE: bool = os.getenv("DEMO_DATASET_MODE", "true").lower() in ("true", "1", "yes")
    # Explicit preview of unpublished workbook records is opt-in and only honored
    # when ENVIRONMENT=development and DEMO_DATASET_MODE is enabled.
    DEVELOPMENT_UNVERIFIED_PROPERTY_PREVIEW: bool = False
    ILLUSTRATIVE_DEMO_IMAGES: bool = False
    HOSTED_ILLUSTRATIVE_DEMO_IMAGES: bool = False
    DEMO_DATASET_PATH: str = os.getenv("DEMO_DATASET_PATH", "BrainMagic_RealEstate_Updated.xlsx")


settings = Settings()
if settings.DISABLE_AWS_ACCESS:
    settings.AWS_PROFILE = None
    settings.AWS_ACCESS_KEY_ID = None
    settings.AWS_SECRET_ACCESS_KEY = None
    settings.AWS_SESSION_TOKEN = None


def validate_production_security(cfg: Optional[Settings] = None) -> None:
    """Enforces strict security invariants when ENVIRONMENT == 'production'."""
    target = cfg or settings
    if str(getattr(target, "ENVIRONMENT", "development")).strip().lower() != "production":
        return
    if not target.SECRET_KEY or "dev-insecure-secret-key" in target.SECRET_KEY or len(target.SECRET_KEY) < 32:
        raise RuntimeError("Production startup blocked: insecure or short SECRET_KEY.")
    if getattr(target, "DEVELOPMENT_ONLY_AUTO_LOGIN", False) or getattr(target, "LOCAL_VOICE_TEST_MODE", False) or getattr(target, "DRY_RUN_TEST_MODE", False):
        raise RuntimeError("Production startup blocked: development auto-login, local test mode, or dry-run mode must be disabled.")
    raw_text = str(getattr(target, "ALLOWED_CORS_ORIGINS", "") or "").strip()
    raw_origins: list[str] = []
    if raw_text.startswith("["):
        try:
            import json as _json
            parsed = _json.loads(raw_text)
            if isinstance(parsed, list):
                raw_origins = [str(o).strip() for o in parsed if str(o).strip()]
        except Exception:
            raw_origins = []
    if not raw_origins and raw_text:
        raw_origins = [o.strip() for o in raw_text.split(",") if o.strip()]
    if not raw_origins or any(o == "*" or not o.startswith("https://") for o in raw_origins):
        raise RuntimeError("Production startup blocked: ALLOWED_CORS_ORIGINS must specify explicit https:// origins without wildcards.")
