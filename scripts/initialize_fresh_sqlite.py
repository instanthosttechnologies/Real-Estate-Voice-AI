
import argparse
import sqlite3
from pathlib import Path
import sys

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", required=True)
    args = parser.parse_args()

    database = Path(args.database).resolve()

    if database.exists():
        raise SystemExit(
            "REFUSED: Database already exists. "
            "Existing databases require a separate migration review."
        )

    database.parent.mkdir(parents=True, exist_ok=True)

    import os

    url = "sqlite:///" + database.as_posix()

    os.environ["DATABASE_URL"] = url
    os.environ["TEST_DATABASE_URL"] = url
    os.environ["DISABLE_AWS_ACCESS"] = "true"
    os.environ["OTP_REAL_EMAIL_ENABLED"] = "false"
    os.environ["USE_MOCK_VOICE"] = "true"

    from app.models import Base

    engine = create_engine(make_url(url))

    try:
        Base.metadata.create_all(engine)
    finally:
        engine.dispose()

    with sqlite3.connect(database) as connection:
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }

        required = {
            "users",
            "conversations",
            "dynamic_datasets",
            "appointments",
        }

        missing = required - tables

        assert not missing, missing
        assert len(tables) >= 32, len(tables)

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        violations = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        assert integrity == "ok"
        assert not violations

        print("Tables:", len(tables))
        print("Integrity:", integrity)
        print("Foreign key violations:", len(violations))

    print("FRESH SQLITE INITIALIZATION: PASS")

if __name__ == "__main__":
    main()
