"""
Prepared Customer Uniqueness Migration & Duplicate Audit Script.

Usage:
    python scripts/prepare_customer_uniqueness_migration.py          # Read-only audit + migration plan
    python scripts/prepare_customer_uniqueness_migration.py --apply  # Apply ONLY after explicit owner approval
"""
import argparse
import os
import re
import sqlite3
import sys


def normalize_phone(value: str | None) -> str:
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        return digits[1:]
    return digits


def audit_database(db_path: str) -> dict:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    rows = conn.execute(
        "SELECT id, full_name, email, phone, is_verified, created_at FROM customers ORDER BY created_at ASC"
    ).fetchall()
    indexes = conn.execute("PRAGMA index_list(customers)").fetchall()
    conn.close()

    by_email: dict[str, list[tuple]] = {}
    by_phone: dict[str, list[tuple]] = {}
    for row in rows:
        em = str(row[2] or "").strip().lower()
        ph = normalize_phone(row[3])
        if em:
            by_email.setdefault(em, []).append(row)
        if ph:
            by_phone.setdefault(ph, []).append(row)

    dup_emails = {k: v for k, v in by_email.items() if len(v) > 1}
    dup_phones = {k: v for k, v in by_phone.items() if len(v) > 1}
    return {
        "total_customers": len(rows),
        "existing_indexes": indexes,
        "duplicate_email_groups": {k: len(v) for k, v in dup_emails.items()},
        "duplicate_phone_groups": {f"***{k[-4:]}": len(v) for k, v in dup_phones.items()},
        "migration_ready": len(dup_emails) == 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit duplicate customers and prepare uniqueness migration.")
    parser.add_argument("--db", default=os.path.join(
        os.environ.get("LOCALAPPDATA", ""),
        "BrainMagic",
        "RealEstateVoiceAI",
        "Development",
        "brainmagic_development.sqlite3",
    ))
    parser.add_argument("--apply", action="store_true", help="Apply unique index only when zero duplicates remain.")
    args = parser.parse_args()

    if not os.path.exists(args.db):
        print(f"Database not found: {args.db}")
        return 1

    report = audit_database(args.db)
    print("CUSTOMER UNIQUENESS AUDIT:", report)

    if not args.apply:
        print("\nPrepared SQLite DDL (normalized email uniqueness only; phone numbers are not globally unique):")
        print("  CREATE UNIQUE INDEX IF NOT EXISTS uq_customers_normalized_email ON customers (lower(trim(email))) WHERE email IS NOT NULL AND trim(email) != '';")
        return 0

    if not report["migration_ready"]:
        print("ABORTED: Existing duplicate email records must be reviewed and resolved with explicit owner approval before applying email uniqueness index.")
        return 2

    conn = sqlite3.connect(args.db)
    try:
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_customers_normalized_email ON customers (lower(trim(email))) WHERE email IS NOT NULL AND trim(email) != '';")
        conn.commit()
        print("APPLIED unique normalized-email customer index successfully.")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
