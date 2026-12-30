"""Independent dataset oracle backed directly by the approved Master Excel workbook."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional

import openpyxl

from .config import EXPECTED_EXCEL_SHA256, MASTER_EXCEL_PATH


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class DatasetOracle:
    """Loads approved property records directly from BrainMagic_RealEstate_Updated.xlsx."""

    def __init__(self, excel_path: Path = MASTER_EXCEL_PATH) -> None:
        self.excel_path = excel_path
        self.sha256 = sha256_file(excel_path)
        self.checksum_valid = self.sha256.lower() == EXPECTED_EXCEL_SHA256.lower()
        self.sheets: Dict[str, List[Dict[str, Any]]] = {}
        self.properties: List[Dict[str, Any]] = []
        self.nearby_facilities: List[Dict[str, Any]] = []
        self._load()

    def _load(self) -> None:
        wb = openpyxl.load_workbook(self.excel_path, read_only=True, data_only=True)
        try:
            for name in wb.sheetnames:
                ws = wb[name]
                rows = list(ws.iter_rows(values_only=True))
                if not rows:
                    self.sheets[name] = []
                    continue
                headers = [str(h).strip() if h is not None else f"col_{i}" for i, h in enumerate(rows[0])]
                records: List[Dict[str, Any]] = []
                for row in rows[1:]:
                    if not any(v is not None and str(v).strip() != "" for v in row):
                        continue
                    rec = {headers[i]: row[i] for i in range(min(len(headers), len(row)))}
                    records.append(rec)
                self.sheets[name] = records
                if name in ("Apartments", "Villas", "Mixed"):
                    for r in records:
                        r["_sheet"] = name
                        self.properties.append(r)
                elif name == "Nearby_Facilities":
                    self.nearby_facilities.extend(records)
        finally:
            wb.close()

    def summary(self) -> Dict[str, Any]:
        return {
            "excel_path": str(self.excel_path),
            "sha256": self.sha256,
            "expected_sha256": EXPECTED_EXCEL_SHA256,
            "checksum_valid": self.checksum_valid,
            "sheet_counts": {k: len(v) for k, v in self.sheets.items()},
            "total_properties": len(self.properties),
            "total_nearby_facilities": len(self.nearby_facilities),
        }

    def sample_values(self) -> Dict[str, List[str]]:
        """Extract unique real cities, project names, and property types from the dataset."""
        cities = set()
        projects = []
        for p in self.properties:
            for k in ("City", "city", "Location", "location"):
                v = p.get(k)
                if v and str(v).strip():
                    cities.add(str(v).strip())
            for k in ("Project Name", "Project_Name", "project_name", "Name"):
                v = p.get(k)
                if v and str(v).strip():
                    projects.append(str(v).strip())
                    break
        return {
            "cities": sorted(cities),
            "projects": projects,
            "sheets": list(self.sheets.keys()),
        }

    def find_properties(
        self,
        city: Optional[str] = None,
        bhk: Optional[int] = None,
        property_type: Optional[str] = None,
        max_price_lakhs: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for p in self.properties:
            if property_type:
                pt = property_type.lower()
                sheet = str(p.get("_sheet", "")).lower()
                row_type = str(p.get("Property Type") or p.get("Type") or "").lower()
                if pt not in sheet and pt not in row_type:
                    continue
            if city:
                blob = " ".join(str(p.get(k) or "") for k in ("City", "city", "Location", "location", "Area", "Locality")).lower()
                if city.lower() not in blob:
                    continue
            if bhk is not None:
                cfg_blob = " ".join(str(p.get(k) or "") for k in ("Configuration", "BHK", "Unit Types", "Bedrooms")).lower()
                if f"{bhk}" not in cfg_blob:
                    continue
            if max_price_lakhs is not None:
                val = None
                for k in ("Starting Price (INR)", "Min Price", "Price_INR", "Price (Lakhs)", "Price"):
                    raw = p.get(k)
                    if isinstance(raw, (int, float)):
                        val = float(raw)
                        if val > 10000:  # INR -> lakhs
                            val = val / 100000.0
                        break
                if val is not None and val > max_price_lakhs:
                    continue
            results.append(p)
        return results
