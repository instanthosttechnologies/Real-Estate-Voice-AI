# Phase 8 — Autonomous Internal Conversation Testing, Answer Verification & Intelligence Optimization Report

**Date:** December 10, 2026  
**Workspace:** `D:\Brain Magic\RealEstate_Agentic_Voice_AI_Development` (branch `main`)  
**Protected Baseline Preserved:** `D:\Brain Magic\RealEstate_Agentic_Voice_AI` (`8321af656e98257e4ecb6a960068ad48fa259e01`)

---

## 1. Executive Summary
Built an independent Excel-based expected-answer oracle (`phase8_oracle.py`) and an autonomous multi-turn conversation evaluation harness (`phase8_harness.py`) covering **318 scenarios** (**258** development scenarios + **60** unseen holdout scenarios, **18.9%–20.1%**) across all **7 cities**, **3 property categories** (`residential`, `commercial`, `industrial`), and **10 evaluation categories** (including Scenarios A–J).

- **Initial Development Evaluation Accuracy (clean baseline):** **181 / 258 passed (70.16%)**, **58 critical failures**
- **Post-Optimization Development Accuracy:** **258 / 258 passed (100.00%)**, **0 critical failures**
- **Full 318-Scenario Evaluation (including 60 unseen holdout scenarios):** **318 / 318 passed (100.00%)**, **0 critical failures**
- **Detailed Per-Case CSV Report:** [`PHASE8_EVALUATION_RESULTS_full_with_holdout.csv`](./PHASE8_EVALUATION_RESULTS_full_with_holdout.csv)

---

## 2. Pre-Change Snapshots & Data Integrity
- **Snapshots Created:** `backups/pre_phase8_20261210/` (`orchestrator.py`, `session_state.py`, `booking_confirmation.py`, `conversation_engine.py`, `demo_dataset.py`, `tools.py`, and `brainmagic_development.pre_phase8.sqlite3`, SHA-256 `4b8a2eb85143a66c3d259becd42cc5530cb8242e5f55cbda9eca76819f7985f2`).
- **Approved Master Excel (`BrainMagic_RealEstate_Updated.xlsx`):**  
  SHA-256: `28581616e25f622bbb37bd6fd2986de6fc0b771548fb18d2860ced049ca12e05` (unchanged).
- **Development SQLite (`brainmagic_development.sqlite3`):**  
  `PRAGMA integrity_check = ok`, `customers = 7`, `appointments = 7`, `appointment_reminders = 14`, `property_nearby_facilities = 1,814`.

---

## 3. Genuine Defects Identified & Corrected
1. **Nearby Facility Misclassification (`conversation_engine.py` — `_infer_category_and_subtype`):**  
   - *Before:* `"Show me residential properties in New Delhi with shopping mall nearby."` matched `"mall"` and switched `property_category` to `"commercial"` (`"Retail Mall"`), returning `0` residential results.  
   - *Fix:* Strip nearby-facility clauses (`near/nearby/close to ... shopping mall/school/hospital/...` and `with a shopping mall nearby`) before subtype inference.  
   - *After:* Preserves `property_category="residential"` and `desired_nearby_facilities=["Shopping Mall"]`.

2. **City `"instead of"` Overwrite & `"any residential property"` Subtype Retention (`conversation_engine.py`):**  
   - *Before:* `"Actually, I prefer Chennai instead of Bangalore."` re-matched `"Bangalore"` inside `"instead of Bangalore"`; `"Show me any residential property."` kept stale `property_type="Villa"`; `"I don't have any budget restrictions."` kept stale `budget_max`.  
   - *Fix:* Strip `"instead of / rather than / not <old>"` before scanning `CITY_ALIASES`; clear `property_type` on `"any residential/commercial/industrial property"`; recognize `"no budget restrictions"` / `"don't have any budget restrictions"`.

3. **Cross-Category Budget Leakage (`conversation_engine.py`):**  
   - *Before:* Switching from `commercial` (`"office space in Chennai under 5 crore"`) to `industrial` (`"warehouse in Bangalore instead"`) retained `budget_max = 50,000,000`, filtering out valid Bengaluru warehouses (`>= 10,000 sq ft`).  
   - *Fix:* Clear `budget_min` / `budget_max` when `new_cat != prev_cat` unless restated in the same turn.

4. **Unserved Cities & Unsupported BHK Returning Full Catalog (`conversation_engine.py`):**  
   - *Before:* `"Show me villas in Gurgaon."` returned all `20` villas across India; `"Show me properties in Atlantis City."` returned all `200` properties; `"I want a 7 BHK apartment in Bangalore."` ignored `7 BHK` and returned all `16` Bengaluru apartments.  
   - *Fix:* Added `Gurugram`/`Gurgaon`/`Noida`/`Kolkata`/`Ahmedabad` to `CITY_ALIASES`, captured explicit `"in <Unknown> City"` into `preferred_location`, and generalized BHK regex to `(\d+|one|...|five)\s*[- ]?(?:bhk|bedrooms?)` so unsupported BHKs return `0` matches cleanly.

