# Phase 10.3 — Step 1: Intelligence Root Cause Audit Report

**Date:** December 14, 2026  
**Workspace:** `D:\Brain Magic\RealEstate_Agentic_Voice_AI_Development` (HEAD `fee40004d8ce348a1cc2a5000a368f1731e43afa`, Audit Only — Zero Source/Excel/DB/Client Edits)

## 1. Current Architecture & End-to-End Intelligence Flow
`Customer speech (WebRTC/PCM) → BedrockNovaSonicDriver → VoiceSessionOrchestrator (transcript accumulation) → is_readonly_customer_question / extract_multi_attribute_requirements (conversation_engine.py) → restore_cleared_requirements / build_authoritative_list_arguments / protect_search_arguments → semantic_nlu.analyze_customer_turn + DemoDatasetService.extract_property_in_utterance → tools.py (tool_search_properties / tool_show_property_images / tool_get_property_details / tool_get_property_location) → DemoDatasetService → Response & WebSocket JSON/Audio → PropertyImageGallery.tsx / Live Transcript.`

## 2. Confirmed Root Causes

### A. Investigation 1 — Universal Search Intelligence (`conversation_engine.py:448–462`)
- **Reproduced Exact Sequence:**
  1. `"Show me all two or three BHK apartments in Bangalore within one crore, preferably near a school."` → `city=Bengaluru, pt=Apartment, bhk=[2, 3], bud_max=10000000, nf=['School']` → `6` matches (`BM-0006, 0022, 0038, 0054, 0070, 0086`).
  2. `"Show me all villa in Chennai without budget restriction."` → `updated=['property_type', 'preferred_city']`. `villa` (singular) was recognized and `bhk` cleared to `[]`, **but `budget_max` remained `10000000`** because `conversation_engine.py:449–454` only matches `any budget`, `no budget (limit|restrictions?|constraints?)`, `(don't|do not) have (any) budget ...`, `flexible on budget`, `no preference on budget` — it misses `"without budget restriction"`. Because Chennai villas exceed `₹1 crore`, `tool_search_properties` returned **`0` matches**. Also `desired_nearby_facilities=['School']` persisted across the city/type switch.
  3. `"Show me all villas in Chennai without any budget restrictions."` → `updated=['budget_max']`, `bud_max=None` → **`4` matches** (`BM-0101, BM-0106, BM-0111, BM-0116`).

### B. Investigation 2 — Combined Image Intelligence (`demo_dataset.py:1990–2005` & `semantic_nlu.py:117`)
- **`classify_image_intent` Bug (`demo_dataset.py:1994`):** Checks `if (has_ext and has_int): return "EXTERIOR_AND_INTERIOR"` **before** checking `has_fe`. Any tool argument like `"front_elevation_and_exterior_and_interior"` or `"front_elevation, exterior, interior"` is silently downgraded to `"EXTERIOR_AND_INTERIOR"`, **dropping `front_elevation`** and returning only 2 exterior + 2 interior images.
- **`semantic_nlu.detect_requested_image_filter` Over-Expansion (`semantic_nlu.py:117`):** Maps `{"FRONT_ELEVATION", "EXTERIOR", "INTERIOR"}` to `"ALL_IMAGES_EXPLICIT"`, which also injects 4 unrequested `amenity` images (`Clubhouse`, `Jogging Track`, `Yoga Studio`, `CCTV Security`) when the customer asked only for front elevation, exteriors, and interiors.
- **No Frontend Gallery Bug:** `PropertyImageGallery.tsx` renders whatever verified/illustrative project-scoped images the backend returns.

## 3. Exact Affected Files & Functions
- `backend/app/services/real_estate/conversation_engine.py`: `extract_multi_attribute_requirements` (budget removal regex lines `449–454`, single-attribute removal for `configuration_type`/`furnishing`, optional `desired_nearby_facilities` carry-over on category/city pivots).
- `backend/app/services/real_estate/demo_dataset.py`: `DemoDatasetService.classify_image_intent` (lines `1990–2005`) and `get_property_images` (missing dedicated `FRONT_ELEVATION_EXTERIOR_AND_INTERIOR` intent).
- `backend/app/services/real_estate/semantic_nlu.py`: `detect_requested_image_filter` (lines `117–118`).

## 4. Search Filter Lifecycle Analysis
- **Turn 1:** Sets `city=Bengaluru`, `property_type=Apartment`, `allowed_bhks=[2, 3]`, `budget_max=10000000`, `desired_nearby_facilities=['School']`.
- **Turn 2:** Replaces `city=Chennai`, `property_type=Villa`, clears `allowed_bhks=[]`, **retains `budget_max=10000000`** (defect) and **retains `desired_nearby_facilities=['School']`** → `0` results.
- **Turn 3:** Clears `budget_max=None` (while still retaining `nf=['School']`) → `4` results.

