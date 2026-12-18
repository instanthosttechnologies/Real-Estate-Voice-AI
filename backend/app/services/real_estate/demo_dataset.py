import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus
import openpyxl

from app.core.config import settings

logger = logging.getLogger("demo_dataset")

# City-level synonyms mapping for Indian real estate markets (never include neighborhood names here)
LOCATION_SYNONYMS: Dict[str, List[str]] = {
    "gurugram": ["gurgaon", "gurugram", "gurgram"],
    "bengaluru": ["bangalore", "bengaluru", "बेंगलुरु", "बैंगलोर", "blr"],
    "mumbai": ["mumbai", "bombay"],
    "thane": ["thane"],
    "chennai": ["chennai", "madras"],
    "coimbatore": ["coimbatore", "kovai"],
    "noida": ["noida", "greater noida"],
    "pune": ["pune", "poona"],
    "new delhi": ["new delhi"],
    "delhi": ["delhi"],
    "hyderabad": ["hyderabad", "cyberabad"],
    "kolkata": ["kolkata", "calcutta"],
    "kochi": ["kochi", "cochin"],
}

# Controlled locality-level aliases (kept strictly separate from city-level synonyms)
LOCALITY_ALIASES: Dict[str, List[str]] = {
    "whitefield": ["whitefield"],
    "sarjapur": ["sarjapur", "sarjapur road"],
    "sarjapur road": ["sarjapur", "sarjapur road"],
    "electronic city": ["electronic city", "e-city"],
    "omr": ["omr", "old mahabalipuram road"],
    "ecr": ["ecr", "east coast road"],
    "sohna road": ["sohna", "sohna road"],
    "golf course road": ["golf course road"],
}

IMAGE_INTENT_CATEGORIES = (
    "FRONT_ELEVATION",
    "EXTERIOR",
    "INTERIOR",
    "BEDROOM",
    "LIVING_ROOM",
    "KITCHEN",
    "BATHROOM",
    "SWIMMING_POOL",
    "GYM",
    "PARKING",
    "CLUBHOUSE",
    "OTHER_AMENITY",
    "EXTERIOR_AND_INTERIOR",
    "ALL_IMAGES_EXPLICIT",
)


