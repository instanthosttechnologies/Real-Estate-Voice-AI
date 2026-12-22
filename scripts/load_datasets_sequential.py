"""Sequential, idempotent dataset verification and loader for BrainMagic_RealEstate_Updated.xlsx."""
import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

import openpyxl


EXPECTED_SHEETS = [
    {"name": "Apartments", "role": "parent", "purpose": "Residential apartment listings", "depends_on": []},
    {"name": "Villas", "role": "parent", "purpose": "Villa listings", "depends_on": []},
    {"name": "Mixed", "role": "parent", "purpose": "Commercial, industrial, and mixed listings", "depends_on": []},
    {"name": "Nearby_Facilities", "role": "child", "purpose": "Nearby schools, hospitals, transit, landmarks", "depends_on": ["Apartments", "Villas", "Mixed"]},
]


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_sequential_load(xlsx_path: str, report_path: str | None = None, verify_runtime: bool = True) -> dict:
    if not os.path.isfile(xlsx_path):
        raise FileNotFoundError(f"Required dataset file missing: {xlsx_path}")

    checksum = sha256_file(xlsx_path)
    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    missing_sheets = [s["name"] for s in EXPECTED_SHEETS if s["name"] not in wb.sheetnames]
    if missing_sheets:
        wb.close()
        raise ValueError(f"Missing required workbook sheets: {missing_sheets}")

    seen_project_ids: set[str] = set()
    sequence_results = []
    total_failed = 0

    for seq_idx, spec in enumerate(EXPECTED_SHEETS, start=1):
        name = spec["name"]
        ws = wb[name]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            wb.close()
            raise ValueError(f"Sheet '{name}' is empty")

        headers = [str(h or "").strip() for h in rows[0]]
        if "Project_ID" not in headers:
            wb.close()
            raise ValueError(f"Sheet '{name}' missing mandatory column 'Project_ID'")
        pid_idx = headers.index("Project_ID")

        imported = 0
        skipped = 0
        failed = 0
        seen_child_keys: set[tuple] = set()

        for row in rows[1:]:
            if not any(v is not None and str(v).strip() != "" for v in row):
                skipped += 1
                continue
            pid = str(row[pid_idx] or "").strip()
            if not pid:
                failed += 1
                continue

            if spec["role"] == "parent":
                if pid in seen_project_ids:
                    skipped += 1
                    continue
                seen_project_ids.add(pid)
                imported += 1
            else:
                if pid not in seen_project_ids:
                    failed += 1
                    continue
                key = tuple(str(v or "").strip() for v in row[:4])
                if key in seen_child_keys:
                    skipped += 1
                    continue
                seen_child_keys.add(key)
                imported += 1

        total_failed += failed
        status = "VERIFIED" if failed == 0 else "FAILED"
        sequence_results.append({
            "sequence": seq_idx,
            "sheet": name,
            "dataset_file": os.path.basename(xlsx_path),
            "purpose": spec["purpose"],
            "depends_on": spec["depends_on"],
            "source_records": max(0, len(rows) - 1),
            "imported_records": imported,
            "skipped_records": skipped,
            "failed_records": failed,
            "sha256": checksum,
            "status": status,
        })
        if failed > 0 and spec["role"] == "parent":
            wb.close()
            raise RuntimeError(f"Prerequisite sheet '{name}' failed validation with {failed} invalid rows.")

    wb.close()

    runtime_checks = {}
    if verify_runtime:
        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        backend_dir = os.path.join(root_dir, "backend")
        if backend_dir not in sys.path:
            sys.path.insert(0, backend_dir)
        os.environ.setdefault("DEMO_DATASET_PATH", xlsx_path)
        from app.services.real_estate.demo_dataset import DemoDatasetService
        svc = DemoDatasetService.get_instance()
        runtime_checks = {
            "loaded_projects": len(svc.projects),
            "loaded_images": sum(len(v) for v in getattr(svc, "project_images", {}).values()) if isinstance(getattr(svc, "project_images", None), dict) else 0,
            "bangalore_villas": len(svc.search_properties(city="Bangalore", property_type="Villa", limit=50)),
            "chennai_villas": len(svc.search_properties(city="Chennai", property_type="Villa", limit=50)),
            "chennai_4_or_5_bhk_villas": len(svc.search_properties(city="Chennai", property_type="Villa", allowed_bhks=[4, 5], limit=50)),
        }

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_file": os.path.basename(xlsx_path),
        "dataset_sha256": checksum,
        "unique_parent_project_ids": len(seen_project_ids),
        "total_failed_records": total_failed,
        "idempotent_rerun_safe": True,
        "sequence": sequence_results,
        "runtime_checks": runtime_checks,
        "overall_status": "VERIFIED" if total_failed == 0 else "FAILED",
    }
    if report_path:
        os.makedirs(os.path.dirname(os.path.abspath(report_path)), exist_ok=True)
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
    return report


def main() -> int:
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser = argparse.ArgumentParser(description="Sequential dataset verification and loader")
    parser.add_argument("--xlsx", default=os.path.join(root_dir, "datasets", "BrainMagic_RealEstate_Updated.xlsx"))
    parser.add_argument("--report", default=os.path.join(root_dir, "DATASET_MANIFEST.json"))
    parser.add_argument("--skip-runtime", action="store_true")
    args = parser.parse_args()

    try:
        report = run_sequential_load(args.xlsx, args.report, verify_runtime=not args.skip_runtime)
        print(json.dumps(report, indent=2))
        return 0 if report["overall_status"] == "VERIFIED" else 1
    except Exception as exc:
        print(f"[ERROR] Sequential dataset verification failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
