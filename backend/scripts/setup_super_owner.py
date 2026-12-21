"""
Secure Super Owner Provisioning Script (SQLite & PostgreSQL compatible).

Requirements:
- Requires explicit --email and --authorize-provisioning (no default credentials or hardcoded passwords).
- Verifies email ownership via interactive 6-digit email OTP before creating the account.
- Never auto-promotes an existing Admin account.
- Prompts interactively for a complex password (Argon2id hashed).
- Records provisioning in the security AuditLog.
"""

import argparse
import getpass
import hashlib
import hmac
import os
import re
import secrets
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv
load_dotenv(BACKEND_DIR / ".env")

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password, verify_password
from app.models.audit_log import AuditLog
from app.models.user import User
from app.services.otp_delivery import send_email_otp


def validate_password_complexity(password: str) -> None:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if not re.search(r"[A-Z]", password):
        raise ValueError("Password must contain at least one uppercase letter.")
    if not re.search(r"[a-z]", password):
        raise ValueError("Password must contain at least one lowercase letter.")
    if not re.search(r"\d", password):
        raise ValueError("Password must contain at least one digit.")
    if not re.search(r"[!@#$%^&*(),.?\":{}|<>_\-+=/\\\[\]]", password):
        raise ValueError("Password must contain at least one special character.")


def resolve_sync_db_url(use_dev_sqlite: bool = False, sqlite_path: str | None = None) -> str:
    if sqlite_path:
        return f"sqlite:///{Path(sqlite_path).resolve().as_posix()}"
    if use_dev_sqlite:
        local_app = os.environ.get("LOCALAPPDATA", "")
        default_sqlite = Path(local_app) / "BrainMagic" / "RealEstateVoiceAI" / "Development" / "brainmagic_development.sqlite3"
        return f"sqlite:///{default_sqlite.resolve().as_posix()}"
    url = settings.DATABASE_URL
    if url.startswith("sqlite+aiosqlite"):
        return url.replace("sqlite+aiosqlite", "sqlite")
    return url.replace("postgresql+asyncpg", "postgresql+psycopg2")


def provision_super_owner(email: str, authorize_provisioning: bool, use_dev_sqlite: bool, sqlite_path: str | None) -> None:
    normalized_email = email.strip().lower()
    if not normalized_email or "@" not in normalized_email:
        print("[ERROR] A valid dedicated Super Owner email address is required.")
        sys.exit(1)
    if not authorize_provisioning:
        print("[ERROR] Explicit owner authorization is required. Re-run with --authorize-provisioning.")
        sys.exit(1)

    sync_url = resolve_sync_db_url(use_dev_sqlite=use_dev_sqlite, sqlite_path=sqlite_path)
    engine = create_engine(sync_url)

    with Session(engine) as session:
        existing = session.execute(
            select(User).where(func.lower(func.trim(User.email)) == normalized_email)
        ).scalar_one_or_none()
        if existing:
            if existing.role == "admin":
                print("[ERROR] Refusing to auto-promote an existing Admin account. Use a dedicated Super Owner email.")
                sys.exit(1)
            print("[ERROR] A user record already exists for this email. Use reset_super_owner.py for recovery.")
            sys.exit(1)

    # Interactive email ownership verification via 6-digit OTP
    otp_code = f"{secrets.randbelow(900000) + 100000:06d}"
    hmac_secret = os.getenv("OTP_HMAC_SECRET", "dev-secret-key-replace-in-production-min32chars").encode("utf-8")
    expected_hmac = hmac.new(hmac_secret, otp_code.encode("utf-8"), hashlib.sha256).hexdigest()

    print(f"Dispatching 6-digit ownership verification code to {normalized_email}...")
    send_email_otp(normalized_email, otp_code)
    entered = input("Enter the 6-digit verification code sent to your email: ").strip()
    entered_hmac = hmac.new(hmac_secret, entered.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(entered_hmac, expected_hmac):
        print("[ERROR] Verification code mismatch. Provisioning aborted.")
        sys.exit(1)

    while True:
        pw1 = getpass.getpass("Enter new Super Owner password: ")
        pw2 = getpass.getpass("Confirm Super Owner password: ")
        if pw1 != pw2:
            print("Passwords do not match. Try again.")
            continue
        try:
            validate_password_complexity(pw1)
            break
        except ValueError as exc:
            print(f"Weak password: {exc}")

    hashed_pw = hash_password(pw1)
    assert verify_password(pw1, hashed_pw)

    with Session(engine) as session:
        user = User(
            id=uuid.uuid4(),
            email=normalized_email,
            hashed_password=hashed_pw,
            role="super_owner",
            is_active=True,
        )
        session.add(user)
        session.flush()
        session.add(
            AuditLog(
                user_id=user.id,
                user_role="super_owner",
                action="SUPER_OWNER_PROVISIONED",
                resource_type="user",
                resource_id=str(user.id),
                timestamp=datetime.now(timezone.utc),
                meta_info={"db_backend": "sqlite" if sync_url.startswith("sqlite") else "postgresql"},
            )
        )
        session.commit()
        print(f"[SUCCESS] Dedicated Super Owner account provisioned for {normalized_email} (User ID: {user.id}).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Provision Dedicated Super Owner Account")
    parser.add_argument("--email", required=True, help="Dedicated Super Owner email address")
    parser.add_argument("--authorize-provisioning", action="store_true", help="Explicit owner authorization flag")
    parser.add_argument("--dev-sqlite", action="store_true", help="Target active Development SQLite database")
    parser.add_argument("--sqlite-path", default=None, help="Explicit SQLite database file path")
    args = parser.parse_args()
    provision_super_owner(
        email=args.email,
        authorize_provisioning=args.authorize_provisioning,
        use_dev_sqlite=args.dev_sqlite,
        sqlite_path=args.sqlite_path,
    )
