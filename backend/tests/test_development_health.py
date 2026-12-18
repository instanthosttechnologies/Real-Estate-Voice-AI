from pathlib import Path

from sqlalchemy import create_engine

from app import main
from app.core.config import settings


def test_health_verifies_only_the_expected_development_sqlite(tmp_path, monkeypatch):
    database_path = tmp_path / "development.sqlite3"
    expected_path = tmp_path / "development.sqlite3"
    engine = create_engine("sqlite:///" + database_path.as_posix())
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE health_probe (id INTEGER PRIMARY KEY)")

    for name, value in {
        "ENVIRONMENT": "development",
        "DEVELOPMENT_ONLY_AUTO_LOGIN": False,
        "USE_MOCK_VOICE": True,
        "LIVE_TEST_APPROVED": False,
        "DRY_RUN_TEST_MODE": True,
        "OTP_REAL_EMAIL_ENABLED": False,
        "DEMO_DATASET_MODE": True,
        "DEVELOPMENT_UNVERIFIED_PROPERTY_PREVIEW": False,
        "AWS_PROFILE": None,
        "DISABLE_AWS_ACCESS": True,
    }.items():
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setenv("BRAINMAGIC_EXPECTED_DATABASE_PATH", str(expected_path))
    monkeypatch.setenv(
        "BRAINMAGIC_EXPECTED_PROJECT_ROOT",
        str(Path(main.__file__).resolve().parents[2]),
    )
    monkeypatch.setenv("MOCK_OTP_DELIVERY", "true")
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    for name in (
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_PROFILE",
        "AWS_DEFAULT_PROFILE",
        "AWS_WEB_IDENTITY_TOKEN_FILE",
        "AWS_ROLE_ARN",
        "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
        "AWS_CONTAINER_CREDENTIALS_FULL_URI",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(main, "sync_engine", engine)

    health = main.health_check()

    assert health["status"] == "healthy"
    assert health["database_backend"] == "sqlite"
    assert health["development_database_verified"] is True
    assert health["development_configuration_verified"] is True
    assert health["development_voice_profile"] == "offline_mock"
    assert health["approved_live_voice_profile_verified"] is False

    monkeypatch.setattr(settings, "USE_MOCK_VOICE", False)
    monkeypatch.setattr(settings, "LIVE_TEST_APPROVED", True)
    monkeypatch.setattr(settings, "DRY_RUN_TEST_MODE", False)
    monkeypatch.setattr(settings, "OTP_REAL_EMAIL_ENABLED", True)
    monkeypatch.setattr(settings, "LOCAL_VOICE_TEST_MODE", False)
    monkeypatch.setattr(settings, "AWS_PROFILE", "approved-test-profile")
    monkeypatch.setattr(settings, "AWS_REGION", "test-region")
    monkeypatch.setattr(settings, "DISABLE_AWS_ACCESS", False)
    monkeypatch.setenv("MOCK_OTP_DELIVERY", "false")
    live_health = main.health_check()
    assert live_health["development_configuration_verified"] is True
    assert live_health["development_voice_profile"] == "approved_live"
    assert live_health["approved_live_voice_profile_verified"] is True

    monkeypatch.setattr(settings, "LIVE_TEST_APPROVED", False)
    assert main.health_check()["development_configuration_verified"] is False

    monkeypatch.setenv(
        "BRAINMAGIC_EXPECTED_DATABASE_PATH",
        str(tmp_path / "different.sqlite3"),
    )
    assert main.health_check()["development_database_verified"] is False
    engine.dispose()
