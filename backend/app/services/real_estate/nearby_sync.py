import logging
from typing import Any, Dict

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.nearby_facility import PropertyNearbyFacility

logger = logging.getLogger("nearby_sync")


def ensure_nearby_facilities_columns(engine: Any) -> None:
    """Idempotently creates property_nearby_facilities and ensures all Phase 7 columns exist."""
    PropertyNearbyFacility.__table__.create(bind=engine, checkfirst=True)
    expected_cols = {
        "facility_id": "VARCHAR(64)",
        "facility_address": "VARCHAR(255)",
        "facility_lat": "FLOAT",
        "facility_lon": "FLOAT",
        "property_lat": "FLOAT",
        "property_lon": "FLOAT",
        "ref_lat": "FLOAT",
        "ref_lon": "FLOAT",
        "distance_method": "VARCHAR(128)",
        "source_url": "VARCHAR(512)",
        "verification_date": "VARCHAR(32)",
    }
    with engine.begin() as conn:
        existing = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(property_nearby_facilities)")).fetchall()
        }
        for col_name, col_type in expected_cols.items():
            if col_name not in existing:
                conn.execute(text(f"ALTER TABLE property_nearby_facilities ADD COLUMN {col_name} {col_type}"))


def sync_nearby_facilities_to_db(db: Session, demo_svc: Any) -> Dict[str, int]:
    """
    Idempotently synchronizes nearby facility relationships from DemoDatasetService
    into the normalized property_nearby_facilities table without duplicates or orphans.
    """
    ensure_nearby_facilities_columns(db.get_bind())
    valid_pids = set(demo_svc.projects.keys())
    existing_rows = db.query(PropertyNearbyFacility).all()
    existing_by_key = {
        (r.project_id, r.facility_type.strip().lower(), r.facility_name.strip().lower()): r
        for r in existing_rows
    }

    inserted = 0
    updated = 0
    deleted_orphans = 0
    seen_keys = set()

    for row in existing_rows:
        if row.project_id not in valid_pids:
            db.delete(row)
            deleted_orphans += 1

    for pid, proj in demo_svc.projects.items():
        for fac in proj.get("Nearby_Facilities") or []:
            fname = str(fac.get("name") or "").strip()
            ftype = str(fac.get("type") or "").strip()
            if not fname or not ftype:
                continue
            key = (pid, ftype.lower(), fname.lower())
            if key in seen_keys:
                continue
            seen_keys.add(key)

            rec = existing_by_key.get(key)
            if rec is None:
                rec = PropertyNearbyFacility(
                    project_id=pid,
                    facility_id=fac.get("facility_id"),
                    facility_name=fname,
                    facility_type=ftype,
                    facility_address=fac.get("facility_address"),
                    facility_lat=fac.get("facility_lat"),
                    facility_lon=fac.get("facility_lon"),
                    property_lat=fac.get("property_lat"),
                    property_lon=fac.get("property_lon"),
                    ref_lat=fac.get("ref_lat"),
                    ref_lon=fac.get("ref_lon"),
                    distance_km=fac.get("distance_km"),
                    distance_method=fac.get("distance_method"),
                    source=fac.get("source"),
                    source_url=fac.get("source_url"),
                    verification_date=fac.get("verification_date"),
                    verification_status=str(fac.get("verification_status") or "Illustrative (Unverified)"),
                    is_illustrative=bool(fac.get("is_illustrative", True)),
                )
                db.add(rec)
                inserted += 1
            else:
                changed = False
                updates = {
                    "facility_id": fac.get("facility_id"),
                    "facility_address": fac.get("facility_address"),
                    "facility_lat": fac.get("facility_lat"),
                    "facility_lon": fac.get("facility_lon"),
                    "ref_lat": fac.get("ref_lat"),
                    "ref_lon": fac.get("ref_lon"),
                    "distance_km": fac.get("distance_km"),
                    "distance_method": fac.get("distance_method"),
                    "source": fac.get("source"),
                    "source_url": fac.get("source_url"),
                    "verification_date": fac.get("verification_date"),
                    "verification_status": str(fac.get("verification_status") or "Illustrative (Unverified)"),
                    "is_illustrative": bool(fac.get("is_illustrative", True)),
                }
                for k, v in updates.items():
                    if getattr(rec, k) != v:
                        setattr(rec, k, v)
                        changed = True
                if changed:
                    updated += 1

    db.commit()
    total = db.query(PropertyNearbyFacility).count()
    logger.info(
        "[NearbySync] total=%s inserted=%s updated=%s deleted_orphans=%s",
        total, inserted, updated, deleted_orphans,
    )
    return {"total": total, "inserted": inserted, "updated": updated, "deleted_orphans": deleted_orphans}
