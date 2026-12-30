"""Preflight verification for the populated isolated acceptance SQLite DB (Task 02)."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(r"D:\Brain Magic\RealEstate_Voice_AI_English_Hindi_Development")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

SRC_DB = Path(os.environ["TEMP"]) / "bm_v4_acceptance_isolated.sqlite3"


def main() -> int:
    if not SRC_DB.exists():
        print(f"MISSING_ACCEPTANCE_DB: {SRC_DB}", file=sys.stderr)
        return 1

    tmp = Path(tempfile.mkdtemp(prefix="bm_v4_preflight_"))
    try:
        dst = tmp / "preflight.sqlite3"
        shutil.copy2(SRC_DB, dst)

        con = sqlite3.connect(str(dst))
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        counts = {}
        for t in ("properties", "datasets", "dataset_versions", "property_nearby_facilities", "customers", "appointments", "site_visits", "projects"):
            if t in tables:
                counts[t] = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        integ = con.execute("PRAGMA integrity_check").fetchone()[0]
        con.close()

        os.environ["DATABASE_URL"] = f"sqlite:///{dst.as_posix()}"
        os.environ["DEMO_DATASET_MODE"] = "true"
        os.environ["ILLUSTRATIVE_DEMO_IMAGES"] = "true"
        os.environ["BRAINMAGIC_EXPECTED_PROJECT_ROOT"] = str(ROOT)
        os.environ["USE_MOCK_VOICE"] = "true"

        from app.db.session import SessionLocal, sync_engine
        from app.services.dataset.manager import get_active_dataset
        from app.services.real_estate.search import PropertySearchCriteria, search_properties

        db = SessionLocal()
        try:
            ds = get_active_dataset(db)
            ds_info = {"id": str(getattr(ds, "id", "")), "name": getattr(ds, "name", None), "total_rows": getattr(ds, "total_rows", None)} if ds else None
            # Run actual application search_properties against populated copy
            res_ch_no_budget = search_properties(db, PropertySearchCriteria(city="Chennai", bhk=2, property_type="apartment"))
            res_ch_80l = search_properties(db, PropertySearchCriteria(city="Chennai", bhk=2, property_type="apartment", max_budget=8000000))
            res_ch_150l = search_properties(db, PropertySearchCriteria(city="Chennai", bhk=2, property_type="apartment", max_budget=15000000))
        finally:
            db.close()
            sync_engine.dispose()

        out = {
            "source_db": str(SRC_DB),
            "source_size_bytes": SRC_DB.stat().st_size,
            "integrity": integ,
            "tables_count": len(tables),
            "row_counts": counts,
            "active_dataset": ds_info,
            "search_chennai_2bhk_no_budget_count": len(res_ch_no_budget),
            "search_chennai_2bhk_80l_count": len(res_ch_80l),
            "search_chennai_2bhk_150l_count": len(res_ch_150l),
        }
        print(json.dumps(out, indent=2))
        return 0
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    raise SystemExit(main())
