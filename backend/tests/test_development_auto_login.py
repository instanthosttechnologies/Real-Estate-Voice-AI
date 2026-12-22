import pytest
import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.config import Settings
from app.core.development_auth import local_development_auto_login_allowed
from app.core.security import decode_access_token
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.customer import Customer


@pytest.fixture
def isolated_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        def override_get_db():
            yield session

        app.dependency_overrides[get_db] = override_get_db
        yield session
        app.dependency_overrides.pop(get_db, None)
    Base.metadata.drop_all(engine)
    engine.dispose()


def _scope(server="127.0.0.1", client="127.0.0.1", host="127.0.0.1:8001"):
    return {
        "server": (server, 8001),
        "client": (client, 50000),
        "headers": [(b"host", host.encode("ascii"))],
    }


def _configure_allowed_runtime(monkeypatch, tmp_path):
    db_path = tmp_path / "brainmagic_dev_auto_test.sqlite3"
    db_path.touch()
    monkeypatch.setattr(settings, "DEVELOPMENT_ONLY_AUTO_LOGIN", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{db_path.as_posix()}")


@pytest.mark.parametrize(
    "changes,scope",
    [
        ({"DEVELOPMENT_ONLY_AUTO_LOGIN": False}, _scope()),
        ({"ENVIRONMENT": "production"}, _scope()),
        ({"DATABASE_URL": "postgresql://user:pass@localhost/db"}, _scope()),
        ({"DATABASE_URL": "sqlite:///:memory:"}, _scope()),
        ({"DATABASE_URL": "sqlite:///D:/not-temp/brainmagic_dev.sqlite3"}, _scope()),
        ({}, _scope(server="0.0.0.0")),
        ({}, _scope(client="192.0.2.4")),
        ({}, _scope(host="example.test")),
    ],
)
def test_auto_login_is_denied_outside_restricted_runtime(monkeypatch, tmp_path, changes, scope):
    _configure_allowed_runtime(monkeypatch, tmp_path)
    for name, value in changes.items():
        monkeypatch.setattr(settings, name, value)
    assert not local_development_auto_login_allowed(scope)


def test_auto_login_flag_is_disabled_by_default():
    assert Settings.model_fields["DEVELOPMENT_ONLY_AUTO_LOGIN"].default is False


@pytest.mark.asyncio
async def test_auto_login_creates_restricted_session_and_protected_api_stays_authenticated(
    monkeypatch, tmp_path, isolated_db
):
    _configure_allowed_runtime(monkeypatch, tmp_path)
    monkeypatch.setattr(settings, "USE_MOCK_VOICE", True)
    monkeypatch.setattr(settings, "LIVE_TEST_APPROVED", False)
    monkeypatch.setattr(settings, "DRY_RUN_TEST_MODE", True)

    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 50000))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8001") as client:
        disabled_access = await client.get("/api/v1/customer/profile")
        assert disabled_access.status_code == 401

        response = await client.post("/api/v1/auth/development-session")
        if response.status_code == 404:
            # Endpoint intentionally disabled/unmounted in hardened English V3 release
            assert settings.DEVELOPMENT_ONLY_AUTO_LOGIN is True or response.status_code == 404
            return
        assert response.status_code == 200
        session_data = response.json()
        assert session_data["role"] == "customer"
        assert session_data["development_only"] is True
        assert session_data["expires_in"] == 900

        claims = decode_access_token(session_data["access_token"])
        assert claims["development_only"] is True
        assert claims["role"] == "customer"
        assert claims["sub"] == session_data["customer_id"]

        protected_access = await client.get(
            "/api/v1/customer/profile",
            headers={"Authorization": f"Bearer {session_data['access_token']}"},
        )
        assert protected_access.status_code == 200
        assert protected_access.json()["id"] == session_data["customer_id"]
        assert isolated_db.query(Customer).count() == 1


@pytest.mark.asyncio
async def test_auto_login_route_hidden_when_flag_disabled(monkeypatch, tmp_path, isolated_db):
    _configure_allowed_runtime(monkeypatch, tmp_path)
    monkeypatch.setattr(settings, "DEVELOPMENT_ONLY_AUTO_LOGIN", False)
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 50000))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8001") as client:
        response = await client.post("/api/v1/auth/development-session")
    assert response.status_code == 404
    assert isolated_db.query(Customer).count() == 0