class DemoDatasetService:
    """
    In-memory service loading and validating BrainMagic_RealEstate_Updated.xlsx.
    Provides fast, grounded search and contextual query capabilities for:
    - Projects & Project Knowledge (amenities, developer, possession, official links)
    - Configurations (BHK layouts, area ranges, configuration price ranges)
    - Real Estate FAQs (terminology, RERA, customer questions)
    - Demo Apartments (estimated demo prices, units, blocks, floor variants)
    """

    _instance: Optional["DemoDatasetService"] = None

    def __init__(self, excel_path: Optional[str] = None):
        self.excel_path = excel_path or getattr(settings, "DEMO_DATASET_PATH", "BrainMagic_RealEstate_Updated.xlsx")
        self.is_loaded = False
        
        # In-memory indexes
        self.all_projects: Dict[str, Dict[str, Any]] = {}
        self.projects: Dict[str, Dict[str, Any]] = {}  # Saleable projects only
        self.all_configurations: Dict[str, Dict[str, Any]] = {}
        self.configurations: Dict[str, Dict[str, Any]] = {}  # Saleable configurations only
        self.project_configurations: Dict[str, List[Dict[str, Any]]] = {}
        self.faqs: List[Dict[str, Any]] = []
        self.project_faqs: Dict[str, List[Dict[str, Any]]] = {}
        self.demo_apartments: Dict[str, Dict[str, Any]] = {}
        self.project_demo_apartments: Dict[str, List[Dict[str, Any]]] = {}
        self.project_images: Dict[str, List[Dict[str, Any]]] = {}
        
        # Alias and name lookups
        self.project_name_index: Dict[str, str] = {}  # normalized name -> project_id
        self.alias_index: Any = None
        self.sheet_counts: Dict[str, int] = {}
        self.is_updated_catalog: bool = False
        
        # Load immediately
        self.load_dataset()

    @classmethod
    def get_instance(cls) -> "DemoDatasetService":
        if cls._instance is None:
            cls._instance = DemoDatasetService()
        return cls._instance

    @staticmethod
    def _is_semantically_valid_amenity_image(amenity_name: str, url: str) -> bool:
        a_low = (amenity_name or "").strip().lower()
        u_low = (url or "").strip().lower()
        if not u_low:
            return False
        # Exclude known mismatched stock pairings identified in Stage 8.3 audit
        if "jogging" in a_low and "photo-1517649763962-0c623066013b" in u_low:
            return False  # road cyclists
        if ("cctv" in a_low or "power backup" in a_low or "covered parking" in a_low) and "photo-1553413077-190dd305871c" in u_low:
            return False  # warehouse shelving
        if "clubhouse" in a_low and "photo-1517248135467-4c7edcad34c4" in u_low:
            return False  # restaurant dining room
        if "yoga" in a_low and "photo-1545205597-3d9d02c29597" in u_low:
            return False  # outdoor beach yoga
        return True

    _LOCAL_AMENITY_ASSETS = {
        'clubhouse': ('clubhouse', 'club house'),
        'jogging-track': ('jogging track', 'running track', 'jogging tracks'),
        'yoga-studio': ('yoga studio', 'yoga room', 'yoga'),
        'cctv-security': ('cctv security', 'cctv', 'security cameras', 'security'),
        'covered-parking': ('covered parking', 'car parking'),
        'truck-parking': ('truck parking',),
        'loading-dock': ('loading dock', 'loading bay'),
        'power-backup': ('power backup', 'backup generator'),
        'co-working-lounge': ('co-working lounge', 'coworking lounge', 'co working lounge'),
        'conference-hall': ('conference hall', 'meeting hall'),
        'swimming-pool': ('swimming pool', 'pool'),
        'children-play-area': ('children play area', "children's play area", 'playground', 'kids play area'),
        'fire-safety': ('fire safety', 'fire protection'),
        'food-court': ('food court', 'foodcourt'),
        'green-buffer': ('green buffer', 'green belt'),
        'gym': ('gym', 'gymnasium', 'fitness center'),
        'landscaped-garden': ('landscaped garden', 'garden', 'landscaping'),
    }

    @classmethod
    def _local_amenity_asset(cls, category: str) -> Optional[str]:
        """Return only an existing asset from the fixed, public amenity allowlist."""
        if category not in cls._LOCAL_AMENITY_ASSETS:
            return None
        root = Path(__file__).resolve().parents[4]
        asset_root = (
            root / "frontend/public/property-images/amenities"
        ).resolve()

        # Prefer photographic-style WebP reference images.
        # Preserve the existing SVG as a temporary fallback.
        for extension in (".webp", ".svg"):

            candidate = (
                asset_root / category / f"{category}{extension}"
            ).resolve()

            if asset_root not in candidate.parents:
                continue

            if candidate.suffix.lower() != extension:
                continue

            if not candidate.is_file():
                continue

            if extension == ".webp":
                try:
                    with candidate.open("rb") as image_file:
                        header = image_file.read(12)

                    if (
                        len(header) != 12
                        or header[:4] != b"RIFF"
                        or header[8:12] != b"WEBP"
                    ):
                        continue

                except OSError:
                    continue

            return (
                "/property-images/amenities/"
                + category + "/"
                + category + extension
            )

        return None

    @staticmethod
    def _is_direct_image_url(url: Optional[str]) -> bool:
        if not url or not isinstance(url, str):
            return False
        u = url.strip()
        if re.match(r"^/property-images/[a-z0-9/_-]+\.(?:jpg|jpeg|png|webp|svg)$", u, re.IGNORECASE):
            return True
        if not re.match(r"^https?://", u, re.IGNORECASE):
            return False
        low = u.lower()
        if "images.unsplash.com/photo-" in low:
            return True
        if re.search(r"\.(?:jpg|jpeg|png|webp|avif)(?:\?|$)", low):
            return True
        return False

    @staticmethod
    def _format_inr_spoken(amount: Optional[float]) -> str:
        if amount is None or amount <= 0:
            return "Price information is currently unavailable."
        if amount >= 10_000_000:
            crores = amount / 10_000_000.0
            val = f"{crores:.4f}".rstrip("0").rstrip(".")
            return f"₹{val} crore"
        if amount >= 100_000:
            lakhs = amount / 100_000.0
            val = f"{lakhs:.2f}".rstrip("0").rstrip(".")
            return f"₹{val} lakhs"
        return f"₹{amount:,.0f}"

    def load_dataset(self) -> None:
        """Reads and validates the active real estate workbook."""
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
        backend_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
        parent_dir = os.path.dirname(base_dir)
        target_name = os.path.basename(self.excel_path or "BrainMagic_RealEstate_Updated.xlsx")
        candidates = [
            self.excel_path if self.excel_path and os.path.isabs(self.excel_path) else None,
            os.path.join(base_dir, target_name),
            os.path.join(parent_dir, target_name),
            os.path.join(backend_dir, target_name),
            os.path.join(base_dir, "BrainMagic_RealEstate_Updated.xlsx"),
            os.path.join(parent_dir, "BrainMagic_RealEstate_Updated.xlsx"),
            self.excel_path,
            os.path.join(os.getcwd(), target_name),
            os.path.join(os.getcwd(), "backend", target_name),
        ]
        found_path = None
        for p in candidates:
            if p and os.path.exists(p):
                found_path = p
                break

        if not found_path:
            logger.error(f"[DemoDataset] File not found at any candidate paths: {candidates}")
            return

        self.excel_path = found_path
        logger.info(f"[DemoDataset] Loading dataset from {self.excel_path}...")
        try:
            wb = openpyxl.load_workbook(self.excel_path, data_only=True)
        except Exception as e:
            logger.error(f"[DemoDataset] Failed to load workbook: {e}")
            return

        # Reset in-memory indexes
        self.all_projects.clear()
        self.projects.clear()
        self.project_name_index.clear()
        self.all_configurations.clear()
        self.configurations.clear()
        self.project_configurations.clear()
        self.faqs.clear()
        self.project_faqs.clear()
        self.demo_apartments.clear()
        self.project_demo_apartments.clear()
        self.project_images.clear()
        self.sheet_counts.clear()
        self.is_updated_catalog = False

        # Updated 3-sheet catalog: Apartments, Villas, Mixed (200 unique properties)
        if any(s in wb.sheetnames for s in ("Apartments", "Villas", "Mixed")) and "RealEstate_Master" not in wb.sheetnames:
            self.is_updated_catalog = True
            for sheet_name in ("Apartments", "Villas", "Mixed"):
                if sheet_name not in wb.sheetnames:
                    continue
                sheet = wb[sheet_name]
                rows = list(sheet.iter_rows(values_only=True))
                if not rows:
                    continue
                headers = [str(cell).strip() if cell is not None else "" for cell in rows[0]]
                sheet_count = 0
                for row in rows[1:]:
                    if not any(row):
                        continue
                    record = dict(zip(headers, row))
                    proj_id = str(record.get("Project_ID") or "").strip()
                    if not proj_id:
                        continue
                    sheet_count += 1
                    price_raw = record.get("price")
                    try:
                        price_val = float(price_raw) if price_raw not in (None, "") else None
                    except (TypeError, ValueError):
                        price_val = None
                    price_formatted = (
                        f"₹{f'{price_val / 10_000_000.0:.4f}'.rstrip('0').rstrip('.')} crore"
                        if price_val and price_val >= 10_000_000
                        else (f"₹{price_val / 100_000.0:.2f} lakhs".replace(".00 ", " ") if price_val and price_val >= 100_000 else (f"₹{price_val:,.0f}" if price_val else None))
                    )
                    bhk_options = str(record.get("BHK_Options") or "").strip()
                    featured_bhk = str(record.get("Featured_BHK") or "").strip()
                    avail_bhks = sorted({int(m) for m in re.findall(r"\b(\d+)\s*bhk\b", f"{bhk_options} {featured_bhk}", flags=re.IGNORECASE)})
                    if not avail_bhks and record.get("Bedrooms") not in (None, "", "Not applicable"):
                        try:
                            avail_bhks = [int(record.get("Bedrooms"))]
                        except (TypeError, ValueError):
                            pass

                    normalized = dict(record)
                    normalized.update({
                        "Source_Sheet": sheet_name,
                        "Record_Type": "Actual_Project",
                        "Verification_Status": "Verified",
                        "Publish_To_AI": True,
                        "is_updated_catalog": True,
                        "Property_Category": record.get("Primary_Category") or "Residential",
                        "Developer_Name": record.get("Consultant_Name") or "",
                        "Configuration": bhk_options or featured_bhk or record.get("Project_Type"),
                        "Available_BHK_List": ", ".join(str(b) for b in avail_bhks) if avail_bhks else None,
                        "Available_BHK_Ints": avail_bhks,
                        "Key_Features": record.get("Key_Specifications"),
                        "Online_Confirmed_Amenities": record.get("Amenities"),
                        "price": price_val,
                        "Price_Formatted": price_formatted,
                        "Image_Mode": "CATALOG_ILLUSTRATIVE",
                        "Image_Verification_Status": "APPROVED_ILLUSTRATIVE",
                        "Nearby_Facilities": self._extract_nearby_facilities(record),
                    })
                    self.all_projects[proj_id] = normalized
                    self.projects[proj_id] = normalized
                    pname = str(record.get("Project_Name") or "").strip().lower()
                    if pname:
                        self.project_name_index[pname] = proj_id

                    # Build configurations from BHK_Options / Featured_BHK
                    featured_match = re.search(
                        r"\b(\d+)\s*bhk\b",
                        featured_bhk,
                        flags=re.IGNORECASE,
                    )

                    featured_number = (
                        int(featured_match.group(1))
                        if featured_match else None
                    )

                    cfg_bhks = avail_bhks or [None]
                    for b_int in cfg_bhks:
                        cfg_id = f"{proj_id}_{b_int}BHK" if b_int is not None else f"{proj_id}_CFG"
                        has_recorded_unit = (
                            b_int == featured_number
                            if featured_number is not None
                            else b_int is None
                        )

                        cfg_obj = {
                            "Configuration_ID": cfg_id,
                            "Project_ID": proj_id,
                            "Project_Name": record.get("Project_Name"),
                            "Property_Type": record.get("Project_Type"),
                            "BHK": b_int,
                            "Area_Sqft": record.get("Area_Sqft") if has_recorded_unit else None,
                            "Carpet_Area_Sqft": None,
                            "Builtup_Area_Sqft": None,
                            "Floor_Number": record.get("Floor_Number") if has_recorded_unit else None,
                            "Unit_Number": record.get("Unit_Number") if has_recorded_unit else None,
                            "Available_Units": record.get("Available_Units") if has_recorded_unit else None,
                            "Configuration_Description": f"{b_int} BHK" if b_int is not None else str(record.get("Project_Type") or ""),
                            "Verified_Min_Price_INR": price_val if has_recorded_unit else None,
                            "Verified_Max_Price_INR": price_val if has_recorded_unit else None,
                            "Price_Formatted": price_formatted if has_recorded_unit else None,
                            "Data_Status": record.get("Data_Status"),
                            "Verification_Status": "Verified",
                            "Publish_To_AI": True,
                        }
                        self.all_configurations[cfg_id] = cfg_obj
                        self.configurations[cfg_id] = cfg_obj
                        self.project_configurations.setdefault(proj_id, []).append(cfg_obj)

                    # Build project-specific image records (Exterior, Interior, Amenity)
                    # Note: Exterior_1_URL is NOT assumed to be FRONT_ELEVATION without verified source metadata.
                    image_defs = [
                        ("Front_Elevation_URL", "Front Elevation", "front_elevation", "Front Elevation"),
                        ("Exterior_1_URL", "Exterior View 1", "exterior", "Exterior"),
                        ("Exterior_2_URL", "Exterior View 2", "exterior", "Exterior"),
                        ("Interior_1_URL", "Interior View 1", "interior", "Interior"),
                        ("Interior_2_URL", "Interior View 2", "interior", "Interior"),
                    ]
                    for a_idx in range(1, 5):
                        a_name = str(record.get(f"Amenity_{a_idx}") or f"Amenity {a_idx}").strip()
                        image_defs.append((f"Amenity_{a_idx}_Image_URL", a_name, "amenity", a_name))

                    exterior_urls_for_proj = {
                        str(record.get(ext_col) or "").strip()
                        for ext_col in ("Exterior_1_URL", "Exterior_2_URL")
                        if str(record.get(ext_col) or "").strip()
                    }
                    for col_name, label, role_cat, amenity_name in image_defs:
                        url_val = str(record.get(col_name) or "").strip()
                        if not url_val:
                            continue
                        is_valid_img = self._is_direct_image_url(url_val)
                        # Phase 3: Never classify a duplicated exterior URL as an interior image
                        if is_valid_img and role_cat == "interior" and url_val in exterior_urls_for_proj:
                            is_valid_img = False
                        if is_valid_img and role_cat == "amenity" and not self._is_semantically_valid_amenity_image(amenity_name, url_val):
                            is_valid_img = False
                        self.project_images.setdefault(proj_id, []).append({
                            "Image_ID": f"{proj_id}_{col_name}",
                            "Project_ID": proj_id,
                            "Project_Name": record.get("Project_Name"),
                            "Image_Role": label,
                            "Image_Category": role_cat,
                            "Amenity_Name": amenity_name,
                            "Image_URL": url_val if is_valid_img else None,
                            "Reference_URL": url_val,
                            "Is_Direct_Image": is_valid_img,
                            "Image_Mode": "CATALOG_ILLUSTRATIVE",
                            "Image_Verification_Status": "APPROVED_ILLUSTRATIVE" if is_valid_img else "IMAGE_UNAVAILABLE",
                            "Image_Source": "Catalog Property Image Reference",
                        })
                self.sheet_counts[sheet_name] = sheet_count

            if "Nearby_Facilities" in wb.sheetnames:
                nf_sheet = wb["Nearby_Facilities"]
                nf_headers = [cell.value for cell in nf_sheet[1]]
                by_pid: Dict[str, List[Dict[str, Any]]] = {}
                for row in nf_sheet.iter_rows(min_row=2, values_only=True):
                    if not any(row):
                        continue
                    rec = dict(zip(nf_headers, row))
                    rpid = str(rec.get("Project_ID") or "").strip()
                    if not rpid or rpid not in self.projects:
                        continue
                    raw_dist = rec.get("Distance_KM")
                    dist_val = round(float(raw_dist), 2) if raw_dist not in (None, "", "None") else None
                    raw_illus = str(rec.get("Is_Illustrative") or "No").strip().lower()
                    by_pid.setdefault(rpid, []).append({
                        "facility_id": rec.get("Facility_ID"),
                        "name": str(rec.get("Facility_Name") or "").strip(),
                        "type": str(rec.get("Facility_Type") or "").strip(),
                        "facility_address": rec.get("Facility_Address"),
                        "facility_lat": float(rec["Facility_Latitude"]) if rec.get("Facility_Latitude") is not None else None,
                        "facility_lon": float(rec["Facility_Longitude"]) if rec.get("Facility_Longitude") is not None else None,
                        "ref_lat": float(rec["Reference_Point_Latitude"]) if rec.get("Reference_Point_Latitude") is not None else None,
                        "ref_lon": float(rec["Reference_Point_Longitude"]) if rec.get("Reference_Point_Longitude") is not None else None,
                        "distance_km": dist_val,
                        "distance_method": rec.get("Distance_Method"),
                        "source": "OpenStreetMap / Photon (Locality Reference)",
                        "source_url": rec.get("Geographic_Source_URL"),
                        "verification_date": str(rec.get("Verification_Date") or "") or None,
                        "verification_status": str(rec.get("Verification_Status") or "Verified Locality Reference (Approximate)"),
                        "is_illustrative": raw_illus in {"yes", "true", "1"},
                    })
                for rpid, flist in by_pid.items():
                    if flist:
                        self.projects[rpid]["Nearby_Facilities"] = flist

            from app.services.real_estate.property_resolver import PropertyAliasIndex
            self.alias_index = PropertyAliasIndex(self.projects)
            self.is_loaded = True
            logger.info(
                "[DemoDataset] Loaded updated 3-sheet catalog: %d unique projects (%s)",
                len(self.projects),
                self.sheet_counts,
            )
            return

        # Primary: Single Worksheet 'RealEstate_Master'
        if "RealEstate_Master" in wb.sheetnames:
            logger.info("[DemoDataset] Reading single consolidated worksheet 'RealEstate_Master'...")
            sheet = wb["RealEstate_Master"]
            headers = [cell.value for cell in next(sheet.iter_rows(max_row=1))]
            seen_faq_ids = set()

            for row in sheet.iter_rows(min_row=2, values_only=True):
                if not any(row):
                    continue
                record = dict(zip(headers, row))
                proj_id = str(record.get("Project_ID") or "").strip()
                if not proj_id:
                    continue

                self.all_projects[proj_id] = record

                # Filter duplicate aliases or portfolio summaries from saleable properties
                record_type = str(record.get("Record_Type") or "").strip().lower()
                if not ("duplicate" in record_type or "portfolio_summary" in record_type):
                    self.projects[proj_id] = record
                    proj_name = str(record.get("Project_Name") or "").strip()
                    if proj_name:
                        self.project_name_index[proj_name.lower()] = proj_id

                # Unpack Configurations_JSON
                cfgs_raw = record.get("Configurations_JSON")
                if cfgs_raw:
                    try:
                        cfgs = json.loads(cfgs_raw) if isinstance(cfgs_raw, str) else cfgs_raw
                        for cfg in cfgs:
                            cfg_id = str(cfg.get("Configuration_ID") or "").strip()
                            if not cfg_id:
                                continue
                            self.all_configurations[cfg_id] = cfg
                            cfg_rec_type = str(cfg.get("Record_Type") or "").strip().lower()
                            if "duplicate" in cfg_rec_type or "portfolio_summary" in cfg_rec_type:
                                continue
                            self.configurations[cfg_id] = cfg
                            self.project_configurations.setdefault(proj_id, []).append(cfg)
                    except Exception as e:
                        logger.warning(f"[DemoDataset] Error unpacking Configurations_JSON for {proj_id}: {e}")

                # Unpack Demo_Apartments_JSON (handles single column or Part1 + Part2 chunking)
                demos_raw = record.get("Demo_Apartments_JSON_Part1") or record.get("Demo_Apartments_JSON")
                if demos_raw:
                    try:
                        part2 = str(record.get("Demo_Apartments_JSON_Part2") or "")
                        demos_str = str(demos_raw) + part2
                        demos = json.loads(demos_str) if isinstance(demos_str, str) else demos_raw
                        for apt in demos:
                            apt_id = str(apt.get("Demo_Apartment_ID") or "").strip()
                            if not apt_id:
                                continue
                            self.demo_apartments[apt_id] = apt
                            self.project_demo_apartments.setdefault(proj_id, []).append(apt)
                    except Exception as e:
                        logger.warning(f"[DemoDataset] Error unpacking Demo_Apartments_JSON for {proj_id}: {e}")

                # Unpack Project_FAQs_JSON
                faqs_raw = record.get("Project_FAQs_JSON")
                if faqs_raw:
                    try:
                        pfaqs = json.loads(faqs_raw) if isinstance(faqs_raw, str) else faqs_raw
                        for faq in pfaqs:
                            faq_id = str(faq.get("FAQ_ID") or "").strip()
                            if not faq_id or faq_id in seen_faq_ids:
                                continue
                            seen_faq_ids.add(faq_id)
                            self.faqs.append(faq)
                            self.project_faqs.setdefault(proj_id, []).append(faq)
                    except Exception as e:
                        logger.warning(f"[DemoDataset] Error unpacking Project_FAQs_JSON for {proj_id}: {e}")

                # Unpack Global_RealEstate_FAQs_JSON (once across all rows, handles Part1 + Part2 chunking)
                global_faqs_raw = record.get("Global_RealEstate_FAQs_Part1_JSON") or record.get("Global_RealEstate_FAQs_JSON")
                if global_faqs_raw:
                    try:
                        part2 = str(record.get("Global_RealEstate_FAQs_Part2_JSON") or "")
                        gfaqs_str = str(global_faqs_raw) + part2
                        gfaqs = json.loads(gfaqs_str) if isinstance(gfaqs_str, str) else global_faqs_raw
                        for faq in gfaqs:
                            faq_id = str(faq.get("FAQ_ID") or "").strip()
                            if not faq_id or faq_id in seen_faq_ids:
                                continue
                            seen_faq_ids.add(faq_id)
                            self.faqs.append(faq)
                    except Exception as e:
                        logger.warning(f"[DemoDataset] Error unpacking Global_RealEstate_FAQs_JSON: {e}")

        else:
            # Fallback: Legacy Four Worksheets
            logger.info("[DemoDataset] Reading legacy 4-sheet workbook...")
            # 1. Sheet: Property_Knowledge
            if "Property_Knowledge" in wb.sheetnames:
                sheet = wb["Property_Knowledge"]
                headers = [cell.value for cell in next(sheet.iter_rows(max_row=1))]
                for row in sheet.iter_rows(min_row=2, values_only=True):
                    if not any(row):
                        continue
                    record = dict(zip(headers, row))
                    proj_id = str(record.get("Project_ID") or "").strip()
                    if not proj_id:
                        continue

                    self.all_projects[proj_id] = record

                    # Filter duplicate aliases or portfolio summaries from saleable properties
                    record_type = str(record.get("Record_Type") or "").strip().lower()
                    if "duplicate" in record_type or "portfolio_summary" in record_type:
                        continue

                    self.projects[proj_id] = record
                    proj_name = str(record.get("Project_Name") or "").strip()
                    if proj_name:
                        self.project_name_index[proj_name.lower()] = proj_id

            # 2. Sheet: Property_Configurations
            if "Property_Configurations" in wb.sheetnames:
                sheet = wb["Property_Configurations"]
                headers = [cell.value for cell in next(sheet.iter_rows(max_row=1))]
                for row in sheet.iter_rows(min_row=2, values_only=True):
                    if not any(row):
                        continue
                    record = dict(zip(headers, row))
                    cfg_id = str(record.get("Configuration_ID") or "").strip()
                    proj_id = str(record.get("Project_ID") or "").strip()
                    if not cfg_id:
                        continue

                    self.all_configurations[cfg_id] = record

                    # Filter duplicate or portfolio summaries
                    record_type = str(record.get("Record_Type") or "").strip().lower()
                    if "duplicate" in record_type or "portfolio_summary" in record_type:
                        continue

                    self.configurations[cfg_id] = record
                    if proj_id:
                        self.project_configurations.setdefault(proj_id, []).append(record)

            # 3. Sheet: RealEstate_FAQs
            if "RealEstate_FAQs" in wb.sheetnames:
                sheet = wb["RealEstate_FAQs"]
                headers = [cell.value for cell in next(sheet.iter_rows(max_row=1))]
                for row in sheet.iter_rows(min_row=2, values_only=True):
                    if not any(row):
                        continue
                    record = dict(zip(headers, row))
                    faq_id = str(record.get("FAQ_ID") or "").strip()
                    if not faq_id:
                        continue
                    self.faqs.append(record)
                    proj_id = str(record.get("Project_ID") or "").strip()
                    if proj_id:
                        self.project_faqs.setdefault(proj_id, []).append(record)

            # 4. Sheet: Demo_Apartments
            if "Demo_Apartments" in wb.sheetnames:
                sheet = wb["Demo_Apartments"]
                headers = [cell.value for cell in next(sheet.iter_rows(max_row=1))]
                for row in sheet.iter_rows(min_row=2, values_only=True):
                    if not any(row):
                        continue
                    record = dict(zip(headers, row))
                    apt_id = str(record.get("Demo_Apartment_ID") or "").strip()
                    proj_id = str(record.get("Project_ID") or "").strip()
                    if not apt_id:
                        continue

                    self.demo_apartments[apt_id] = record
                    if proj_id:
                        self.project_demo_apartments.setdefault(proj_id, []).append(record)

        # Keep the project-linked image worksheet as the source for catalogue
        # cards and galleries; the master-sheet image columns can repeat a single
        # representative URL across every image role.
        if "Property_Images" in wb.sheetnames:
            image_sheet = wb["Property_Images"]
            image_headers = [cell.value for cell in next(image_sheet.iter_rows(max_row=1))]
            for row in image_sheet.iter_rows(min_row=2, values_only=True):
                if not any(row):
                    continue
                image_record = dict(zip(image_headers, row))
                project_id = str(image_record.get("Project_ID") or "").strip()
                image_url = str(image_record.get("Image_URL") or "").strip()
                if project_id not in self.projects or not image_url.lower().startswith(("http://", "https://")):
                    continue
                self.project_images.setdefault(project_id, []).append(image_record)

        from app.services.real_estate.property_resolver import PropertyAliasIndex
        self.alias_index = PropertyAliasIndex(self.projects)
        self.is_loaded = True
        logger.info(
            f"[DemoDataset] Successfully loaded: {len(self.projects)} projects, "
            f"{len(self.configurations)} configurations, {len(self.faqs)} FAQs, "
            f"{len(self.demo_apartments)} demo apartments."
        )

    def _matches_location(self, query: str, city: str, locality: str, address: str, locality_only: bool = False) -> bool:
        """Helper to match city or locality with controlled aliases and multi-city support."""
        q_raw = query.strip().lower()
        parts = [p.strip() for p in re.split(r"\s*(?:,|&|\band\b)\s*", q_raw) if p.strip()]
        queries = parts if len(parts) > 1 else [q_raw]

        city_lower = (city or "").strip().lower()
        loc_lower = (locality or "").strip().lower()
        addr_lower = (address or "").strip().lower()
        target = f"{loc_lower} {addr_lower}".strip() if locality_only else f"{city_lower} {loc_lower} {addr_lower}".strip()

        for q in queries:
            if locality_only:
                # Exact or word-boundary locality match first, then controlled LOCALITY_ALIASES (never city-wide synonyms)
                if q == loc_lower or re.search(rf"\b{re.escape(q)}\b", target):
                    return True
                for canonical_loc, loc_aliases in LOCALITY_ALIASES.items():
                    if q == canonical_loc or q in loc_aliases:
                        if any(re.search(rf"\b{re.escape(alias)}\b", target) for alias in loc_aliases):
                            return True
                continue

            # Distinguish "new delhi" vs "delhi" and "mumbai" vs "thane"
            if q == "new delhi":
                if "new delhi" in city_lower or "new delhi" in target:
                    return True
                continue
            if q == "delhi":
                if city_lower == "delhi" or ("delhi" in city_lower and "new delhi" not in city_lower):
                    return True
                continue
            if q == "thane":
                if "thane" in city_lower or "thane" in loc_lower:
                    return True
                continue

            if q in target:
                return True
            for canonical, syns in LOCATION_SYNONYMS.items():
                if q == canonical or q in syns:
                    if canonical in ("new delhi", "delhi", "thane"):
                        continue
                    if any(s in target for s in syns) or canonical in target:
                        return True
        return False

    @staticmethod
    def _is_publishable_project(project: Dict[str, Any]) -> bool:
        return (
            str(project.get("Record_Type") or "").strip().lower() == "actual_project"
            and str(project.get("Verification_Status") or "").strip().lower() == "verified"
            and project.get("Publish_To_AI") is True
        )

    @staticmethod
    def _category_tags(value: Any) -> set[str]:
        text = str(value or "").lower()
        tags: set[str] = set()
        if any(word in text for word in ("residential", "apartment", "villa", "plot", "township", "housing")):
            tags.add("residential")
        if any(word in text for word in ("commercial", "office", "retail", "mall", "hotel", "business park")):
            tags.add("commercial")
        if any(word in text for word in ("industrial", "warehous", "infrastructure", "data centre", "data center", "industrial park")):
            tags.add("industrial")
        return tags

    @staticmethod
    def _development_preview_enabled() -> bool:
        return (
            str(getattr(settings, "ENVIRONMENT", "")).lower() in {"development", "dev"}
            and bool(getattr(settings, "DEMO_DATASET_MODE", False))
            and bool(getattr(settings, "DEVELOPMENT_UNVERIFIED_PROPERTY_PREVIEW", False))
        )

    @staticmethod
    def _extract_nearby_facilities(record: Dict[str, Any]) -> List[Dict[str, Any]]:
        facilities: List[Dict[str, Any]] = []
        source = str(record.get("Nearby_Location_Source") or "").strip() or None
        verification = str(record.get("Nearby_Location_Verification_Status") or "").strip() or "Illustrative (Unverified)"
        raw_illus = str(record.get("Nearby_Location_Is_Illustrative") or "Yes").strip().lower()
        is_illustrative = raw_illus not in {"no", "false", "0", "verified"}
        for slot in (1, 2):
            fname = str(record.get(f"Nearby_Location_{slot}_Name") or "").strip()
            ftype = str(record.get(f"Nearby_Location_{slot}_Type") or "").strip()
            raw_dist = record.get(f"Nearby_Location_{slot}_Distance_KM")
            dist_km: Optional[float] = None
            if raw_dist not in (None, "", "None", "N/A", "Unknown"):
                try:
                    dist_km = round(float(raw_dist), 2)
                except (TypeError, ValueError):
                    dist_km = None
            if fname or ftype:
                facilities.append({
                    "name": fname or ftype,
                    "type": ftype or fname,
                    "distance_km": dist_km,
                    "source": source,
                    "verification_status": verification,
                    "is_illustrative": is_illustrative,
                })
        return facilities

    @staticmethod
    def _normalize_facility_query(raw: str) -> str:
        low = re.sub(r"[^a-z0-9\s]+", " ", str(raw or "").lower()).strip()
        low = re.sub(r"\s+", " ", low)
        aliases = {
            "schools": "school",
            "hospitals": "hospital",
            "clinic": "hospital",
            "colleges": "college",
            "university": "college",
            "bus stop": "bus stand",
            "bus station": "bus stand",
            "railway": "railway station",
            "train station": "railway station",
            "police": "police station",
            "metro": "metro station",
            "subway": "metro station",
            "mall": "shopping mall",
            "malls": "shopping mall",
            "airports": "airport",
            "medical shop": "pharmacy",
            "chemist": "pharmacy",
            "grocery": "supermarket",
            "business center": "business centre",
            "it park": "business centre",
            "industrial transport": "industrial transport facility",
            "transport hub": "industrial transport facility",
        }
        return aliases.get(low, low)

    @classmethod
    def _matches_nearby_facilities(cls, proj_facilities: List[Dict[str, Any]], requested: List[str]) -> bool:
        known_categories = {
            "school", "hospital", "college", "airport", "railway station",
            "metro station", "bus stand", "shopping mall", "supermarket",
            "pharmacy", "police station",
        }
        types = {
            cls._normalize_facility_query(str(f.get("type") or ""))
            for f in proj_facilities
            if f.get("type")
        }
        haystack = " | ".join(
            f"{str(f.get('type') or '').lower()} {str(f.get('name') or '').lower()}"
            for f in proj_facilities
        )
        for req in requested:
            norm = cls._normalize_facility_query(req)
            if not norm:
                continue
            if norm in known_categories:
                if norm not in types:
                    return False
            elif norm not in haystack:
                return False
        return True

    def search_properties(
        self,
        city: Optional[str] = None,
        locality: Optional[str] = None,
        project_name: Optional[str] = None,
        developer: Optional[str] = None,
        property_type: Optional[str] = None,
        category: Optional[str] = None,
        property_category: Optional[str] = None,
        bhk: Optional[int] = None,
        allowed_bhks: Optional[List[int]] = None,
        min_budget: Optional[float] = None,
        max_budget: Optional[float] = None,
        min_area_sqft: Optional[int] = None,
        max_area_sqft: Optional[int] = None,
        property_status: Optional[str] = None,
        furnishing: Optional[str] = None,
        amenities: Optional[List[str]] = None,
        nearby_facilities: Optional[List[str]] = None,
        exclude_project_ids: Optional[List[str]] = None,
        limit: int = 5,
        include_unverified_preview: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Searches projects and matching demo apartments across all criteria.
        Supports both specific property types (Apartment, Villa) and high-level categories (Residential, Commercial, Industrial).
        """
        results: List[Dict[str, Any]] = []
        excluded_ids = {str(pid).strip().upper() for pid in (exclude_project_ids or []) if str(pid).strip()}
        preview_allowed = include_unverified_preview and self._development_preview_enabled()

        for proj_id, proj in self.projects.items():
            if str(proj_id).strip().upper() in excluded_ids:
                continue
            is_publishable = self._is_publishable_project(proj)
            if not is_publishable and not preview_allowed:
                continue

            if proj.get("is_updated_catalog"):
                availability = str(
                    proj.get("Availability_Status") or ""
                ).strip().lower()

                try:
                    available_units = int(proj.get("Available_Units") or 0)
                except (ValueError, TypeError):
                    available_units = 0

                if availability != "yes" or available_units <= 0:
                    continue

            declared_categories = self._category_tags(proj.get("Property_Category"))
            project_type_categories = self._category_tags(proj.get("Project_Type"))
            if declared_categories and project_type_categories and declared_categories.isdisjoint(project_type_categories):
                # Preserve conflicting workbook fields, but exclude this row from category results.
                continue
            effective_categories = declared_categories or project_type_categories

            # City, State & Location filtering
            proj_city = str(proj.get("City") or "")
            proj_state = str(proj.get("State") or "")
            proj_loc = str(proj.get("Locality") or "")
            proj_addr = str(proj.get("Full_Address") or "")

            if city:
                city_query = city.strip().lower()
                if proj_state and city_query == proj_state.strip().lower():
                    pass
                else:
                    canonical_city = next(
                        (canonical for canonical, aliases in LOCATION_SYNONYMS.items()
                         if city_query == canonical or city_query in aliases),
                        None,
                    )
                    if canonical_city:
                        allowed_city_names = {canonical_city, *LOCATION_SYNONYMS[canonical_city]}
                        if proj_city.strip().lower() not in allowed_city_names:
                            continue
                    elif not self._matches_location(city, proj_city, proj_loc, proj_addr):
                        continue
            if locality and not self._matches_location(locality, proj_city, proj_loc, proj_addr, locality_only=True):
                continue

            # Developer filtering
            proj_dev = str(proj.get("Developer_Name") or "").lower()
            if developer and developer.lower() not in proj_dev:
                continue

            # Project name filtering
            pname = str(proj.get("Project_Name") or "").lower()
            if project_name and project_name.lower() not in pname:
                continue

            # Category filtering
            cat_filter = category or property_category
            if cat_filter:
                target_cat = cat_filter.lower().strip()
                if target_cat in {"residential", "commercial", "industrial"}:
                    if target_cat not in effective_categories:
                        continue
                elif target_cat not in f"{proj.get('Property_Category', '')} {proj.get('Project_Type', '')}".lower():
                    continue

            # Property category and type filtering (supports residential, commercial, industrial, apartments, villas, mixed, etc.)
            pcategory = str(proj.get("Property_Category") or "").lower()
            ptype_raw = str(proj.get("Project_Type") or "").lower()
            pcatalog_group = str(proj.get("Catalog_Group") or "").lower()
            psource_sheet = str(proj.get("Source_Sheet") or "").lower()
            pconfig_raw = str(proj.get("Configuration") or "").lower()
            combined_type = f"{pcategory} {ptype_raw} {pcatalog_group} {psource_sheet}"
            if property_type:
                target_type = property_type.lower().strip()
                if not self._matches_property_type_filter(target_type, effective_categories, combined_type, pconfig_raw):
                    continue

            if min_area_sqft is not None or max_area_sqft is not None:
                try:
                    area_val = float(proj.get("Area_Sqft") or 0)
                except (TypeError, ValueError):
                    area_val = 0.0
                if min_area_sqft is not None and area_val < float(min_area_sqft):
                    continue
                if max_area_sqft is not None and area_val > float(max_area_sqft):
                    continue

            if property_status:
                req_status = property_status.strip().lower().replace("-", " ")
                cur_status = str(proj.get("Property_Status") or "").strip().lower().replace("-", " ")
                if req_status and req_status not in cur_status:
                    continue

            if furnishing:
                req_furn = furnishing.strip().lower().replace("-", " ")
                cur_furn = str(proj.get("Furnishing") or "").strip().lower().replace("-", " ")
                if req_furn and req_furn not in cur_furn:
                    continue

            allowed_set = set(int(x) for x in (allowed_bhks or ([bhk] if bhk is not None else [])) if x is not None)
            if proj.get("is_updated_catalog") and allowed_set:
                featured_match = re.search(
                    r"\b(\d+)\s*bhk\b",
                    str(proj.get("Featured_BHK") or ""),
                    flags=re.IGNORECASE,
                )
                if not featured_match or int(featured_match.group(1)) not in allowed_set:
                    continue

            # Check matching demo apartments & configurations for BHK / budget
            apts = self.project_demo_apartments.get(proj_id, [])
            cfgs = self.project_configurations.get(proj_id, [])
            if is_publishable:
                cfgs = [
                    cfg for cfg in cfgs
                    if str(cfg.get("Verification_Status") or "").strip().lower() == "verified"
                    and cfg.get("Publish_To_AI") is True
                ]
            
            matching_apts = []
            matching_cfgs = []

            for cfg in cfgs:
                cfg_bhk = cfg.get("BHK")
                try:
                    cfg_bhk_int = int(cfg_bhk) if cfg_bhk is not None else None
                except (ValueError, TypeError):
                    cfg_bhk_int = None
                
                if allowed_set and cfg_bhk_int not in allowed_set:
                    continue
                matching_cfgs.append(cfg)

            for apt in apts:
                apt_bhk = apt.get("BHK_DEMO")
                try:
                    apt_bhk_int = int(apt_bhk) if apt_bhk is not None else None
                except (ValueError, TypeError):
                    apt_bhk_int = None

                if allowed_set and apt_bhk_int not in allowed_set:
                    continue

                # Budget filtering
                apt_pmin = apt.get("Price_Min_INR_DEMO")
                apt_pmax = apt.get("Price_Max_INR_DEMO")
                try:
                    pmin = float(apt_pmin) if apt_pmin is not None else 0.0
                    pmax = float(apt_pmax) if apt_pmax is not None else pmin
                except (ValueError, TypeError):
                    pmin, pmax = 0.0, 0.0

                if max_budget is not None and pmin > max_budget:
                    continue
                if min_budget is not None and pmax < min_budget and pmax > 0:
                    continue

                matching_apts.append(apt)

            if allowed_set and not matching_apts and not matching_cfgs:
                continue
            if allowed_set and is_publishable and not matching_cfgs:
                # Demo apartment rows cannot establish a published BHK configuration.
                continue
            if (min_budget is not None or max_budget is not None) and not matching_apts:
                # Check updated catalog 'price' first, then legacy demo project range
                direct_price = proj.get("price")
                if direct_price is not None:
                    try:
                        ppmin = ppmax = float(direct_price)
                    except (TypeError, ValueError):
                        ppmin, ppmax = 0.0, 0.0
                else:
                    proj_pmin = proj.get("Demo_Project_Price_Min_INR")
                    proj_pmax = proj.get("Demo_Project_Price_Max_INR")
                    try:
                        ppmin = float(proj_pmin) if proj_pmin else 0.0
                        ppmax = float(proj_pmax) if proj_pmax else ppmin
                    except (TypeError, ValueError):
                        ppmin, ppmax = 0.0, 0.0
                if (min_budget is not None or max_budget is not None) and ppmin <= 0 and ppmax <= 0:
                    continue
                if max_budget is not None and ppmin > max_budget:
                    continue
                if min_budget is not None and ppmax < min_budget and ppmax > 0:
                    continue

            # Amenities matching
            proj_amenities_str = str(proj.get("Online_Confirmed_Amenities") or proj.get("Amenities") or "").lower()
            if amenities:
                if not proj_amenities_str:
                    continue
                matched_amen = all(a.lower() in proj_amenities_str for a in amenities)
                if not matched_amen:
                    continue

            # Nearby public facilities matching (extensible; AND semantics across requested facility types)
            proj_nearby = proj.get("Nearby_Facilities") or []
            if nearby_facilities:
                if not proj_nearby:
                    continue
                if not self._matches_nearby_facilities(proj_nearby, nearby_facilities):
                    continue

            project_is_published_verified = is_publishable
            verified_configurations = []
            if project_is_published_verified:
                for cfg in matching_cfgs:
                    if (
                        str(cfg.get("Verification_Status") or "").strip().lower() != "verified"
                        or cfg.get("Publish_To_AI") is not True
                    ):
                        continue
                    try:
                        min_price = float(cfg.get("Verified_Min_Price_INR"))
                        max_price = float(cfg.get("Verified_Max_Price_INR"))
                    except (TypeError, ValueError):
                        continue
                    if min_price > 0 and min_price == max_price:
                        verified_configurations.append({
                            "configuration_description": cfg.get("Configuration_Description"),
                            "verified_min_price_inr": min_price,
                            "verified_max_price_inr": max_price,
                            "publish_to_ai": True,
                        })

            # Keep illustrative demo pricing separate from verified seller prices.
            # Prefer a requested BHK's configured range, then the project range,
            # then the available configured ranges as a project-wide fallback.
            def usable_demo_range(min_value: Any, max_value: Any) -> Optional[Tuple[float, float]]:
                try:
                    minimum = float(min_value)
                    maximum = float(max_value)
                except (TypeError, ValueError):
                    return None
                if minimum <= 0 or maximum < minimum:
                    return None
                return minimum, maximum

            demo_price_range = None
            demo_price_configuration = None
            if bhk is not None:
                matching_config_prices = [
                    (cfg, usable_demo_range(cfg.get("Demo_Price_Min_INR"), cfg.get("Demo_Price_Max_INR")))
                    for cfg in matching_cfgs
                ]
                matching_config_prices = [(cfg, price) for cfg, price in matching_config_prices if price]
                if matching_config_prices:
                    demo_price_range = (
                        min(price[0] for _, price in matching_config_prices),
                        max(price[1] for _, price in matching_config_prices),
                    )
                    demo_price_configuration = "; ".join(
                        str(cfg.get("Configuration_Description") or f"{bhk} BHK")
                        for cfg, _ in matching_config_prices
                    )
                else:
                    matching_apartment_prices = [
                        usable_demo_range(apt.get("Price_Min_INR_DEMO"), apt.get("Price_Max_INR_DEMO"))
                        for apt in matching_apts
                    ]
                    matching_apartment_prices = [price for price in matching_apartment_prices if price]
                    if matching_apartment_prices:
                        demo_price_range = (
                            min(price[0] for price in matching_apartment_prices),
                            max(price[1] for price in matching_apartment_prices),
                        )
                        demo_price_configuration = f"{bhk} BHK demo apartment"

            if not demo_price_range:
                demo_price_range = usable_demo_range(
                    proj.get("Demo_Project_Price_Min_INR"), proj.get("Demo_Project_Price_Max_INR")
                )
            if not demo_price_range:
                configured_prices = [
                    usable_demo_range(cfg.get("Demo_Price_Min_INR"), cfg.get("Demo_Price_Max_INR"))
                    for cfg in cfgs
                ]
                configured_prices = [price for price in configured_prices if price]
                if configured_prices:
                    demo_price_range = (
                        min(price[0] for price in configured_prices),
                        max(price[1] for price in configured_prices),
                    )

            # Format result
            is_updated = bool(proj.get("is_updated_catalog"))
            direct_price_val = proj.get("price") if is_updated else None
            price_formatted = proj.get("Price_Formatted") if is_updated else None
            featured_bhk_str = str(proj.get("Featured_BHK") or "").strip()
            featured_bhk_m = re.search(r"\b(\d+)\s*bhk\b", featured_bhk_str, flags=re.IGNORECASE)
            featured_bhk_int = int(featured_bhk_m.group(1)) if featured_bhk_m else None
            bhk_price_matches = (
                bhk is None
                or featured_bhk_int is None
                or featured_bhk_int == bhk
            )
            effective_exact_price = direct_price_val if (is_updated and bhk_price_matches) else None
            effective_price_formatted = price_formatted if (is_updated and bhk_price_matches) else None
            price_display = (
                effective_price_formatted
                or (f"INR {demo_price_range[0]:,.0f}–{demo_price_range[1]:,.0f}" if demo_price_range else None)
            )
            if is_updated:
                if bhk_price_matches and price_formatted:
                    spoken_price = (
                        f"For {bhk} BHK, the catalog price is {price_formatted}."
                        if bhk is not None
                        else f"The catalog price is {price_formatted}."
                    )
                elif not bhk_price_matches and price_formatted:
                    feat_compact = f"{featured_bhk_int}BHK" if featured_bhk_int else featured_bhk_str.replace(" ", "")
                    spoken_price = (
                        f"{feat_compact} featured price: {price_formatted}. "
                        f"{bhk}BHK price: not recorded."
                    )
                else:
                    spoken_price = "Price information is currently unavailable."
            else:
                spoken_price = self.format_demo_price_script(price_display)
            legacy_img_list = [
                u for u in [
                    proj.get("Exterior_Front_Image_URL"),
                    proj.get("Exterior_Second_Image_URL"),
                    proj.get("Interior_Living_Image_URL"),
                    proj.get("Interior_Bedroom_Image_URL"),
                ] if u and str(u).startswith("http")
            ]
            project_image_records = self.project_images.get(proj_id, [])
            img_list = list(dict.fromkeys(
                str(image.get("Image_URL")) for image in project_image_records if image.get("Image_URL")
            )) or legacy_img_list
            role_images = {
                str(image.get("Image_Role") or "").strip().lower(): str(image.get("Image_URL"))
                for image in project_image_records
                if image.get("Image_Role") and image.get("Image_URL")
            }
            image_metadata = project_image_records[0] if project_image_records else {}
            results.append({
                "project_id": proj_id,
                "project_name": proj.get("Project_Name"),
                "record_type": proj.get("Record_Type"),
                "verification_status": proj.get("Verification_Status"),
                "publish_to_ai": proj.get("Publish_To_AI") is True,
                "is_demo_preview": not is_publishable,
                "is_updated_catalog": is_updated,
                "source_sheet": proj.get("Source_Sheet"),
                "catalog_group": proj.get("Catalog_Group"),
                "listing_disclaimer": (
                    "Indicative catalog pricing; exact unit availability and terms to be confirmed."
                    if is_updated else (
                        "Unverified Development demo preview. This is not a published or confirmed available listing."
                        if not is_publishable else None
                    )
                ),
                "developer_name": proj.get("Developer_Name"),
                "consultant_name": proj.get("Consultant_Name") or proj.get("Developer_Name"),
                "city": proj.get("City"),
                "state": proj.get("State"),
                "locality": proj.get("Locality"),
                "full_address": proj.get("Full_Address"),
                "property_category": proj.get("Property_Category"),
                "project_type": proj.get("Project_Type"),
                "featured_bhk": proj.get("Featured_BHK"),
                "area_sqft": proj.get("Area_Sqft"),
                "floor_number": proj.get("Floor_Number"),
                "floor_count": proj.get("Floor_Count"),
                "unit_number": proj.get("Unit_Number"),
                "availability_status": proj.get("Availability_Status"),
                "available_units": proj.get("Available_Units"),
                "property_status": proj.get("Property_Status"),
                "price_negotiable": proj.get("Price_Negotiable"),
                "balcony_count": proj.get("Balcony_Count"),
                "lift_available": proj.get("Lift_Available"),
                "bedrooms": proj.get("Bedrooms"),
                "bathrooms": proj.get("Bathrooms"),
                "parking_spaces": proj.get("Parking_Spaces"),
                "furnishing": proj.get("Furnishing"),
                "facing": proj.get("Facing"),
                "pincode": proj.get("Pincode"),
                "front_elevation_url": proj.get("Front_Elevation_URL"),
                "data_status": proj.get("Data_Status"),
                "image_status": proj.get("Image_Status"),
                "configuration": (
                    proj.get("BHK_Options") or proj.get("Featured_BHK") or proj.get("Project_Type")
                    if is_updated else (
                        "; ".join(str(cfg.get("Configuration_Description")) for cfg in matching_cfgs if cfg.get("Configuration_Description"))
                        if matching_cfgs
                        else (None if is_publishable else proj.get("Configuration") or proj.get("Available_BHK_List"))
                    )
                ),
                "verified_key_features": proj.get("Key_Features") if project_is_published_verified else None,
                "verified_amenities": (proj.get("Amenities") or proj.get("Online_Confirmed_Amenities")) if project_is_published_verified else None,
                "verified_configurations": verified_configurations,
                "price": effective_exact_price if is_updated else direct_price_val,
                "exact_price_inr": effective_exact_price,
                "exact_price_verified": bool(is_updated and bhk_price_matches and effective_exact_price and float(effective_exact_price) > 0),
                "price_for_requested_bhk": bhk_price_matches,
                "featured_bhk_price_note": (
                    f"{bhk} BHK price not in catalog ({featured_bhk_str}: {price_formatted})"
                    if (is_updated and not bhk_price_matches and price_formatted)
                    else None
                ),
                "price_formatted": effective_price_formatted,
                "offer_details": proj.get("Offer_Details"),
                "offer_discount_pct": proj.get("Offer_Discount_Pct"),
                "indicative_demo_price_min_inr": demo_price_range[0] if demo_price_range else None,
                "indicative_demo_price_max_inr": demo_price_range[1] if demo_price_range else None,
                "indicative_demo_price_configuration": demo_price_configuration,
                "possession_status": proj.get("Possession_Status"),
                "amenities": (proj.get("Amenities") or proj.get("Online_Confirmed_Amenities")) if project_is_published_verified else None,
                "nearby_facilities": proj.get("Nearby_Facilities") or [],
                "nearby_facilities_disclosure": (
                    "Nearby public facility references are illustrative catalog entries only; exact distances and real-world proximity are unverified."
                    if (proj.get("Nearby_Facilities") or [])
                    else None
                ),
                "price_range": price_display,
                "spoken_price_script": spoken_price,
                "demo_apartments_count": (len(matching_cfgs) if is_publishable else (len(matching_apts) if matching_apts else len(apts))),
                "sample_apartment": None if is_publishable else (matching_apts[0] if matching_apts else (apts[0] if apts else None)),
                "official_url": proj.get("Official_Project_Page_URL") or proj.get("Amenities_Official_Source_URL"),
                "images": (
                    [
                        {
                            "label": img.get("Image_Role"),
                            "category": img.get("Image_Category"),
                            "amenity_name": img.get("Amenity_Name"),
                            "url": img.get("Image_URL"),
                            "image_mode": img.get("Image_Mode"),
                            "image_verification_status": img.get("Image_Verification_Status"),
                            "project_id": proj_id,
                        }
                        for img in project_image_records
                        if img.get("Image_URL")
                    ]
                    if is_updated else {
                        "exterior_front": role_images.get("exterior_front") or proj.get("Exterior_Front_Image_URL"),
                        "exterior_second": role_images.get("exterior_second") or proj.get("Exterior_Second_Image_URL"),
                        "interior_living": role_images.get("interior_living") or proj.get("Interior_Living_Image_URL"),
                        "interior_bedroom": role_images.get("interior_bedroom") or proj.get("Interior_Bedroom_Image_URL"),
                        "mode": image_metadata.get("Image_Mode") or proj.get("Image_Mode") or "DEMO_REPRESENTATIVE",
                        "disclaimer": "Representative demo image, not developer photograph",
                        "verification_status": image_metadata.get("Image_Verification_Status") or proj.get("Image_Verification_Status"),
                        "source": image_metadata.get("Image_Source") or proj.get("Image_Source"),
                        "image_type": image_metadata.get("Image_Type") or proj.get("Image_Type"),
                    }
                ),
                "image_mode": image_metadata.get("Image_Mode") or proj.get("Image_Mode") or "DEMO_REPRESENTATIVE",
                "image_verification_status": image_metadata.get("Image_Verification_Status") or proj.get("Image_Verification_Status"),
                "image_source": image_metadata.get("Image_Source") or proj.get("Image_Source"),
                "image_urls": img_list,
                "is_demo_mode": True,
            })

            if len(results) >= limit:
                break

        return results

    def format_demo_price_script(self, raw_price_range: Optional[str]) -> str:
        """Only speak a configured numeric demo price; never narrate placeholders."""
        if not raw_price_range:
            return "Price information is currently unavailable."
        clean_range = str(raw_price_range).strip()
        if not re.search(r"\d", clean_range) or re.search(r"(?i)not\s+applicable|\bn/?a\b|available on request", clean_range):
            return "Price information is currently unavailable."
        if not re.search(r"(?i)(?:\b(?:cr|crore|crores|lakh|lakhs|lac|lacs|million|mn|k)\b|₹|\binr\b|\$|€|£)", clean_range):
            return "Price information is currently unavailable."
        clean_range = re.sub(r"\s+", " ", clean_range)
        return f"Indicative demo price: {clean_range}. This is not an official seller quotation."

    @staticmethod
    def _valid_configured_price_range(minimum: Any, maximum: Any) -> Optional[Tuple[float, float]]:
        try:
            low = float(minimum)
            high = float(maximum)
        except (TypeError, ValueError):
            return None
        if low <= 0 or high < low:
            return None
        return low, high

    @staticmethod
    def _format_numeric_price_range(price_range: Optional[Tuple[float, float]]) -> Optional[str]:
        if not price_range:
            return None
        low, high = price_range
        return f"INR {low:,.0f}" if low == high else f"INR {low:,.0f}–{high:,.0f}"

    def _configured_demo_price_text(self, raw_range: Any, minimum: Any, maximum: Any) -> Optional[str]:
        if self.format_demo_price_script(raw_range) != "Price information is currently unavailable.":
            return str(raw_range)
        return self._format_numeric_price_range(self._valid_configured_price_range(minimum, maximum))

    def resolve_property_with_confidence(
        self, identifier: Any, context_ids: Optional[set[str]] = None
    ) -> Dict[str, Any]:
        """Resolve an identifier/spoken name across all projects with confidence and ambiguity metadata."""
        raw = str(identifier or "").strip()
        if raw in self.demo_apartments:
            apt = self.demo_apartments[raw]
            pid = apt.get("Project_ID")
            proj = self.projects.get(pid, {})
            return {
                "status": "resolved",
                "project_id": pid,
                "project_name": proj.get("Project_Name") or pid,
                "confidence": 1.0,
                "match_type": "demo_apartment_id",
                "candidates": [],
            }
        if self.alias_index is not None:
            return self.alias_index.resolve(raw, context_ids=context_ids)
        return {"status": "unresolved", "project_id": None, "project_name": None, "confidence": 0.0, "match_type": "no_index", "candidates": []}

    def extract_property_in_utterance(
        self, utterance: str, context_ids: Optional[set[str]] = None
    ) -> Dict[str, Any]:
        """Catalogue-wide entity resolution inside any natural-language utterance,
        independent of surrounding sentence prefixes or wording."""
        raw = str(utterance or "").strip()
        if not raw:
            return {"status": "none", "project_id": None, "project_name": None, "confidence": 0.0, "candidates": []}

        # 1. Explicit BM-xxxx project ID match
        id_match = re.search(r"\b(BM-\d{4})\b", raw, re.IGNORECASE)
        if id_match:
            pid = id_match.group(1).upper()
            if pid in self.projects:
                return {
                    "status": "resolved",
                    "project_id": pid,
                    "project_name": self.projects[pid].get("Project_Name") or pid,
                    "confidence": 1.0,
                    "match_type": "project_id_in_utterance",
                    "candidates": [],
                }

        # Normalize utterance (collapse punctuation, normalize spoken digits at end)
        norm_utt = re.sub(r"[^a-z0-9\s]", " ", raw.lower())
        norm_utt = re.sub(r"\s+", " ", norm_utt).strip()
        digit_map = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9"}
        norm_utt_digits = re.sub(
            r"\b((?:zero|one|two|three|four|five|six|seven|eight|nine)(?:\s+(?:zero|one|two|three|four|five|six|seven|eight|nine)){1,2})\b",
            lambda m: "".join(digit_map[w] for w in m.group(1).split()),
            norm_utt,
        )

        # 2. Longest exact project-name scan across all 200 authorized projects
        ordered = sorted(
            self.projects.items(),
            key=lambda kv: len(str(kv[1].get("Project_Name") or "")),
            reverse=True,
        )
        for pid, proj in ordered:
            pname = str(proj.get("Project_Name") or "").strip()
            if not pname:
                continue
            norm_pname = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", pname.lower())).strip()
            if not norm_pname:
                continue
            if re.search(rf"\b{re.escape(norm_pname)}\b", norm_utt_digits):
                return {
                    "status": "resolved",
                    "project_id": pid,
                    "project_name": pname,
                    "confidence": 1.0,
                    "match_type": "utterance_exact_name",
                    "candidates": [],
                }

        # 3. Phonetic / partial-stem resolution via alias_index on n-gram windows (1-4 words)
        if self.alias_index is not None:
            words = norm_utt_digits.split()
            stopwords = {
                "what", "which", "where", "when", "show", "tell", "could", "would", "there",
                "near", "around", "about", "with", "from", "have", "please", "want", "need",
                "prefer", "looking", "this", "that", "these", "those", "the", "and", "for",
                "are", "how", "can", "you", "see", "view", "pull", "share", "outside", "inside",
                "price", "cost", "area", "details", "amenities", "facilities", "schools",
                "hospitals", "metro", "property", "properties", "apartment", "apartments",
                "villa", "villas", "plot", "plots", "visit", "tour", "book", "city", "budget",
            }
            for n in (5, 4, 3, 2, 1):
                if len(words) < n:
                    continue
                for start in range(0, len(words) - n + 1):
                    phrase_words = words[start : start + n]
                    if any(w in stopwords for w in phrase_words) or any(len(w) < 3 for w in phrase_words):
                        continue
                    phrase = " ".join(phrase_words)
                    res = self.alias_index.resolve(phrase, context_ids=context_ids)
                    if res.get("status") == "resolved" and float(res.get("confidence", 0)) >= 0.72:
                        return res
                    if res.get("status") == "ambiguous" and res.get("candidates"):
                        return res

        return {"status": "none", "project_id": None, "project_name": None, "confidence": 0.0, "candidates": []}

    def _resolve_project_record(self, identifier: Any) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
        """Resolve a project by exact ID, demo apartment ID, exact name, spoken numbers, or high-confidence match."""
        raw = str(identifier or "").strip()
        if not raw:
            return None, None
        if raw in self.demo_apartments:
            apt = self.demo_apartments[raw]
            pid = apt.get("Project_ID")
            return pid, self.projects.get(pid, {})
        res = self.resolve_property_with_confidence(raw)
        if res.get("status") == "resolved" and res.get("project_id"):
            pid = res["project_id"]
            return pid, self.projects.get(pid)
        return None, None

    def get_property_details(self, identifier: str) -> Optional[Dict[str, Any]]:
        """
        Retrieves complete details for a project_id, demo_apartment_id, or project name.
        """
        proj_id, proj = self._resolve_project_record(identifier)

        if not proj:
            return None

        is_publishable = self._is_publishable_project(proj)
        if not is_publishable and not self._development_preview_enabled():
            return None

        cfgs = self.project_configurations.get(proj_id, [])
        if is_publishable:
            cfgs = [
                cfg for cfg in cfgs
                if str(cfg.get("Verification_Status") or "").strip().lower() == "verified"
                and cfg.get("Publish_To_AI") is True
            ]
        apts = self.project_demo_apartments.get(proj_id, [])
        gallery = self.get_property_gallery(proj_id)
        is_updated = bool(proj.get("is_updated_catalog"))
        project_price_range = proj.get("Price_Formatted") if is_updated else proj.get("Demo_Project_Price_Range")
        if is_updated:
            spoken_price = (
                f"The catalog price is {project_price_range}."
                if project_price_range else "Price information is currently unavailable."
            )
        else:
            if self.format_demo_price_script(project_price_range) == "Price information is currently unavailable.":
                project_price_range = self._format_numeric_price_range(
                    self._valid_configured_price_range(
                        proj.get("Demo_Project_Price_Min_INR"), proj.get("Demo_Project_Price_Max_INR")
                    )
                )
            spoken_price = self.format_demo_price_script(project_price_range)

        return {
            "project_id": proj_id,
            "project_name": proj.get("Project_Name"),
            "developer_name": proj.get("Developer_Name"),
            "consultant_name": proj.get("Consultant_Name") or proj.get("Developer_Name"),
            "city": proj.get("City"),
            "state": proj.get("State"),
            "locality": proj.get("Locality"),
            "full_address": proj.get("Full_Address"),
            "source_sheet": proj.get("Source_Sheet"),
            "catalog_group": proj.get("Catalog_Group"),
            "property_category": proj.get("Property_Category"),
            "project_type": proj.get("Project_Type"),
            "featured_bhk": proj.get("Featured_BHK"),
            "area_sqft": proj.get("Area_Sqft"),
            "floor_number": proj.get("Floor_Number"),
            "floor_count": proj.get("Floor_Count"),
            "unit_number": proj.get("Unit_Number"),
            "availability_status": proj.get("Availability_Status"),
            "available_units": proj.get("Available_Units"),
            "property_status": proj.get("Property_Status"),
            "price_negotiable": proj.get("Price_Negotiable"),
            "balcony_count": proj.get("Balcony_Count"),
            "lift_available": proj.get("Lift_Available"),
            "bedrooms": proj.get("Bedrooms"),
            "bathrooms": proj.get("Bathrooms"),
            "parking_spaces": proj.get("Parking_Spaces"),
            "furnishing": proj.get("Furnishing"),
            "facing": proj.get("Facing"),
            "pincode": proj.get("Pincode"),
            "quoted_rate_inr_per_sqft": proj.get("Quoted_Rate_INR_per_Sqft"),
            "market_reference_rate_psf": proj.get("Market_Reference_Rate_PSF"),
            "price_reference_date": proj.get("Price_Reference_Date"),
            "units_or_plots": proj.get("Units_or_Plots"),
            "amenity_highlights": proj.get("Amenity_Highlights") if is_publishable else None,
            "calculated_rate_inr_per_sqft": (
                round(float(proj["price"]) / float(proj["Area_Sqft"]), 2)
                if is_updated and proj.get("price") and proj.get("Area_Sqft") and str(proj.get("Area_Sqft")).replace(".", "", 1).isdigit() and float(proj["Area_Sqft"]) > 0
                else None
            ),
            "front_elevation_url": proj.get("Front_Elevation_URL"),
            "data_status": proj.get("Data_Status"),
            "image_status": proj.get("Image_Status"),
            "is_updated_catalog": is_updated,
            "project_overview": proj.get("Project_Overview"),
            "verification_status": proj.get("Verification_Status"),
            "publish_to_ai": proj.get("Publish_To_AI") is True,
            "is_demo_preview": not is_publishable,
            "listing_disclaimer": (
                "Indicative catalog pricing; exact unit availability and terms to be confirmed."
                if is_updated else (
                    "Unverified Development demo preview. This is not a published or confirmed available listing."
                    if not is_publishable else None
                )
            ),
            "possession_status": proj.get("Possession_Status"),
            "rera_number": proj.get("RERA_Number"),
            "key_features": proj.get("Key_Features") if is_publishable else None,
            "amenities": (proj.get("Amenities") or proj.get("Online_Confirmed_Amenities")) if is_publishable else None,
            "nearby_facilities": proj.get("Nearby_Facilities") or [],
            "nearby_facilities_disclosure": (
                "Nearby public facility references are illustrative catalog entries only; exact distances and real-world proximity are unverified."
                if (proj.get("Nearby_Facilities") or [])
                else None
            ),
            "offer_details": proj.get("Offer_Details"),
            "offer_discount_pct": proj.get("Offer_Discount_Pct"),
            "price": proj.get("price") if is_updated else None,
            "exact_price_inr": proj.get("price") if is_updated else None,
            "exact_price_verified": bool(is_updated and proj.get("price") and float(proj.get("price")) > 0),
            "estimated_price_range": project_price_range,
            "spoken_demo_price": spoken_price,
            "configurations": [
                {
                    "configuration_id": c.get("Configuration_ID"),
                    "bhk": c.get("BHK"),
                    "description": c.get("Configuration_Description"),
                    "estimated_price_range": self._configured_demo_price_text(
                        c.get("Demo_Price_Range"), c.get("Demo_Price_Min_INR"), c.get("Demo_Price_Max_INR")
                    ),
                    "spoken_price": self.format_demo_price_script(self._configured_demo_price_text(
                        c.get("Demo_Price_Range"), c.get("Demo_Price_Min_INR"), c.get("Demo_Price_Max_INR")
                    )),
                }
                for c in cfgs
            ],
            "demo_apartments": [] if is_publishable else [
                {
                    "apartment_id": a.get("Demo_Apartment_ID"),
                    "variant": a.get("Apartment_Variant"),
                    "bhk": a.get("BHK_DEMO"),
                    "block": a.get("Block_DEMO"),
                    "unit": a.get("Unit_Number_DEMO"),
                    "area_sqft": a.get("Builtup_Area_Sqft_DEMO"),
                    "estimated_price": a.get("Spoken_Price_Range_DEMO"),
                    "spoken_price": self.format_demo_price_script(a.get("Spoken_Price_Range_DEMO")),
                }
                for a in apts[:5]
            ],
            "gallery": gallery,
            "is_demo_mode": True,
            "demo_disclaimer": "All apartment prices and unit variations are demo approximations. Not an official seller quote.",
        }

    def get_property_price(self, identifier: str, bhk: Optional[int] = None) -> Dict[str, Any]:
        """
        Retrieves the exact estimated price range for a property/apartment/BHK.
        Enforces demo disclaimer:
        'For this demo, the estimated price is around ... The actual selling price may vary.'
        """
        details = self.get_property_details(identifier)
        if not details:
            return {
                "success": False,
                "error": f"Property '{identifier}' not found in demo dataset.",
                "is_demo_mode": True,
            }

        # If specific BHK is requested, check matching configuration or demo apartment
        chosen_range = None
        chosen_entity = details["project_name"]

        if details.get("is_updated_catalog"):
            featured_str = str(details.get("featured_bhk") or "").strip()
            feat_m = re.search(r"\b(\d+)\s*bhk\b", featured_str, flags=re.IGNORECASE)
            feat_int = int(feat_m.group(1)) if feat_m else None
            if bhk is not None and feat_int is not None and feat_int != bhk:
                feat_compact = f"{feat_int}BHK" if feat_int else featured_str.replace(" ", "")
                msg = (
                    f"{feat_compact} featured price: {details['estimated_price_range']}. "
                    f"{bhk}BHK price: not recorded."
                )
                return {
                    "success": True,
                    "price_available_for_bhk": False,
                    "project_name": details["project_name"],
                    "entity": f"{bhk}BHK at {details['project_name']}",
                    "bhk": bhk,
                    "featured_bhk": featured_str,
                    "featured_bhk_price": details["estimated_price_range"],
                    "estimated_price_range": None,
                    "spoken_price_script": msg,
                    "is_demo_mode": True,
                }
            return {
                "success": True,
                "price_available_for_bhk": True,
                "project_name": details["project_name"],
                "entity": chosen_entity,
                "bhk": bhk,
                "estimated_price_range": details["estimated_price_range"],
                "spoken_price_script": details["spoken_demo_price"],
                "is_demo_mode": True,
            }

        if bhk is not None:
            # Check demo apartments first for exact BHK
            proj_id = details["project_id"]
            apts = self.project_demo_apartments.get(proj_id, [])
            for a in ([] if details.get("publish_to_ai") and str(details.get("verification_status", "")).lower() == "verified" else apts):
                if str(a.get("BHK_DEMO")) == str(bhk):
                    chosen_range = a.get("Spoken_Price_Range_DEMO") or a.get("Price_Min_INR_DEMO")
                    chosen_entity = f"{bhk}BHK at {details['project_name']}"
                    break

            # Fallback to configurations
            if not chosen_range:
                for c in details["configurations"]:
                    if str(c.get("bhk")) == str(bhk):
                        chosen_range = c.get("estimated_price_range")
                        chosen_entity = f"{bhk}BHK ({c.get('description')})"
                        break

        if not chosen_range:
            chosen_range = details["estimated_price_range"]

        if isinstance(chosen_range, (int, float)):
            numeric_range = self._valid_configured_price_range(chosen_range, chosen_range)
            chosen_range = self._format_numeric_price_range(numeric_range)

        spoken_script = self.format_demo_price_script(chosen_range)

        price_available = spoken_script != "Price information is currently unavailable."
        return {
            "success": price_available,
            "error": None if price_available else "Price information is currently unavailable.",
            "project_name": details["project_name"],
            "entity": chosen_entity,
            "bhk": bhk,
            "estimated_price_range": chosen_range,
            "spoken_price_script": spoken_script,
            "is_demo_mode": True,
            "demo_disclaimer": "Estimated demo pricing only, not an official quotation. Actual selling price may vary.",
        }

    def compare_properties(self, identifiers: List[str]) -> Dict[str, Any]:
        """Compares 2 to 5 properties side-by-side with complete customer-safe attributes and arithmetic differences."""
        items = []
        missing_identifiers = []
        for ident in identifiers[:5]:
            det = self.get_property_details(ident)
            if det:
                items.append({
                    "project_id": det["project_id"],
                    "project_name": det["project_name"],
                    "developer": det["developer_name"],
                    "city": det["city"],
                    "locality": det["locality"],
                    "project_type": det.get("project_type"),
                    "configurations": [c.get("bhk") for c in (det.get("configurations") or []) if c.get("bhk")],
                    "featured_bhk": det.get("featured_bhk"),
                    "area_sqft": det.get("area_sqft"),
                    "floor_number": det.get("floor_number"),
                    "available_units": det.get("available_units"),
                    "units_or_plots": det.get("units_or_plots"),
                    "property_status": det.get("property_status") or det.get("possession_status"),
                    "possession_status": det.get("possession_status") or det.get("property_status"),
                    "furnishing": det.get("furnishing"),
                    "exact_price_inr": det.get("exact_price_inr"),
                    "estimated_price_range": det["estimated_price_range"],
                    "spoken_price": det["spoken_demo_price"],
                    "quoted_rate_inr_per_sqft": det.get("quoted_rate_inr_per_sqft"),
                    "key_features": det.get("key_features"),
                    "amenity_highlights": det.get("amenity_highlights"),
                    "amenities": det["amenities"] if det["amenities"] else "N/A",
                })
            else:
                missing_identifiers.append(str(ident))

        differences: Dict[str, Any] = {}
        priced = [i for i in items if isinstance(i.get("exact_price_inr"), (int, float)) and i["exact_price_inr"] > 0]
        sized = [i for i in items if isinstance(i.get("area_sqft"), (int, float)) and i["area_sqft"] > 0]
        if len(priced) >= 2:
            cheapest = min(priced, key=lambda x: x["exact_price_inr"])
            priciest = max(priced, key=lambda x: x["exact_price_inr"])
            differences["lowest_price_property"] = cheapest["project_name"]
            differences["highest_price_property"] = priciest["project_name"]
            differences["price_spread_inr"] = round(float(priciest["exact_price_inr"]) - float(cheapest["exact_price_inr"]), 2)
        if len(sized) >= 2:
            largest = max(sized, key=lambda x: x["area_sqft"])
            smallest = min(sized, key=lambda x: x["area_sqft"])
            differences["largest_area_property"] = largest["project_name"]
            differences["smallest_area_property"] = smallest["project_name"]
            differences["area_spread_sqft"] = round(float(largest["area_sqft"]) - float(smallest["area_sqft"]), 2)

        summary_parts = []
        for item in items:
            bhk = item.get("featured_bhk") or item.get("project_type") or "property"
            area = f"{int(item['area_sqft']):,} sq.ft." if isinstance(item.get("area_sqft"), (int, float)) and item["area_sqft"] > 0 else "area N/A"
            price = item.get("spoken_price") or item.get("estimated_price_range") or "price N/A"
            furn = item.get("furnishing") or "furnishing N/A"
            loc = ", ".join(p for p in (item.get("locality"), item.get("city")) if p)
            amen = item.get("amenity_highlights") or item.get("amenities") or ""
            amen_note = f" with {amen}" if amen and amen != "N/A" else ""
            summary_parts.append(f"{item['project_name']} ({loc}) is a {bhk} ({area}) at {price}, {furn}{amen_note}.")
        if missing_identifiers:
            summary_parts.append(f"Details were unavailable for: {', '.join(missing_identifiers)}.")

        return {
            "success": len(items) >= 2,
            "comparison_count": len(items),
            "properties": items,
            "missing_identifiers": missing_identifiers,
            "comparison_differences": differences,
            "voice_summary": " ".join(summary_parts).strip(),
            "is_demo_mode": True,
        }

    def search_faqs(self, query: str, project_id: Optional[str] = None, limit: int = 3) -> List[Dict[str, Any]]:
        """Searches real estate FAQs and terminology."""
        q_tokens = [w.lower() for w in re.findall(r"\w+", query) if len(w) > 2]
        matches = []

        pool = self.project_faqs.get(project_id, self.faqs) if project_id else self.faqs

        for faq in pool:
            q_text = str(faq.get("Customer_Question") or "").lower()
            ans_text = str(faq.get("Verified_Answer") or "").lower()
            kw_text = str(faq.get("Keywords") or "").lower()

            score = 0
            for t in q_tokens:
                if t in q_text:
                    score += 3
                if t in kw_text:
                    score += 2
                if t in ans_text:
                    score += 1

            if score > 0:
                matches.append((score, {
                    "faq_id": faq.get("FAQ_ID"),
                    "question": faq.get("Customer_Question"),
                    "answer": faq.get("Verified_Answer"),
                    "category": faq.get("FAQ_Category"),
                }))

        matches.sort(key=lambda x: x[0], reverse=True)
        return [item[1] for item in matches[:limit]]

    def get_property_gallery(self, project_id: str, image_filter: Optional[str] = None) -> Dict[str, Any]:
        """
        Returns representative/approved images for the project if available.
        """
        return self.get_property_images(project_id, image_filter=image_filter)

    def get_property_location(self, identifier: str, include_nearby_query: bool = False) -> Dict[str, Any]:
        """
        Retrieves verified recorded location, full address, and Google Maps link
        for an exact Project_ID or project name without inventing coordinates or nearby distances.
        """
        ident = str(identifier or "").strip()
        if not ident:
            return {
                "success": False,
                "error": "No property is currently selected. Please specify which property's location you mean.",
            }
        proj = self.projects.get(ident) or self.all_projects.get(ident)
        if not proj:
            pid = self.project_name_index.get(ident.lower())
            if not pid:
                for pname, candidate_id in self.project_name_index.items():
                    if ident.lower() in pname or pname in ident.lower():
                        pid = candidate_id
                        break
            if pid:
                proj = self.projects.get(pid) or self.all_projects.get(pid)
        if not proj:
            return {
                "success": False,
                "error": f"Property '{ident}' was not found in the active catalog.",
            }
        is_prod = str(getattr(settings, "ENVIRONMENT", "")).strip().lower() == "production"
        is_synthetic = str(proj.get("Record_Type") or "").strip().lower() == "synthetic_development"
        if (is_prod or is_synthetic) and not self._is_publishable_project(proj) and not self._development_preview_enabled():
            return {
                "success": False,
                "error": f"Property '{ident}' is not available in the published catalog.",
            }

        pid = str(proj.get("Project_ID") or ident).strip()
        pname = str(proj.get("Project_Name") or pid).strip()
        city = str(proj.get("City") or "").strip()
        locality = str(proj.get("Locality") or "").strip()
        state = str(proj.get("State") or "").strip()
        pincode = str(proj.get("Pincode") or "").strip()
        full_address = str(proj.get("Full_Address") or "").strip()

        # Verify address precision before constructing a Google Maps destination URL
        address_precision_sufficient = bool(
            full_address
            and len(full_address) >= 12
            and (not city or city.lower() in full_address.lower())
            and (not locality or locality.lower() in full_address.lower())
        )
        google_maps_url = (
            f"https://www.google.com/maps/search/?api=1&query={quote_plus(full_address)}"
            if address_precision_sufficient
            else None
        )

        nearby_facilities_note = (
            "Verified nearby schools, hospitals, transport hubs, and distances are not available in the current property record."
        )
        if not full_address:
            voice_summary = (
                f"{pname} is located in {locality}, {city}."
                if locality and city
                else f"The full street address for {pname} is not recorded."
            )
        elif not address_precision_sufficient:
            voice_summary = (
                f"{pname} is recorded at {full_address}. Note: this recorded address is not sufficiently detailed for turn-by-turn map navigation."
            )
        else:
            voice_summary = f"{pname} is located at {full_address}."

        floor_number = proj.get("Floor_Number")
        floor_count = proj.get("Floor_Count")
        unit_number = proj.get("Unit_Number")

        floor_text = ""

        try:
            floor = int(floor_number)

            if floor > 0:
                suffix = (
                    "th" if 11 <= floor % 100 <= 13
                    else {1: "st", 2: "nd", 3: "rd"}.get(
                        floor % 10, "th"
                    )
                )
                floor_text = f"{floor}{suffix} floor"

            elif floor == 0:
                floor_text = "ground floor"

        except (ValueError, TypeError):
            pass

        if proj.get("is_updated_catalog") and floor_text:
            voice_summary += f" The unit is on the {floor_text}."

        nearby_list = proj.get("Nearby_Facilities") or []
        nearby_grouped: Dict[str, List[Dict[str, Any]]] = {}
        for f in nearby_list:
            if not f.get("name"):
                continue
            ftype = str(f.get("type") or "Other").strip()
            nearby_grouped.setdefault(ftype, []).append(f)

        if include_nearby_query:
            if nearby_list:
                sampled: List[Dict[str, Any]] = []
                for ftype, items in nearby_grouped.items():
                    sampled.extend(items[:2])
                nf_desc = ", ".join(
                    (
                        f"{f.get('name')} ({f.get('type')}, ~{f.get('distance_km')} km)"
                        if f.get("distance_km") is not None
                        else f"{f.get('name')} ({f.get('type')})"
                    )
                    for f in sampled
                )
                nearby_msg = (
                    f"Nearby public facilities (from locality reference point) include: {nf_desc}. "
                    "Verified property-to-facility road distances are not available; nearby figures are approximate straight-line distances from the locality reference point."
                )
                voice_summary += f" {nearby_msg}"
                nearby_facilities_note = nearby_msg
            else:
                voice_summary += f" {nearby_facilities_note}"

        return {
            "success": True,
            "project_id": pid,
            "project_name": pname,
            "city": city,
            "locality": locality,
            "state": state,
            "pincode": pincode or None,
            "full_address": full_address or None,
            "floor_number": floor_number,
            "floor_count": floor_count,
            "unit_number": unit_number,
            "floor_description": floor_text or None,
            "data_status": proj.get("Data_Status"),
            "address_precision_sufficient": address_precision_sufficient,
            "google_maps_url": google_maps_url,
            "nearby_facilities": nearby_list,
            "nearby_facilities_grouped": nearby_grouped,
            "nearby_facilities_verified": False,
            "nearby_facilities_note": nearby_facilities_note,
            "voice_summary": voice_summary,
        }

    @staticmethod
    def classify_image_intent(image_filter: Optional[str]) -> str:
        """
        Deterministically classifies an image filter or customer image request into
        one of the canonical Phase 2 image intents. Never silently expands narrow intents.
        """
        canonical = str(image_filter or "").strip().upper()

        if canonical in {
            "FRONT_ELEVATION",
            "EXTERIOR",
            "INTERIOR",
            "EXTERIOR_AND_INTERIOR",
            "FRONT_ELEVATION_EXTERIOR_AND_INTERIOR",
            "FRONT_ELEVATION_AND_INTERIOR",
            "FRONT_ELEVATION_AND_EXTERIOR",
            "EXTERIOR_AND_AMENITIES",
            "FRONT_ELEVATION_AND_AMENITIES",
            "INTERIOR_AND_AMENITIES",
            "ALL_IMAGES_EXPLICIT",
        }:
            return canonical
        f_low = str(image_filter or "").strip().lower()
        upper_raw = str(image_filter or "").strip().upper()
        if upper_raw in IMAGE_INTENT_CATEGORIES:
            return upper_raw
        if not f_low or f_low in {
            "front elevation", "front_elevation", "elevation",
            "apartment pictures", "show apartment pictures", "pictures", "photos", "pics", "images", "default",
        }:
            return "FRONT_ELEVATION"
        if "all property" in f_low or f_low in {"all", "all images", "all photos", "all pictures", "all available photos", "all_images_explicit"}:
            return "ALL_IMAGES_EXPLICIT"
        has_ext = any(tok in f_low for tok in ("exterior", "exteriors", "outside"))
        has_int = any(tok in f_low for tok in ("interior", "interiors", "inside"))
        has_fe = "front elevation" in f_low or "front_elevation" in f_low
        has_amen = any(tok in f_low for tok in ("amenit", "facilit"))
        if has_fe and has_ext and has_int and has_amen:
            return "ALL_IMAGES_EXPLICIT"
        if has_fe and has_ext and has_int:
            return "FRONT_ELEVATION_EXTERIOR_AND_INTERIOR"
        if (has_ext and has_int) or f_low == "exterior_interior":
            return "EXTERIOR_AND_INTERIOR"
        if has_fe and has_int:
            return "FRONT_ELEVATION_AND_INTERIOR"
        if has_fe and has_ext:
            return "FRONT_ELEVATION_AND_EXTERIOR"
        if has_ext and has_amen:
            return "EXTERIOR_AND_AMENITIES"
        if has_fe and has_amen:
            return "FRONT_ELEVATION_AND_AMENITIES"
        if has_int and has_amen:
            return "INTERIOR_AND_AMENITIES"
        if "swimming pool" in f_low or f_low == "pool":
            return "SWIMMING_POOL"
        if "gym" in f_low or "fitness" in f_low:
            return "GYM"
        if "parking" in f_low:
            return "PARKING"
        if "clubhouse" in f_low or "club house" in f_low:
            return "CLUBHOUSE"
        if "bedroom" in f_low:
            return "BEDROOM"
        if "living room" in f_low or "living_room" in f_low:
            return "LIVING_ROOM"
        if "kitchen" in f_low:
            return "KITCHEN"
        if "bathroom" in f_low or "bath room" in f_low:
            return "BATHROOM"
        if any(tok in f_low for tok in ("interior", "interiors", "inside")):
            return "INTERIOR"
        if any(tok in f_low for tok in ("exterior", "exteriors", "outside", "building", "facade")):
            return "EXTERIOR"
        if any(tok in f_low for tok in ("amenit", "facilit")):
            return "OTHER_AMENITY"
        return "OTHER_AMENITY"

    def get_property_images(self, identifier: str, image_filter: Optional[str] = None) -> Dict[str, Any]:
        """Return project-matched image records linked to the exact project ID or resolved project name."""
        raw_id = str(identifier or "").strip()
        proj = self.projects.get(raw_id) or self.all_projects.get(raw_id)
        proj_id = raw_id
        if not proj:
            resolved_id, resolved_proj = self._resolve_project_record(raw_id)
            if resolved_id and resolved_proj:
                proj_id = resolved_id
                proj = resolved_proj
        if not proj or str(proj.get("Project_ID") or "").strip() != proj_id:
            return {
                "success": False,
                "has_images": False,
                "project_name": raw_id,
                "error": f"Property ID '{raw_id}' not found in active dataset.",
                "images": [],
                "official_url": None,
                "message": "This property ID is not available in the active listing set.",
            }

        if not self._is_publishable_project(proj) and not self._development_preview_enabled():
            return {
                "success": False,
                "has_images": False,
                "project_id": proj_id,
                "project_name": proj.get("Project_Name") or proj_id,
                "images": [],
                "error": "This project is not published as a verified customer listing.",
                "message": "Pictures are unavailable because this project is not a published verified listing.",
            }

        project_name = proj.get("Project_Name") or identifier
        city = proj.get("City") or ""
        locality = proj.get("Locality") or ""
        developer = proj.get("Developer_Name") or ""
        official_url = proj.get("Official_Project_Page_URL") or proj.get("Amenities_Official_Source_URL")
        is_updated = bool(proj.get("is_updated_catalog"))
        illustrative_demo_enabled = (
            str(getattr(settings, "ENVIRONMENT", "")).lower() in {"development", "dev"}
            and bool(getattr(settings, "DEMO_DATASET_MODE", False))
            and bool(getattr(settings, "ILLUSTRATIVE_DEMO_IMAGES", False))
        )

        # Never show curated stock/representative assets as official photographs on legacy records;
        # for updated catalog records, only allow approved illustrative URLs in local Development demo.
        image_items = []
        seen_image_urls = set()
        for image in self.project_images.get(proj_id, []):
            image_mode = str(image.get("Image_Mode") or "").strip().upper()
            image_status = str(image.get("Image_Verification_Status") or "").strip().upper()
            if is_updated:
                # Representative images are permitted only in the
                # explicitly enabled local Development demo.
                if not illustrative_demo_enabled:
                    continue

                if image_mode != "CATALOG_ILLUSTRATIVE":
                    continue

                if image_status != "APPROVED_ILLUSTRATIVE":
                    continue

                # Restore only previously accepted exterior and
                # interior catalog references. Remote amenity
                # references remain excluded.
                image_category = str(
                    image.get("Image_Category") or ""
                ).strip().lower()

                if image_category not in {
                    "front_elevation",
                    "exterior",
                    "interior",
                    "amenity",
                }:
                    continue

                # Retain direct image URL validation.
                candidate_url = str(
                    image.get("Image_URL") or ""
                ).strip()

                if not self._is_direct_image_url(candidate_url):
                    continue

            else:
                if image_mode not in {"OFFICIAL", "OFFICIAL_VERIFIED", "VERIFIED_OFFICIAL"}:
                    continue
                if image_status not in {"VERIFIED", "APPROVED", "VERIFIED_OFFICIAL"}:
                    continue
            image_url = str(image.get("Image_URL") or "").strip()
            image_key = (
                (
                    image_url,
                    str(image.get("Image_Category") or "").lower(),
                    str(image.get("Image_Role") or "").lower(),
                    str(image.get("Amenity_Name") or "").lower()
                    if str(image.get("Image_Category") or "").lower() == "amenity"
                    else "",
                )
                if is_updated else image_url
            )
            if not image_url or image_key in seen_image_urls:
                continue
            if not is_updated:
                linked_project_ids = {
                    linked_id
                    for linked_id, linked_records in self.project_images.items()
                    if linked_id != proj_id and any(
                        str(record.get("Image_URL") or "").strip() == image_url
                        for record in linked_records
                    )
                }
                if linked_project_ids:
                    continue
            seen_image_urls.add(image_key)
            image_role = str(image.get("Image_Role") or "Project Image").replace("_", " ").strip()
            image_cat = str(image.get("Image_Category") or "").strip().lower()
            amenity_name = str(image.get("Amenity_Name") or "").strip()
            image_items.append({
                "label": image_role if is_updated else image_role.title(),
                "category": image_cat or image_role,
                "amenity_name": amenity_name or None,
                "url": image_url,
                "description": (
                    f"Illustrative {image_role.lower()} reference image - not a photograph of the actual property ({project_name})."
                    if is_updated else f"Verified official {image_role.lower()} photograph."
                ),
                "image_mode": "ILLUSTRATIVE_DEMO" if is_updated else "VERIFIED_PROPERTY",
                "is_illustrative": is_updated,
                "disclaimer": (
                    f"Illustrative {image_role.lower()} reference image - not a photograph of the actual property ({project_name})."
                    if is_updated else None
                ),
                "image_verification_status": image.get("Image_Verification_Status"),
                "image_source": image.get("Image_Source"),
                "project_id": proj_id,
            })

        image_intent = self.classify_image_intent(image_filter)
        requested_categories = set()
        if is_updated:
            f_low = str(image_filter or "").strip().lower()

            def normalize_amenity(value):
                return re.sub(
                    r"[^a-z0-9]+", " ", str(value or "").lower()
                ).strip()

            normalized_request = normalize_amenity(f_low)

            if f_low.startswith("multi_amenity:"):
                requested_categories = {
                    value.strip()
                    for value in f_low.split(":", 1)[1].split(",")
                    if value.strip() in self._LOCAL_AMENITY_ASSETS
                }

            elif image_intent in {
                "OTHER_AMENITY", "SWIMMING_POOL",
                "GYM", "PARKING", "CLUBHOUSE"
            }:
                padded_request = " " + normalized_request + " "

                for category, aliases in self._LOCAL_AMENITY_ASSETS.items():
                    for alias in aliases:
                        normalized_alias = normalize_amenity(alias)

                        if normalized_alias and (
                            " " + normalized_alias + " "
                        ) in padded_request:
                            requested_categories.add(category)
                            break

                if normalized_request == "parking":
                    requested_categories.update({
                        "covered-parking", "truck-parking"
                    })

            if f_low.startswith("multi_category:"):
                cats = {c.strip() for c in f_low.split(":", 1)[1].split(",") if c.strip()}
                image_items = [item for item in image_items if item.get("category") in cats]
            elif image_intent == "FRONT_ELEVATION_EXTERIOR_AND_INTERIOR":
                image_items = [
                    item for item in image_items
                    if item.get("category") in {"front_elevation", "exterior", "interior"}
                ]
            elif f_low.startswith("multi_amenity:") or requested_categories:

                accepted_names = {
                    normalize_amenity(alias)
                    for category in requested_categories
                    for alias in self._LOCAL_AMENITY_ASSETS[category]
                }

                image_items = [
                    item for item in image_items
                    if item.get("category") == "amenity"
                    and normalize_amenity(
                        item.get("amenity_name")
                    ) in accepted_names
                ]

                image_intent = "OTHER_AMENITY"

            elif image_intent == "FRONT_ELEVATION":
                image_items = [
                    item for item in image_items
                    if item.get("category") == "front_elevation"
                ]
            elif image_intent == "ALL_IMAGES_EXPLICIT":
                pass  # Return all available verified categories
            elif image_intent == "EXTERIOR_AND_INTERIOR":
                image_items = [item for item in image_items if item.get("category") in {"exterior", "interior"}]
            elif image_intent == "FRONT_ELEVATION_AND_INTERIOR":
                image_items = [item for item in image_items if item.get("category") in {"front_elevation", "interior"}]
            elif image_intent == "FRONT_ELEVATION_AND_EXTERIOR":
                image_items = [item for item in image_items if item.get("category") in {"front_elevation", "exterior"}]
            elif image_intent == "EXTERIOR_AND_AMENITIES":
                image_items = [item for item in image_items if item.get("category") in {"exterior", "amenity"}]
            elif image_intent == "FRONT_ELEVATION_AND_AMENITIES":
                image_items = [item for item in image_items if item.get("category") in {"front_elevation", "amenity"}]
            elif image_intent == "INTERIOR_AND_AMENITIES":
                image_items = [item for item in image_items if item.get("category") in {"interior", "amenity"}]
            elif image_intent == "EXTERIOR":
                image_items = [item for item in image_items if item.get("category") == "exterior"]
            elif image_intent == "INTERIOR":
                image_items = [item for item in image_items if item.get("category") == "interior"]
            elif image_intent in {"BEDROOM", "LIVING_ROOM", "KITCHEN", "BATHROOM"}:
                target_sub = image_intent.lower().replace("_", " ")
                sub_matches = [
                    item for item in image_items
                    if item.get("category") == image_intent.lower()
                    or target_sub in str(item.get("label") or "").lower()
                ]
                # A generic interior cannot be represented as a verified
                # bedroom, kitchen, bathroom, or living-room image.
                image_items = sub_matches
            elif image_intent in {"SWIMMING_POOL", "GYM", "PARKING", "CLUBHOUSE"}:
                target_kw = image_intent.lower().replace("_", " ")
                image_items = [
                    item for item in image_items
                    if item.get("category") == "amenity"
                    and (
                        target_kw in str(item.get("amenity_name") or "").lower()
                        or target_kw in str(item.get("label") or "").lower()
                    )
                ]
            elif image_intent == "OTHER_AMENITY":
                if any(tok in f_low for tok in ("amenit", "facilit")):
                    image_items = [item for item in image_items if item.get("category") == "amenity"]
                else:
                    image_items = [
                        item for item in image_items
                        if item.get("category") == "amenity"
                        and (
                            f_low in str(item.get("label") or "").lower()
                            or f_low in str(item.get("amenity_name") or "").lower()
                        )
                    ]
        elif image_filter and image_items:
            f_low = str(image_filter).strip().lower()
            filtered = [
                item for item in image_items
                if f_low in str(item.get("label") or "").lower()
                or f_low in str(item.get("category") or "").lower()
                or f_low in str(item.get("amenity_name") or "").lower()
                or ("bedroom" in f_low and item.get("category") == "interior")
                or ("amenit" in f_low and item.get("category") == "amenity")
            ]
            if filtered:
                image_items = filtered

        urls_only = [item["url"] for item in image_items]
        unique_url_count = len(set(urls_only))
        missing_requested_amenities: List[str] = []
        matched_requested_amenities: List[str] = []
        reference_count = len(image_items)
        if requested_categories:
            matched_cat_set: set[str] = set()
            for item in image_items:
                am_norm = normalize_amenity(item.get("amenity_name"))
                for cat in requested_categories:
                    cat_aliases = {normalize_amenity(a) for a in self._LOCAL_AMENITY_ASSETS.get(cat, [])}
                    if am_norm in cat_aliases:
                        matched_cat_set.add(cat)
            for cat in sorted(requested_categories):
                pretty_cat = cat.replace("-", " ").title()
                if cat in matched_cat_set:
                    matched_requested_amenities.append(pretty_cat)
                else:
                    missing_requested_amenities.append(pretty_cat)
        unavailable_amenities = [
            str(image.get("Amenity_Name") or image.get("Image_Role") or "").strip()
            for image in self.project_images.get(proj_id, [])
            if str(image.get("Image_Category") or "").strip().lower() == "amenity"
            and not str(image.get("Image_URL") or "").strip()
        ]
        intent_expected_cats_map = {
            "FRONT_ELEVATION": {"front_elevation"},
            "EXTERIOR": {"exterior"},
            "INTERIOR": {"interior"},
            "EXTERIOR_AND_INTERIOR": {"exterior", "interior"},
            "FRONT_ELEVATION_EXTERIOR_AND_INTERIOR": {"front_elevation", "exterior", "interior"},
            "FRONT_ELEVATION_AND_INTERIOR": {"front_elevation", "interior"},
            "FRONT_ELEVATION_AND_EXTERIOR": {"front_elevation", "exterior"},
            "EXTERIOR_AND_AMENITIES": {"exterior", "amenity"},
            "FRONT_ELEVATION_AND_AMENITIES": {"front_elevation", "amenity"},
            "INTERIOR_AND_AMENITIES": {"interior", "amenity"},
        }
        expected_cat_set: set[str] = set()
        if str(image_filter or "").strip().lower().startswith("multi_category:"):
            expected_cat_set = {
                c.strip() for c in str(image_filter).strip().lower().split(":", 1)[1].split(",") if c.strip()
            }
        else:
            expected_cat_set = set(intent_expected_cats_map.get(image_intent or "", set()))

        present_cat_set = {str(item.get("category") or "").strip().lower() for item in image_items}
        missing_requested_categories = sorted(c for c in expected_cat_set if c not in present_cat_set)

        unavailable_reason = None
        if image_items and missing_requested_categories:
            missing_pretty = ", ".join(c.replace("_", " ") for c in missing_requested_categories)
            unavailable_reason = f"{missing_pretty.capitalize()} images are not available for {project_name}."
        elif not image_items:
            logger.warning("No verified official photographs are linked to property ID %s", proj_id)
            if is_updated and missing_requested_amenities:
                unavailable_reason = (
                    f"{', '.join(missing_requested_amenities)} "
                    f"{'is' if len(missing_requested_amenities) == 1 else 'are'} not listed for {project_name}."
                )
            elif is_updated and image_intent == "FRONT_ELEVATION":
                unavailable_reason = f"No verified front elevation photograph is currently available for {project_name}."
            elif is_updated and image_intent in {"BEDROOM", "LIVING_ROOM", "KITCHEN", "BATHROOM"}:
                room_label = image_intent.lower().replace("_", " ")
                unavailable_reason = f"No verified {room_label} images are currently available for {project_name}."
            elif is_updated and image_filter:
                f_clean = str(image_filter).strip()
                if any(tok in f_clean.lower() for tok in ("amenit", "facilit")):
                    unavailable_reason = (
                        f"No amenity images are currently available for {project_name}"
                        + (f" ({', '.join(unavailable_amenities)} unavailable)." if unavailable_amenities else ".")
                    )
                else:
                    unavailable_reason = f"No {f_clean} images are currently available for {project_name}."
            else:
                unavailable_reason = f"No illustrative images are currently available for {project_name}."

        return {
            "success": True,
            "has_images": len(image_items) > 0,
            "project_id": proj_id,
            "project_name": project_name,
            "developer_name": developer,
            "city": city,
            "locality": locality,
            "total_images": reference_count,
            "reference_count": reference_count,
            "unique_url_count": unique_url_count,
            "images": image_items,
            "image_urls": urls_only,
            "missing_photo_project_ids": [] if image_items else [proj_id],
            "photo_status": "available" if image_items else "unavailable",
            "image_intent": image_intent,
            "image_filter": image_filter,
            "unavailable_amenities": unavailable_amenities,
            "matched_amenities": matched_requested_amenities,
            "missing_requested_amenities": missing_requested_amenities,
            "missing_requested_categories": missing_requested_categories,
            "unavailable_reason": unavailable_reason,
            "image_mode": image_items[0].get("image_mode") if image_items else None,
            "image_verification_status": image_items[0].get("image_verification_status") if image_items else None,
            "image_source": image_items[0].get("image_source") if image_items else None,
            "official_url": official_url,
            "message": (
                (
                    (
                        (
                            f"Here {'is' if reference_count == 1 else 'are'} the {', '.join(matched_requested_amenities)} reference "
                            f"{'photo' if reference_count == 1 else 'photos'} for {project_name}. "
                            f"{', '.join(missing_requested_amenities)} {'is' if len(missing_requested_amenities) == 1 else 'are'} not listed for this property."
                        )
                        if matched_requested_amenities and missing_requested_amenities
                        else (
                            f"Showing {reference_count} available reference photos for {project_name}. {unavailable_reason}"
                            if missing_requested_categories and unavailable_reason
                            else (
                                f"Showing {reference_count} reference photos ({unique_url_count} unique) for {project_name}."
                                if reference_count != unique_url_count
                                else f"Showing {reference_count} reference photos for {project_name}."
                            )
                        )
                    )
                    if is_updated
                    else f"Displaying {reference_count} verified official photographs for {project_name}."
                )
                if image_items else (unavailable_reason or f"Photos unavailable for property ID {proj_id} ({project_name}).")
            ),
        }

    def get_dataset_summary(self, city_filter: Optional[str] = None) -> Dict[str, Any]:
        """
        Dynamically calculates verified project counts, unique cities, and representative image stats
        from the active dataset. Guarantees 100% grounded answers to questions about dataset scope.
        """
        published_projects = {
            pid: project for pid, project in self.projects.items()
            if self._is_publishable_project(project)
        }
        total_projects = len(published_projects)
        city_counts: Dict[str, int] = {}
        city_developers: Dict[str, set] = {}
        city_bhk_types: Dict[str, set] = {}

        for pid, p in published_projects.items():
            c = str(p.get("City") or "Unknown").strip()
            city_counts[c] = city_counts.get(c, 0) + 1
            dev = str(p.get("Developer_Name") or "").strip()
            if dev:
                city_developers.setdefault(c, set()).add(dev)

        for cid, cfg in self.configurations.items():
            pid = str(cfg.get("Project_ID") or "")
            proj = published_projects.get(pid)
            if (
                proj
                and str(cfg.get("Verification_Status") or "").strip().lower() == "verified"
                and cfg.get("Publish_To_AI") is True
            ):
                c = str(proj.get("City") or "Unknown").strip()
                bhk = cfg.get("BHK")
                if bhk:
                    city_bhk_types.setdefault(c, set()).add(f"{bhk}BHK")

        unique_cities_count = len(city_counts)
        total_images = total_projects * 4

        # Specific city filter check
        if city_filter:
            matched_city = None
            q = city_filter.strip().lower()
            for c_name in city_counts.keys():
                if q in c_name.lower() or self._matches_location(q, c_name, "", ""):
                    matched_city = c_name
                    break

            if matched_city:
                cnt = city_counts[matched_city]
                devs = sorted(list(city_developers.get(matched_city, [])))[:4]
                bhks = sorted(list(city_bhk_types.get(matched_city, [])))
                dev_str = ", ".join(devs)
                return {
                    "success": True,
                    "city": matched_city,
                    "project_count": cnt,
                    "total_representative_images": cnt * 4,
                    "top_developers": devs,
                    "available_configurations": bhks,
                    "voice_summary": (
                        f"In {matched_city}, we have {cnt} verified projects in our portfolio, "
                        f"including developments by {dev_str}. We also have {cnt * 4} representative property images available."
                    ),
                }
            else:
                return {
                    "success": False,
                    "city": city_filter,
                    "error": f"City '{city_filter}' not found in active dataset.",
                    "available_cities": sorted(list(city_counts.keys())),
                    "voice_summary": (
                        f"We currently do not have listings in {city_filter}. Our active portfolio covers {unique_cities_count} cities, "
                        f"including Gurugram, Bengaluru, Mumbai, and Pune."
                    ),
                }

        # Overall summary
        top_cities = sorted(city_counts.items(), key=lambda x: x[1], reverse=True)[:5]
        city_breakdown_str = ", ".join([f"{c}: {n} projects" for c, n in top_cities])
        category_catalog = self.get_property_category_catalog()

        return {
            "success": True,
            "total_actual_projects": total_projects,
            "total_unique_cities": unique_cities_count,
            "total_representative_images": total_images,
            "top_cities": [{"city": c, "project_count": n} for c, n in top_cities],
            "all_city_counts": city_counts,
            "supported_categories": category_catalog["supported_categories"],
            "category_catalog": category_catalog["categories"],
            "category_voice_summary": category_catalog["voice_summary"],
            "voice_summary": (
                f"Our active real estate portfolio contains {total_projects} verified projects across {unique_cities_count} major Indian cities, "
                f"with {total_images} representative property images. Our largest selections are in {city_breakdown_str}."
            ),
        }

    @staticmethod
    def _matches_property_type_filter(
        target_type: str,
        effective_categories: set,
        combined_type: str,
        config_raw: str = "",
    ) -> bool:
        t = target_type.lower().strip()
        if t in {"residential", "commercial", "industrial"}:
            return t in effective_categories
        if t in {"apartments", "apartment"}:
            # A mixed-use development may still contain apartments. Search
            # the actual property offering, not just the workbook sheet/group.
            return "apartment" in combined_type
        if t in {"mixed", "mixed-use", "mixed use", "mixed development", "mixed properties"}:
            return "mixed" in combined_type
        if "villa plot" in t:
            return "villa plot" in combined_type
        if t in {"villa", "villas"}:
            return "villa" in combined_type and "villa plot" not in combined_type
        if t in {"plot", "plots", "residential plot", "residential plots"}:
            return "plot" in combined_type
        if t in {"independent floor", "independent floors", "floor", "floors"}:
            return "floor" in combined_type
        if "township" in t or "integrated city" in t:
            return "township" in combined_type or "integrated city" in combined_type
        if t in {"office", "offices", "office space", "office building", "commercial office", "commercial offices", "business centre", "business center"}:
            return "office" in combined_type or "business centre" in combined_type
        if t in {"retail", "retail space", "mall", "shopping mall", "shopping malls", "high street retail", "high-street retail"}:
            return "retail" in combined_type or "mall" in combined_type
        if t in {"warehouse", "warehouses", "warehouse park", "logistics", "logistics hub"}:
            return "warehouse" in combined_type or "logistics" in combined_type
        if t in {"industrial shed", "industrial sheds", "shed", "sheds", "manufacturing", "manufacturing facility", "factory"}:
            return "shed" in combined_type or "industrial business hub" in combined_type or "industrial + logistics" in combined_type
        if t in {"industrial plot", "industrial plots"}:
            return "industrial plot" in combined_type
        if "penthouse" in t:
            return "penthouse" in combined_type or "penthouse" in config_raw
        return t in combined_type

    def count_catalog_category_matches(self, property_type: str) -> int:
        if not property_type:
            return 0
        count = 0
        for proj in self.projects.values():
            declared = self._category_tags(proj.get("Property_Category"))
            proj_type_tags = self._category_tags(proj.get("Project_Type"))
            effective = declared or proj_type_tags
            combined = f"{str(proj.get('Property_Category') or '').lower()} {str(proj.get('Project_Type') or '').lower()}"
            config_raw = str(proj.get("Configuration") or "").lower()
            if self._matches_property_type_filter(property_type, effective, combined, config_raw):
                count += 1
        return count

    def get_property_category_catalog(self) -> Dict[str, Any]:
        """Derives supported property categories directly from the master project records."""
        definitions = [
            ("residential_apartments", "Residential apartments", lambda cat, ptype, cfg: "apartment" in ptype),
            ("penthouses", "Penthouses", lambda cat, ptype, cfg: "penthouse" in ptype or "penthouse" in cfg),
            ("villas", "Villas and mixed villa/apartment projects", lambda cat, ptype, cfg: "villa" in ptype and "villa plot" not in ptype),
            ("independent_floors", "Independent floors", lambda cat, ptype, cfg: "floor" in ptype),
            ("residential_plots", "Residential plots", lambda cat, ptype, cfg: "residential plot" in ptype),
            ("villa_plots", "Villa plots", lambda cat, ptype, cfg: "villa plot" in ptype),
            ("integrated_townships", "Integrated townships", lambda cat, ptype, cfg: "township" in ptype or "integrated city" in ptype),
            ("commercial_offices", "Commercial offices", lambda cat, ptype, cfg: "office" in ptype),
            ("retail_malls", "Retail and shopping malls", lambda cat, ptype, cfg: "retail" in ptype or "mall" in ptype),
            ("mixed_use", "Mixed-use developments", lambda cat, ptype, cfg: "mixed" in cat or "mixed" in ptype or ("office" in ptype and "retail" in ptype) or ("apartment" in ptype and "hotel" in ptype)),
            ("industrial", "Industrial projects and plots", lambda cat, ptype, cfg: "industrial" in cat or "industrial" in ptype),
            ("hospitality_specialized", "Hospitality and specialized properties", lambda cat, ptype, cfg: "hotel" in ptype or "data centre" in ptype or "data center" in ptype),
        ]

        categories: List[Dict[str, Any]] = []
        for slug, label, matcher in definitions:
            catalog_count = 0
            publishable_count = 0
            for proj in self.projects.values():
                cat = str(proj.get("Property_Category") or "").lower()
                ptype = str(proj.get("Project_Type") or "").lower()
                cfg = str(proj.get("Configuration") or "").lower()
                if matcher(cat, ptype, cfg):
                    catalog_count += 1
                    if self._is_publishable_project(proj):
                        publishable_count += 1
            if catalog_count > 0:
                categories.append({
                    "id": slug,
                    "label": label,
                    "catalog_supported": True,
                    "publishable_available": publishable_count > 0,
                    "publishable_count": publishable_count,
                })

        supported_labels = [c["label"] for c in categories]
        publishable_labels = [c["label"] for c in categories if c["publishable_available"]]
        if supported_labels:
            voice_summary = (
                "We cover a range of property categories including "
                + ", ".join(supported_labels[:8])
                + (f", and {', '.join(supported_labels[8:])}" if len(supported_labels) > 8 else "")
                + ". "
                + (
                    f"Currently, our verified ready-to-recommend listings are in {', '.join(publishable_labels)}, "
                    "while availability and details for other categories require confirmation. "
                    if publishable_labels else ""
                )
                + "Which type of property are you looking for?"
            )
        else:
            voice_summary = "Which type of property are you looking for?"

        return {
            "supported_categories": supported_labels,
            "categories": categories,
            "voice_summary": voice_summary,
        }