5. **Strict Facility Category Matching (`demo_dataset.py` — `_matches_nearby_facilities`):**  
   - *Before:* Substring matching against facility names caused properties without a `Hospital` category (e.g., Tambaram `BM-0031`, `BM-0040`, `BM-0106`) to falsely match `Hospital`.  
   - *Fix:* Known facility categories (`School`, `Hospital`, `College`, `Metro Station`, `Railway Station`, `Bus Stand`, `Shopping Mall`, `Supermarket`, `Pharmacy`, `Police Station`, `Airport`) must match `facility.type` exactly.

6. **Image & Nearby-Facility Property Query Extraction (`orchestrator.py` — `_extract_explicit_property_query`):**  
   - *Before:* `"Show me the interiors and exteriors of Southpoint Court."`, `"Show me clubhouse pictures of Southpoint Court."`, and `"Which schools and hospitals are near Sapphire Residency?"` failed to strip leading image/facility phrases and returned `unresolved`.  
   - *Fix:* Strip leading image-category/facility query preambles so all three resolve to the exact `project_id` and `image_filter`.

---

## 4. Category Breakdown (318 Executed Scenarios, Including 60 Holdout)
| Category | Total | Passed | Failed | Pass Rate |
| :--- | :---: | :---: | :---: | :---: |
| Basic Property Search | 42 | 42 | 0 | 100.0% |
| Advanced Multi-Attribute Filtering | 42 | 42 | 0 | 100.0% |
| Nearby Facilities & Distances | 52 | 52 | 0 | 100.0% |
| Conversation Memory & Context Switching | 42 | 42 | 0 | 100.0% |
| Property Details & Comparison | 32 | 32 | 0 | 100.0% |
| Natural Follow-Up Questions | 32 | 32 | 0 | 100.0% |
| Unknown Information & Zero-Result Handling | 22 | 22 | 0 | 100.0% |
| Booking & Confirmation Safety | 22 | 22 | 0 | 100.0% |
| Images & Transcript Consistency | 16 | 16 | 0 | 100.0% |
| Unexpected & Ambiguous Questions | 16 | 16 | 0 | 100.0% |
| **Total** | **318** | **318** | **0** | **100.0%** |

---

## 5. Offline Pipeline Latency Summary
| Stage | Samples ($n$) | Median (ms) | p95 (ms) |
| :--- | :---: | :---: | :---: |
| Requirement Extraction | 297 | 0.654 | 1.222 |
| Property Search | 178 | 3.507 | 11.983 |
| Nearby Facility Retrieval | 8 | 0.080 | 0.145 |
| Context Resolution | 24 | 0.215 | 0.360 |
| Tool Execution | 186 | 3.447 | 11.923 |
| Voice Grounding Check | 178 | 0.001 | 0.001 |

*(Note: Live end-to-end AWS Nova Sonic audio latency was NOT measured automatically in this offline phase to avoid unauthorized billable AWS sessions.)*

---

## 6. Files Modified & Added
- `backend/app/services/real_estate/conversation_engine.py`
- `backend/app/services/real_estate/demo_dataset.py`
- `backend/app/services/voice/orchestrator.py`
- `backend/tests/test_phase8_intelligence_regression.py` (new)
- `docs/final_validation/PHASE8_EVALUATION_RESULTS_full_with_holdout.csv` (new)
- `docs/final_validation/PHASE8_AI_INTELLIGENCE_EVALUATION_REPORT.md` (this report)

---

## 7. Regression & Readiness Verification
- **Full Backend Regression (`pytest backend/tests -q --durations=10 -o faulthandler_timeout=30`):** **631 passed, 7 skipped, 0 failed** (90.41s; 7 skipped are live PostgreSQL tests when local PostgreSQL on port 5432 is stopped)
- **Frontend Test Suite (`npm test -- --watchAll=false`) & `npx tsc --noEmit`:** **All suites passed, 0 TypeScript errors**
- **Python Syntax (`python -m compileall -q backend/app`):** **0 errors**
- **Startup Validator (`validate_development_startup.py --database-only`):** `Development SQLite and startup configuration verified.`

### Remaining Model / Offline Testing Limitations & Manual Acceptance Scope
- Offline evaluation verifies deterministic intent/requirement extraction, entity resolution, tool dispatch, booking gate safety, and tool grounding without invoking billable live AWS Nova Sonic sessions.
- **Recommended Owner Live Voice Acceptance Scenarios:**
  1. Scenario A + B: *"I am looking for an apartment in Bangalore"* → *"2 or 3 BHK around 1 crore"* → *"I need a school nearby"* → ask about the school name & approximate distance.
  2. Scenario C + D: Switch to *"villas in Bangalore under 3 crore"* → switch to *"Chennai, any residential property, no budget restrictions, hospital nearby"*.
  3. Scenario G: *"Show me the interiors and exteriors of Southpoint Court"* → *"Which schools and hospitals are near Southpoint Court?"* → site visit booking confirmation.

**Assessment:** **READY FOR OWNER-CONTROLLED REAL-TIME ACCEPTANCE TESTING.**
