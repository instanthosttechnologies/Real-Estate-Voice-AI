# Phase 10.3 Step 3A — Live Voice Execution, Turn Synchronization, and PDF Failure Audit

**Audit Date:** 2026-12-14  
**Workspace:** `D:\Brain Magic\RealEstate_Agentic_Voice_AI_Development` (`main`)  
**Audited Live Session:** `customer_session_1797226545184` (DB record `0df41fa5-26ae-40a5-b10c-fea0a7758d92`, duration `467s`, 11:05:52 AM – 11:13:25 AM IST)  
**Mode:** Strictly read-only audit and evidence recovery (zero application source, database, Excel, or Client Demo modifications).

---

## Executive Summary

While offline automated regression suites (`666` backend tests, `54/54` targeted scenarios, `200/200` functional evaluation) passed, the Dec 14 live AWS Nova Sonic voice session exposed **nine distinct runtime integration and synchronization defects** between Nova Sonic's live streaming behavior, `VoiceSessionOrchestrator`, and the Next.js frontend.

### Recovered Artifacts
- **Decrypted live transcript:** `scratch/dec14_transcript.txt` (96 lines)
- **Correlated backend log snapshot:** `scratch/dec14_backend.stderr.log` (1,117 lines)
- **Recovered Conversation PDF (without modifying app source):**  
  `docs/final_validation/recovered_conversation_customer_session_1797226545184.pdf` (4 pages, 27,315 bytes)
- **Live replay script:** `scratch/phase10_3_step3a_replay.py` (all 4 replay checks executed, exit code `0`)

---

## Priority Findings & Root Causes

### Priority 0 — Conversation PDF Failure (`"Unable to create the conversation PDF. Please try again."`)
- **Observed Evidence:**
  - `backend.stdout.log` shows `GET /api/v1/customer/profile HTTP/1.1` returned `200 OK`.
  - Running `jsPDF` against the full 96-line Dec 14 transcript in Node succeeded cleanly (`4` pages, `27,315` bytes), confirming the core PDF content of `customer_session_1797226545184` is intact and recoverable.
  - `frontend.stdout.log` shows Next.js dev mode (`14.2.18`) logged `GET /_next/undefined 404` during `/customer` usage.
- **Root Cause (`frontend/src/app/customer/page.tsx:384-405`):**
  - `downloadConversationPdf` executes `await import("@/lib/conversation-pdf")`, `buildConversationPdf(...)`, and `doc.save(...)` inside a `try { ... } catch { setConversationPdfError("Unable to create the conversation PDF. Please try again."); }` block that **completely swallows the exception** without `console.error` or diagnostic logging.
  - Additionally, `buildConversationPdf` (`frontend/src/lib/conversation-pdf.ts:55,100`) does not guard against `profile === null` (only `undefined`) and skips `sanitizePdfText` on `propertySummary(part.property)` in `part.kind === "property"`. Any transient chunk-load failure (`/_next/...`) or client-side `doc.save` / runtime exception produces the generic error with zero telemetry.

### Priority 1 — End-to-End Turn Synchronization Mismatch (11:07:09 – 11:07:51)
- **Observed Evidence (`dec14_transcript.txt:29-38`, `dec14_backend.stderr.log:470-558`):**
  - Customer spoke in two ASR fragments: `"show me the front elevation exterior and interior pictures"` (line 29) followed by `"of south point court"` (line 30).
  - Nova Sonic executed `show_property_images` (`BM-0013`) before fragment convergence, then the customer asked `"show me apartments in bangalore costing no more budget"` + `"one crore"` (`turn:12`, `search_properties` returned `11` matches in `16.00 ms`, updating the frontend catalogue cards).
  - **21.266 seconds later** (`turn:14`, `first_assistant_audio elapsed_ms=21266.00`, `assistant_complete elapsed_ms=33000.00`), Nova Sonic emitted line 38: *`"Here are the illustrative reference pictures for the front elevation, exterior, and interior of Southpoint Court."`* — speaking about Southpoint Court **after** the frontend cards had already switched to 11 Bangalore apartments.
- **Root Cause:**
  - `transcript_delta` / `userSpeechEnd` / `PARTIAL_TURN` fragments are forwarded as separate `ws_sent` turns (`turn:13`, `turn:14`), while tool execution (`search_properties`) updates UI cards immediately (`onToolComplete`) asynchronously from Nova Sonic's buffered/delayed audio-text stream. There is no turn-epoch / active-turn fence discarding or labeling stale delayed assistant utterances after a newer search tool has superseded the visual context.

### Priority 2 — Live Image Intelligence Bypass
- **Observed Evidence (`dec14_transcript.txt:29-32`):**
  - Customer explicitly requested `"front elevation exterior and interior pictures of south point court"`.
  - Nova Sonic called `show_property_images` with `{"image_filter": "EXTERIOR_AND_INTERIOR", "project_name": "Southpoint Court", "project_id": "BM-0013"}`, returning `4` images (Exterior 1–2, Interior 1–2) and **omitting Front Elevation**.
