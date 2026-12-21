# PHASE 10.3 STEP 3H.1 — LIVE STREAM ROOT CAUSE REPORT

- **Project:** `D:\Brain Magic\RealEstate_Agentic_Voice_AI_Development` (`main`)
- **Date:** 2026-12-15
- **Pre-Step 3H.1 Backup:** `D:\Brain Magic\RealEstate_Agentic_Voice_AI_Development\backups\pre_step3h1_20261215_140337`
- **Excel SHA-256:** `4205F6576D2B92CDE4BAB9BA96ED14D8484BC8C041D8630B0C17BDB891683D5D` (unchanged)
- **SQLite Integrity:** `PRAGMA integrity_check` = `ok`, `PRAGMA foreign_key_check` = empty

---

## 1. Live Session Evidence Preserved (`2026-12-15 08:22:25–08:24:52 UTC` / `13:52–13:54 IST`)

Two live sessions from `%LOCALAPPDATA%\BrainMagic\RealEstateVoiceAI\Development\brainmagic_development.sqlite3` were decrypted read-only (no PII exposed):

1. **`customer_session_1797322943840`** (`75s`, `19` turns):
   - Turn 1: `"i am looking for a two or three bhk apartment in bangalore within one crore"` + `"preferably near a school"` -> `search_properties` returned 6 Bengaluru apartments (`Brookfield Point`, `Sapphire Residency`, `Summit Heights`, ...).
   - Turn 2: `"now show me villas in chennai i don't have any budget restrictions"` -> `search_properties` was invoked with:
     `{"city": "Chennai", "property_category": "residential", "property_type": "villa", "max_budget": 10000000.0, "nearby_facilities": ["School"], "allowed_bhks": [2, 3]}`.
   - Result: Only 2 of 4 Chennai villas (`BM-0101 Pearl Villa Enclave` and `BM-0111 Cedarbrook Villa Estates`, both 3 BHK) were returned, omitting 4 BHK `BM-0106 Parkside Garden Villas` and `BM-0116 Olive Villas`.
2. **`customer_session_1797323018890`** (`73s`, `20` turns):
   - Customer spoke a fragmented 2-chunk request (`"i'm just looking for two or three bedroom apartment in"` / `"bangalore within one crore"`, followed by `"preferably near a school"`).
   - `search_properties` succeeded 3 times (`total_matches=6`), and the assistant spoke `"You can see them below, or ask to show more. Which one would you like to explore? Brookfield Point, Sapphire Residency, Summit Heights"`.
   - Customer immediately replied: `"not visible on live screen"`.

Note: `backend.stdout.log` and `backend.stderr.log` were `0` bytes during the session because `Start_BrainMagic_Development_Safe.ps1` launched `uvicorn` without Python `-u` unbuffered stdio.

---

## 2. Confirmed Root Causes

1. **Frontend Rich-Content Queue Wipe & Turn-ID Mismatch (`frontend/src/app/customer/page.tsx`):**
   - In `onTranscript`, when `role === "user" && isFinal`, `pendingRichPartsRef.current` filtered out any queued rich part whose `turnId !== turnId`. When customer speech arrived in multiple finalized chunks (`turn:3` -> `search_properties` -> `turn:4`), the queued `catalogue` from `turn:3` was wiped out before the assistant's response rendered.
   - In `attachOrQueueRichPart` and `onTranscript` (`role === "assistant"`), strict `turnId` equality also prevented attachment when `tool_call_complete` arrived after or with a shifted `turnId` relative to the assistant bubble.
2. **Backend Stale Constraint Retention & Missing Budget-Removal Sync (`backend/app/services/voice/orchestrator.py`, `backend/app/services/real_estate/search_state_guard.py`):**
   - When Nova Sonic called `search_properties` directly without calling `extract_requirements` first, `orchestrator.py` did not parse explicit budget removal (`"i don't have any budget restrictions"`, `"without any budget restriction"`, `"no budget limit"`) and re-injected `active_req.budget_max = 10000000.0`.
   - When switching `property_type` to `villa` without an explicit BHK, `orchestrator.py` cleared `active_req.configuration_type = None` but did **not** clear `active_req.allowed_bhks`, re-injecting `[2, 3]` and filtering out 4 BHK Chennai villas (`BM-0106`, `BM-0116`).
   - When switching both `city` (`Bangalore` -> `Chennai`) and `property_type` (`apartment` -> `villa`) simultaneously without mentioning nearby facilities, stale `desired_nearby_facilities = ["School"]` was re-injected.
   - `search_state_guard.py`'s `reset_requested` regex did not recognize `"without any budget restriction"`, causing `build_authoritative_list_arguments` to keep stale `budget_max` when `list_requested` matched `"Show me all villas..."`.
3. **Unbuffered Logging Gap (`scripts/Start_BrainMagic_Development_Safe.ps1`):**
   - `uvicorn` lacked `-u`, buffering `backend.stdout.log` / `backend.stderr.log` to `0` bytes during live sessions.

---

## 3. Corrections Implemented & Verified

- **`backend/app/services/real_estate/search_state_guard.py`:** Added `budget_reset_requested` detection and omitted `max_budget`/`min_budget` when budget restriction removal is requested.
- **`backend/app/services/voice/orchestrator.py`:** Synced explicit budget removal, city/property-type switches, villa non-BHK clearing (`allowed_bhks = []`), and cross-city/type `desired_nearby_facilities` clearing before `build_authoritative_list_arguments`; preserved explicit BHKs when requested (e.g., `"3 BHK villas in Bangalore"`).
- **`frontend/src/app/customer/page.tsx`:** Preserved queued `catalogue`/`property` rich parts across fragmented `user isFinal` events and attached them cleanly to the active/latest assistant turn.
- **`scripts/Start_BrainMagic_Development_Safe.ps1`:** Added `-u` flag to `uvicorn` launch arguments.
- **New Regression Test (`backend/tests/test_step3h1_chennai_villas_and_sync.py`):** Verified all 4 Chennai villas (`BM-0101`, `BM-0106`, `BM-0111`, `BM-0116`) are returned across all phrasing variants after a Bangalore apartment search (`2 passed`).
- **Full Regression:** `703 passed, 7 skipped, 0 failed` (Python 3.12.16, isolated SQLite); Frontend `tsc --noEmit` (0 errors), `npm test` (all suites passed), `npm run build` (`12/12` pages).
