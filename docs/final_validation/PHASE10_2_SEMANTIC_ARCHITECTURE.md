# Phase 10.2 — Universal Semantic Architecture

**Date:** December 11, 2026  
**Workspace:** `D:\Brain Magic\RealEstate_Agentic_Voice_AI_Development` (branch `main`)

## 1. Architectural Overview

Phase 10.2 replaces brittle sentence-prefix stripping with a two-layer generalized semantic architecture:

1. **Catalogue-Wide Entity Resolution (`DemoDatasetService.extract_property_in_utterance`):**
   - Resolves `BM-\d{4}` project identifiers directly.
   - Normalizes spoken digit sequences (e.g., `"one nine zero"` → `"190"`) and punctuation, then scans all 200 authorized `Project_Name` entries (longest name first) anywhere inside natural-language utterances regardless of surrounding phrasing.
   - Applies stopword-guarded n-gram phonetic/stem resolution (`1–5` words) via `alias_index` for ASR variations and multi-project ambiguity (e.g., `"Southpoint"` → `status="ambiguous"`).
   - Preserves unknown-property protection so an unrecorded project name clears stale context rather than silently substituting an unrelated property.

2. **Generalized Semantic Decomposition (`backend/app/services/real_estate/semantic_nlu.py`):**
   - `SemanticTurnAnalysis` and `analyze_customer_turn(utterance, session_state, dataset)` decompose each turn into orthogonal dimensions:
     - **Intents & Compound Actions:** `search`, `details`, `images`, `nearby`, `compare`, `visit_named`, `visit_slots`, `visit_info`, `reminder_info`, `recall_initial`, `recall_current`, `repeat_last`.
     - **Image Categories (`detect_requested_image_filter`):** Maps visual/spatial concepts (`outside`, `inside`, `front facade`, `front elevation`, `amenities/community facilities`) to canonical filters while excluding `"inside the community/complex"` from unit interior triggers and keeping amenity image requests separate from amenity search filters.
     - **Nearby Facility Concepts (`detect_requested_facilities`):** Maps proximity/connectivity cues (`metro`, `rail`, `bus/public transport`, `hospital/medical`, `school/educational`, `mall`, `supermarket`, `airport`, `IT park`) independently of wording.
     - **Word-Order-Independent Preference Recall (`detect_preference_recall`):** Distinguishes past/initial preference queries from active/current preference queries using bag-of-concepts (`past_cue` vs. `current_cue` + `preference/filter/restriction/budget/city`).
     - **Context & Extremum Guard:** Avoids substituting `selected_property` when extremum (`highest`, `lowest`, `cheapest`, `most expensive`), comparison, or explicit named-project candidates are present.