- **Root Cause (`backend/app/services/voice/orchestrator.py:2349-2375`):**
  - `orchestrator.py` resolves `project_name` and `project_id` for `show_property_images`, **but never normalizes or overrides `tool_req.arguments["image_filter"]`** using `semantic_nlu.detect_requested_image_filter`.
- **Replay Proof (`phase10_3_step3a_replay.py`):**
  - `detect_requested_image_filter("show me the front elevation exterior and interior pictures of south point court")` returns `(['FRONT_ELEVATION', 'EXTERIOR', 'INTERIOR'], 'multi_category:front_elevation,exterior,interior')`, which yields all **5 images** (`Front Elevation`, `Exterior View 1`, `Exterior View 2`, `Interior View 1`, `Interior View 2`).

### Priority 3 — Duplicate Property Cards in Conversation UI
- **Observed Evidence (`frontend/src/app/customer/page.tsx:372-383, 571-628`, `frontend/src/lib/live-transcript.ts:19-50`):**
  - Every `search_properties`, `show_property_images`, and `get_property_details` completion calls `attachOrQueueRichPart(...)`.
  - `attachRichPartToAssistantTurn` only deduplicates `richParts` within the **single** `lastIndexOf("assistant")` message, and `pendingRichPartsRef.current.push(part)` does not deduplicate queued `catalogue` or `property` parts across tool calls.
  - Consequently, repeated/fragmented tool calls or adjacent assistant bubbles (`catalogue` followed by `property` for a member of that same catalogue, or repeated `search_properties` across fragments) render duplicate property cards in the conversation stream.

### Priority 4 — Historical Memory Defect (`"what was my original property preference"`)
- **Observed Evidence (`dec14_transcript.txt:60-61`):**
  - Turn 1 (`lines 2-4`): 2 or 3 BHK apartments in Bangalore within 1 crore, preferably nearby school.
  - Turn 6 (`line 39`): `"i want two b h k fully furnished apartments"`.
  - Turn 9 (`line 60`): Customer asked `"what was my original property preference"`.
  - Assistant replied (`line 61`): *`"Your original preference was for two BHK fully furnished apartments in Bengaluru with a budget of up to one crore rupees."`* (incorrectly mixing Turn 6 `"two BHK fully furnished"` and omitting `"2 or 3 BHK"` and `"nearby school"`).
- **Root Cause (`backend/app/services/voice/session_state.py:379-450`):**
  - `SessionState.format_historical_memory_summary()` **accurately** stores and formats Turn 1 (`Your original requirements were: City: Bengaluru; Property: Apartment; BHK: 2 or 3 BHK; Budget: up to INR 10,000,000; Nearby: School.`), verified by replay.
  - However, there is **no live voice tool** (or tool-forced grounding) for historical preference recall; Nova Sonic answered from its own conversational context window instead of reading `SessionState.initial_requirements`.

### Priority 5 — Live Search Filter Leakage (`Covered Parking` + Fragmented Budget)
- **Observed Evidence (`dec14_transcript.txt:62-74`):**
  - Line 62 (`fragment 1`): `"show me all villas in chennai without any"` -> Nova Sonic called `search_properties` with `max_budget: 10000000.0` AND hallucinated `required_amenities: ["Covered Parking"]` -> **`0` matches**.
  - Line 68 (`repeat`): `"show me all villas in chennai without any budget restrictions"` -> Nova Sonic dropped `max_budget` **but still sent `required_amenities: ["Covered Parking"]`** -> **`2` matches** (`Pearl Villa Enclave`, `Olive Villas`) instead of all `4` Chennai villas.
- **Root Cause (`backend/app/services/voice/orchestrator.py:2294-2295`):**
  - `orchestrator.py` populates `tool_req.arguments["required_amenities"]` when missing from `active_req.desired_amenities`, **but never clears or strips hallucinated `required_amenities`** sent by Nova Sonic when `active_req.desired_amenities` is empty (or when `show_all=True`).
- **Replay Proof:** Confirmed `0` matches with `{max_budget: 1e7, required_amenities: ["Covered Parking"]}`, `2` matches with `{required_amenities: ["Covered Parking"]}`, and `4` matches when clean.

### Priority 6 — ASR Artifact & Missing/Confused Turn Handling
- **Observed Evidence (`dec14_transcript.txt:75-77`):**
  - Customer asked `"which of these villa would you recommend for your family and why"` (line 75), followed by spurious ASR fragment `"a lot of dead bodies"` (line 76), triggering safety refusal (`line 77`: `"I am sorry, but I cannot assist with that..."`).
  - Multiple fragmented user utterances (`lines 2-4`, `29-30`, `34-35`, `46-47`, `50-51`, `55-56`, `62 & 65`) split single sentences across `PARTIAL_TURN` / `userSpeechEnd` boundaries, causing premature tool calls on incomplete clauses.

