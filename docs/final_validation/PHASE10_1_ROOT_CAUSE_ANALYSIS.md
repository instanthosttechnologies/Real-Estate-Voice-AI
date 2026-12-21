# Phase 10.1 — Root Cause Analysis

**Date:** December 11, 2026  
**Workspace:** `D:\Brain Magic\RealEstate_Agentic_Voice_AI_Development` (branch `main`, baseline commit `9af238265003897e6c7397ad56ea1f3ef3488c94`)

## 1. Live Voice Session & Diagnostic Evidence

- Inspected `customer_session_1796909010169` in `%LOCALAPPDATA%\BrainMagic\RealEstateVoiceAI\Development\backend.stderr.log`:
  - Simple turns recorded `first_assistant_audio` between `578 ms` and `969 ms`.
  - Tool turn 31 (`check_visit_slots`, `32 ms`) recorded `first_assistant_audio = 3641 ms` with `chunks_rx == chunks_tx`.
- Replayed all 37 mandatory turns (`scratch/phase10_1_replay_diag.py`) against the live codebase prior to Phase 10.1 fixes and identified five root causes:

## 2. Confirmed Root Causes

1. **Filter Reset Clobbered Subsequent Explicit Filters (T21 → T22):**
   - In T21 (*"Don't apply any filters. Show me all residential properties in Chennai."*), optional fields including `property_status` and `furnishing` were added to `no_preference_fields`.
   - In T22 (*"I only want ready-to-move and fully furnished villas."*), `extract_multi_attribute_requirements` extracted `Ready to Move` and `Fully furnished`, but `restore_cleared_requirements(active_req, previous_search_req)` in `orchestrator.py` lacked `updated_fields` awareness and re-applied prior `no_preference_fields` clearing.

2. **Aggressive `unresolved` Context Wiping on Non-Property Utterances:**
   - `VoiceSessionOrchestrator.resolve_readonly_turn_context` returned `{"action": "unresolved"}` and cleared `selected_property` on ordinal, pronoun, multi-property, and meta phrases (*"second property"*, *"its front elevation and amenities"*, *"all four villas"*, *"What happens during a site visit?"*).
   - Additionally, `"all four villas"` was evaluated against `recommended_properties` (`top_3`) instead of `last_search_all_matches`, omitting the 4th villa (`BM-0116`).

3. **Missing Structured Requirement History & Verified Response Repetition:**
   - `SessionState` lacked `initial_requirements`, `requirement_history`, `criteria_revision`, and `last_verified_response`, causing *"What was my original budget and property preference?"*, *"What are my current search preferences?"*, and *"Please repeat"* turns to rely on LLM memory alone.

4. **Read-Only Guard & Explicit Visit Phrasing Gaps (Caught by 170-Scenario Unseen Holdout):**
   - `explicit_visit_query` in `phase10_final_guard.py` matched `"before making a decision"` but missed `"before deciding"`.
   - `is_readonly_customer_question` missed `"What happens during a scheduled site visit?"`.

5. **Nearby Facility Truncation & Compound Advantage/Limitation Fields:**
   - `DemoDatasetService.get_property_location` sliced `nearby_list[:6]`, potentially omitting categories when a property had more than 6 nearby facilities.
   - `tool_get_property_details` did not attach structured, evidence-based `advantages` and `limitations` summaries for compound property questions.