## 5. Image Selection Lifecycle Analysis
- If routed via `semantic_nlu.py`, `ALL_IMAGES_EXPLICIT` returns `9` images (including `4` unrequested `amenity` images).
- If routed via LLM tool call passing `"front_elevation_and_exterior_and_interior"` or `"front_elevation, exterior, interior"`, `classify_image_intent` returns `"EXTERIOR_AND_INTERIOR"` → `4` images (`2` exterior + `2` interior), **omitting `front_elevation`**.

## 6. Audit Scenario Results & 7. Measured Accuracy
- **Matrix File:** `docs/final_validation/PHASE10_3_STEP1_AUDIT_MATRIX.csv` (`54` scenarios, original Development names).
- **Measured Accuracy:** **`41 / 54` passed (`75.93%`)**.
- **13 Failures Breakdown:**
  - `budget_removal` (`5/8` failed: `AUD-09, 11, 12, 14, 16`)
  - `classifier_direct` (`3/3` failed: `AUD-40, 41, 42` — `front_elevation` dropped!)
  - `remove_filter` (`2/4` failed: `AUD-27` BHK clear left `configuration_type='2 BHK'`, `AUD-28` furnishing drop left `Fully furnished`)
  - `fragmented_speech` (`2/4` failed: `AUD-51` budget, `AUD-54` over-expanded `amenity`)
  - `multi_image` (`1/6` failed: `AUD-35` over-expanded `amenity`)

## 8. Identified Architecture Weaknesses
1. Duplicate/overlapping image classifiers (`semantic_nlu.detect_requested_image_filter`, `orchestrator._resolve_image_filter_from_text`, `demo_dataset.classify_image_intent`).
2. Hardcoded closed regex phrases for filter removal (`budget`, `BHK`, `furnishing`, `nearby`) rather than compositional concept + negation parsing.
3. Optional preferences (`preferably near a school`) stored identically to mandatory constraints across full city/category switches.

## 9. Proposed Implementation Corrections (Awaiting Approval)
1. **Unified Concept + Negation Filter Removal (`conversation_engine.py`):** Support any negation/removal verb (`without`, `remove`, `clear`, `forget`, `drop`, `no`, `don't restrict`, `reset`) paired with any filter concept (`budget`, `BHK`/`configuration`, `furnishing`, `status`, `nearby`, `amenities`), clearing both `allowed_bhks` and `configuration_type` cleanly.
2. **Exact Multi-Category Image Routing (`demo_dataset.py` + `semantic_nlu.py` + `orchestrator.py`):** Support exact canonical `FRONT_ELEVATION_EXTERIOR_AND_INTERIOR` (or composable category set `{FRONT_ELEVATION, EXTERIOR, INTERIOR}`) without dropping `front_elevation` and without injecting unrequested `amenity` images.
3. **Optional vs. Mandatory Preference Distinction:** Clear optional `"preferably near ..."` filters when the customer pivots city or property category unless re-stated.

## 10. Regression Risks
- Changing `classify_image_intent` ordering could affect existing `EXTERIOR_AND_INTERIOR` or `ALL_IMAGES_EXPLICIT` tests if amenity expectations aren't kept exact.
- Broadening negation parsing must not clear filters when a customer sets a positive value (e.g. `"no more than 1 crore"`).

## 11. Phase 10.3 Step 2 Implementation Plan
1. Implement compositional negation/removal in `conversation_engine.py` (`budget`, `BHK`, `furnishing`, `status`, `nearby`, `amenities`).
2. Fix `classify_image_intent`, `get_property_images`, and `detect_requested_image_filter` to support exact multi-category sets including `FRONT_ELEVATION + EXTERIOR + INTERIOR`.
3. Add regression tests covering all 13 failed audit matrix scenarios + run full pytest, frontend tests, `tsc`, and `Phase 10.2` holdout.

## 12. Recommended Acceptance Criteria
- `54 / 54` (`100%`) on `PHASE10_3_STEP1_AUDIT_MATRIX.csv`.
- `660+` existing backend tests preserved with `0` failures.
- Exact image category counts returned for single and multi-category requests (no omitted `front_elevation`, no unrequested `amenity` injection).
- Zero regressions on frontend, TypeScript, Excel SHA-256, or Development SQLite.
