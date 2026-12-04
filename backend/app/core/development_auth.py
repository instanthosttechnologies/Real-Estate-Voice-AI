"""Hard runtime gates for Development-only customer test sessions."""

import ipaddress
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url

from app.core.config import settings


def _is_loopback(host: str | None) -> bool:
    if not host:
        return False
    host = host.strip().strip("[]").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _uses_isolated_temp_sqlite() -> bool:
    try:
        url = make_url(settings.DATABASE_URL)
        if not url.drivername.startswith("sqlite") or not url.database or url.database == ":memory:":
            return False
        database_path = Path(url.database).resolve()
        temp_root = Path(tempfile.gettempdir()).resolve()
        database_path.relative_to(temp_root)
        return database_path.is_file() and any(
            marker in database_path.name.lower() for marker in ("test", "offline", "dev")
        )
    except (OSError, ValueError):
        return False


def local_development_auto_login_allowed(scope: dict) -> bool:
    """Require explicit Development opt-in, loopback transport, and temp SQLite."""
    if not getattr(settings, "DEVELOPMENT_ONLY_AUTO_LOGIN", False):
        return False
    if str(getattr(settings, "ENVIRONMENT", "")).lower() not in {"development", "dev"}:
        return False
    if not _uses_isolated_temp_sqlite():
        return False

    client = scope.get("client")
    server = scope.get("server")
    if not client or not server or not _is_loopback(client[0]) or not _is_loopback(server[0]):
        return False

    headers = {key.lower(): value for key, value in scope.get("headers", [])}
    raw_host = headers.get(b"host", b"").decode("ascii", errors="ignore")
    host = urlsplit(f"//{raw_host}").hostname if raw_host else None
    return _is_loopback(host)