### Priority 7 — Unsupported Property Claims & Hallucinations (`Pearl Villa Enclave` vs `Olive Villas`)
- **Observed Evidence (`dec14_transcript.txt:78-88`):**
  - On `"which of these villas would you recommend for a family and why"`, Nova Sonic called:
    1. `get_property_details(unit_id="which of these villas would you recommend for a family and why", ...)` twice (`success=False, data=null`)
    2. `query_active_dataset(query="Pearl Villa Enclave and Olive Villas in Chennai")` (`success=False, data=null` in live orchestrator)
  - Despite **all three tool calls failing**, Nova Sonic fabricated:
    - *"Pearl Villa Enclave ... offers a more serene environment with dedicated children play areas and larger garden spaces."*
    - *"Olive Villas ... are better suited for those seeking a more compact, low maintenance luxury lifestyle."*
- **Master Excel Ground Truth (`BrainMagic_RealEstate_Updated.xlsx` -> `Villas`):**
  - `BM-0101` **Pearl Villa Enclave** (Velachery, Chennai): `3 BHK`, **`2,090 sq.ft.`**, `INR 12,850,000`, Amenities: `Landscaped Garden; Covered Parking; CCTV Security; Swimming Pool` (**no** Children Play Area).
  - `BM-0116` **Olive Villas** (Anna Nagar, Chennai): `4 BHK`, **`3,270 sq.ft.`**, `INR 18,350,000`, Amenities: `Yoga Studio; Jogging Track; Landscaped Garden; Covered Parking`.
  - Nova Sonic inverted the sizes (`Olive Villas` is 56% larger, not "more compact") and invented an absent amenity (`children play areas`) for `Pearl Villa Enclave`.

### Priority 8 — Live Voice Latency Breakdown
- **Observed Evidence (`dec14_backend.stderr.log` `[PerfDiag]` & `[AudioDiag]`):**
  - **Backend tool execution is fast:** `search_properties` took `0.00 – 16.00 ms`, `show_property_images` `0.00 ms`, `compare_properties` `0.00 ms`, `check_visit_slots` `15.00 ms`, `get_property_details` `46.00 – 47.00 ms`.
  - **Bedrock Nova Sonic response generation dominates latency:**
    - `turn:3`: `first_assistant_audio=4,688 ms`, `assistant_complete=17,625 ms`
    - `turn:9`: `first_assistant_audio=13,172 ms`, `assistant_complete=19,156 ms`
    - `turn:14`: `first_assistant_audio=21,266 ms`, `assistant_complete=33,000 ms`
    - `turn:20`: `first_assistant_audio=25,187 ms`, `first_assistant_text=28,922 ms`, `assistant_complete=32,922 ms` (`chunks_rx=1251`, `bytes_rx=4,938,240`)
    - `turn:23`: `assistant_complete=24,453 ms`
  - **Root Cause:** Multi-second pauses are caused by Bedrock Nova Sonic model inference + fragmented turn re-triggering + large spoken responses (`~4.9 MB` audio in `turn:20`), not by local dataset/SQLite tool latency.

---

## Recommended Phase 10.3 Step 3B Remediation Scope (Awaiting Owner Approval)

1. **Image Filter Enforcement (`orchestrator.py`):** Override/normalize `show_property_images` `image_filter` using `detect_requested_image_filter(current_utterance)` when explicit image categories are stated.
2. **Search Argument Sanitization (`orchestrator.py`):** Strip model-hallucinated `required_amenities` (and `max_budget` when `budget_max` is in `no_preference_fields` or `show_all=True`) whenever `active_req.desired_amenities` is empty.
3. **Deterministic Historical Recall Tool (`tools_spec.py` / `orchestrator.py`):** Expose a lightweight `get_session_preferences` / `recall_original_preferences` tool backed directly by `SessionState.format_historical_memory_summary()` so Nova Sonic cannot hallucinate Turn 1 preferences.
4. **Comparison / Recommendation Grounding:** Allow `compare_properties` / `get_property_details` fallback to resolve `SessionState.recommended_properties` when the customer asks `"which of these ... would you recommend"` without repeating project names, and strictly forbid ungrounded claims when tool calls fail.
5. **Frontend Card Deduplication & PDF Diagnostics (`customer/page.tsx`, `live-transcript.ts`, `conversation-pdf.ts`):**
   - Deduplicate `pendingRichPartsRef` and cross-turn identical `catalogue`/`property` cards in `customer/page.tsx`.
   - Guard `profile` against `null`, sanitize `part.property` in `conversation-pdf.ts`, and log the exact caught exception in `downloadConversationPdf` before setting `conversationPdfError`.
6. **Turn Synchronization Guard:** Prevent stale delayed assistant audio/text from an earlier superseded tool turn from overwriting or misleading after a newer search tool completes.
