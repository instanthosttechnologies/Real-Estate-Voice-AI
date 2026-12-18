import argparse
import hashlib
import os
import sqlite3
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = PROJECT_ROOT / "backend"
EXPECTED_EXCEL_NAME = "BrainMagic_RealEstate_Updated.xlsx"
EXPECTED_EXCEL_SHA256 = "4205f6576d2b92cde4bab9ba96ed14d8484bc8c041d8630b0c17bdb891683d5d"
sys.path.insert(0, str(BACKEND_ROOT))


def validate_database(database_path: Path) -> None:
    database_path = database_path.resolve()
    if not database_path.is_file() or database_path.stat().st_size == 0:
        raise RuntimeError("The persistent Development SQLite database is missing or empty.")

    connection = sqlite3.connect(
        "file:" + database_path.as_posix() + "?mode=ro",
        uri=True,
    )
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
    finally:
        connection.close()

    if integrity != "ok":
        raise RuntimeError("The persistent Development SQLite integrity check failed.")
    if not {"customers", "audit_logs"}.issubset(tables):
        raise RuntimeError(
            "Expected Development database tables are missing; no migrations were run."
        )


def validate_runtime(database_path: Path) -> None:
    from app.core.config import settings
    from app.db.session import sync_engine
    import fastapi  # noqa: F401
    import sqlalchemy  # noqa: F401
    import uvicorn  # noqa: F401

    expected_path = database_path.resolve()
    actual_path = (
        Path(sync_engine.url.database).resolve()
        if sync_engine.url.database
        else None
    )
    if not sync_engine.url.drivername.startswith("sqlite"):
        raise RuntimeError("The Development backend is not configured for SQLite.")
    if actual_path != expected_path:
        raise RuntimeError(
            "The backend SQLAlchemy engine does not target the persistent Development database."
        )

    offline_profile = (
        settings.USE_MOCK_VOICE is True
        and settings.LIVE_TEST_APPROVED is False
        and settings.DRY_RUN_TEST_MODE is True
        and settings.OTP_REAL_EMAIL_ENABLED is False
        and os.getenv("MOCK_OTP_DELIVERY", "").lower() == "true"
        and settings.DISABLE_AWS_ACCESS is True
    )
    approved_live_profile = (
        settings.USE_MOCK_VOICE is False
        and settings.LIVE_TEST_APPROVED is True
        and settings.DRY_RUN_TEST_MODE is False
        and settings.OTP_REAL_EMAIL_ENABLED is True
        and os.getenv("MOCK_OTP_DELIVERY", "").lower() == "false"
        and settings.DISABLE_AWS_ACCESS is False
        and settings.LOCAL_VOICE_TEST_MODE is False
        and bool(settings.AWS_PROFILE)
        and bool(settings.AWS_REGION)
    )
    required_settings = {
        "environment": settings.ENVIRONMENT == "development",
        "auto_login_disabled": settings.DEVELOPMENT_ONLY_AUTO_LOGIN is False,
        "approved_voice_and_otp_profile": offline_profile or approved_live_profile,
        "demo_dataset_enabled": settings.DEMO_DATASET_MODE is True,
        "illustrative_demo_images_enabled": settings.ILLUSTRATIVE_DEMO_IMAGES is True,
        "unverified_preview_disabled": (
            settings.DEVELOPMENT_UNVERIFIED_PROPERTY_PREVIEW is False
        ),
        "aws_metadata_disabled": os.getenv("AWS_EC2_METADATA_DISABLED", "").lower() == "true",
    }
    if not all(required_settings.values()):
        failed = ", ".join(name for name, valid in required_settings.items() if not valid)
        raise RuntimeError("Unsafe or incomplete Development settings: " + failed)

    forbidden_raw_aws_keys = (
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
    )
    if any(os.getenv(name) for name in forbidden_raw_aws_keys):
        raise RuntimeError("Hardcoded AWS access keys must not be set in environment.")

    if not settings.DISABLE_AWS_ACCESS:
        if not settings.AWS_PROFILE or not settings.AWS_REGION:
            raise RuntimeError("The approved live Development profile requires an AWS profile and region.")
        try:
            import boto3
            aws_sess = boto3.Session(profile_name=settings.AWS_PROFILE, region_name=settings.AWS_REGION)
            if settings.AWS_PROFILE not in aws_sess.available_profiles:
                raise RuntimeError("The configured AWS profile is unavailable.")
        except Exception as exc:
            raise RuntimeError("AWS profile preflight failed.") from exc

    if not os.getenv("BRAINMAGIC_EXPECTED_DATABASE_PATH"):
        raise RuntimeError("Expected SQLite path verification is not configured.")
    if Path(os.getenv("BRAINMAGIC_EXPECTED_DATABASE_PATH", "")).resolve() != expected_path:
        raise RuntimeError("Expected SQLite path does not match the backend engine path.")
    expected_project = Path(
        os.getenv("BRAINMAGIC_EXPECTED_PROJECT_ROOT", "")
    ).resolve()
    if expected_project != PROJECT_ROOT.resolve():
        raise RuntimeError("Expected Development project root is not configured correctly.")

    excel_path = PROJECT_ROOT / EXPECTED_EXCEL_NAME
    if not excel_path.is_file():
        raise RuntimeError(f"Approved master Excel workbook is missing: {excel_path}")
    actual_sha256 = hashlib.sha256(excel_path.read_bytes()).hexdigest().lower()
    if actual_sha256 != EXPECTED_EXCEL_SHA256:
        raise RuntimeError(
            f"Master Excel SHA-256 mismatch: expected {EXPECTED_EXCEL_SHA256}, got {actual_sha256}."
        )

    import app.main  # noqa: F401


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--database-only", action="store_true")
    args = parser.parse_args()

    validate_database(args.database)
    if not args.database_only:
        validate_runtime(args.database)
    print("Development SQLite and startup configuration verified.")


if __name__ == "__main__":
    main()
