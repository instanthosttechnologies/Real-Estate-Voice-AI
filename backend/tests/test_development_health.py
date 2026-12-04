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

    monkeypatch.setenv(
        "BRAINMAGIC_EXPECTED_DATABASE_PATH",
        str(tmp_path / "different.sqlite3"),
    )
    assert main.health_check()["development_database_verified"] is False
    engine.dispose()
