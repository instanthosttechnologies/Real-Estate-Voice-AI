# Phase 10.3 — Step 3E.1: Final Voice Pipeline Reliability and Output Control Preflight Report

**Date:** 2026-12-14  
**Workspace:** `D:\Brain Magic\RealEstate_Agentic_Voice_AI_Development` (branch: `main`)  
**Scope:** Development only (protected Client Demo `D:\Brain Magic\RealEstate_Agentic_Voice_AI` and AWS deployment ZIP untouched; zero Excel/DB mutations; no Git commit/push).

---

## 1. Pre-Implementation Checkpoint & Data Integrity

- **Recovery Backup:** `D:\Brain Magic\RealEstate_Agentic_Voice_AI_Development\backups\Phase10_3\pre_step3e1_20261214_174530`
- **Approved Master Excel (`BrainMagic_RealEstate_Updated.xlsx`) SHA-256:**  
  `4205F6576D2B92CDE4BAB9BA96ED14D8484BC8C041D8630B0C17BDB891683D5D` (unchanged)
- **Persistent Development SQLite (`brainmagic_development.sqlite3`):** Preserved; startup check reported `[OK] Persistent Development SQLite integrity and schema verified.`

---

## 2. Root-Cause Findings & Implemented Corrections

### 2.1 Post-Interruption `modelStreamErrorException` / `Invalid event bytes` (Prevention vs. Recovery)
- **Root Cause:** In `customer_session_1797243081783_stderr.log`, after `[PerfDiag] interrupted`, Bedrock returned `modelStreamErrorException` (`Last sent event: audioInput`). `nova_sonic_driver.py` `send_audio_chunk` and `send_tool_result` did not check `session_meta.get("lifecycle_phase")`, allowing `audioInput` / `toolResult` writes onto a closing, errored, or renewing stream.
- **Prevention (`backend/app/services/voice/nova_sonic_driver.py`):** Guarded `send_audio_chunk` and `send_tool_result` to return early when `session_meta.get("lifecycle_phase") in {"error", "closed", "renewing"}`. This **prevents** invalid writes during error/closure/renewal.
- **Bounded Recovery (`backend/app/services/voice/orchestrator.py`):** Bounded stream recovery (`_stream_recovery_attempts < 3`, calling `driver.renew_stream(...)` with `0.5s / 1.5s / 3.0s` backoff on recoverable `modelStreamErrorException` / `internalServerException` / timeout errors) exists in `orchestrator.py` and is verified offline via `_FakeDriver`; it has **not** been re-verified against a live AWS Bedrock `modelStreamErrorException` in this step.

### 2.2 Cancelled-Turn & Originating-Response Audio Drop
- **Fix (`backend/app/services/voice/base.py`, `bedrock_streaming.py`, `orchestrator.py`):** Added `turn_id: Optional[str] = None` to `AudioOutputPayload`, populated from `audioOutput.contentName` / `completionId` in `bedrock_streaming.py`. `orchestrator.py` tracks `_last_assistant_provider_turn_id`, adds `_active_turn_id`, `_last_assistant_provider_turn_id`, and any `INTERRUPTED` metadata IDs to `_cancelled_turn_ids`, and drops `AUDIO_OUTPUT` chunks whenever either the originating provider `turn_id` or `_active_turn_id` is in `_cancelled_turn_ids` (even after a subsequent user turn advances `_active_turn_id`).

### 2.3 Honest Output-Control Architectural Finding
- `_sanitize_customer_transcript` strips internal markers (`[Tool Call Request ...]`, JSON tool payloads, SQL `SELECT ... FROM ...`) from transcript text before UI/history emission.
- **Confirmed Limitation:** It does **not** filter already-generated `AUDIO_OUTPUT` PCM bytes, because AWS Nova Sonic streams `audioOutput` concurrently/ahead of `textOutput` (`first_assistant_audio` 0.33–2.61s vs `first_assistant_text` 4.5–39.7s in `customer_session_1797243081783_stderr.log`). Enforcing strict pre-audio text filtering would require buffering all audio until text finalization (breaking low-latency streaming) or replacing speech-to-speech with text+TTS, which is outside the approved Nova Sonic architecture.

### 2.4 Catalogue-Aware ASR Normalization (No Hardcoded Property Names)
- **Fix (`backend/app/services/voice/orchestrator.py`):** Replaced the hardcoded `"south point goa"` regex in `_normalize_asr_utterance` with cached, catalogue-aware fuzzy resolution against `DemoDatasetService.projects` (`_cached_asr_catalog_names`), marking exact catalog project name spans as covered first and skipping stopwords so legitimate phrases (`"one floor villa"`, `"villas in Goa"`, `"Parkside Garden Villas"`) remain untouched while ASR misrecognitions (`"Southpoint Goa"`, `"south pine court"`) normalize to `"Southpoint Court"`.

### 2.5 Bounded Correction Loop & Indentation Fix
- **Fix (`backend/app/services/voice/orchestrator.py`):** Added `_seen_tool_calls_by_epoch` deduplication for `resolve_customer_correction` alongside the 2-attempt `_correction_attempts_in_epoch` cap, and fixed the `if attempts > 2:` fall-through indentation bug in `resolve_customer_correction`.

### 2.6 Browser Audio `PerfDiag` & `turnId`-Tagged Rich Queue
- **Fix (`frontend/src/lib/voice-client.ts`):** Added monotonic `performance.now()` `[PerfDiag]` timing logs (`browser_audio_first_chunk_rx`, `browser_audio_playback_scheduled`, `browser_audio_playback_complete`) in `playAudioChunk` without altering Web Audio scheduling. Note: `browser_audio_playback_scheduled` measures Web Audio timeline scheduling (`source.start(startTime)`), not physical acoustic speaker output start.
- **Fix (`frontend/src/app/customer/page.tsx` & `frontend/test/property_catalogue.test.mjs`):** Tagged `pendingRichPartsRef` entries with `turnId` so `onTranscript(role === "user", isFinal, turnId)` discards only stale/unrelated queued items while preserving matching-turn items.

---

## 3. Verification Results

| Check | Result | Notes |
| --- | --- | --- |
| Full backend regression (`pytest backend\tests -rs -q`) | **689 passed, 8 skipped, 0 failed** | Isolated SQLite schema (`127.96s`) after final edit. Skips: 1 module-level skip (`test_sdk_transport.py:6`, 4 tests skipped on Python 3.11.9 `< 3.12`) + 7 `test_postgresql_live.py` skips (`127.0.0.1:5433` unreachable). |
| Frontend `npx tsc --noEmit` | **0 errors** | Passed after final edit |
| Frontend `npm test` | **All suites passed (0 failed)** | Passed after final edit |
| Frontend `npm run build` | **Passed** | `12/12` static pages after final edit |
| `eval_phase10_3_frozen_200.py` | **189/200 passed (94.5%)** | `unrequested_img_rate=0/58`; 11 pre-existing frozen differences (`10 retain_other`, `1 image_categories`) |
| `phase10_1_frozen_holdout_audit.py` | **10 search mismatches reported** | `FROZEN-002, 004, 005, 006, 008, 009, 010, 011, 012, 016` (pre-existing frozen expectation differences) |
| `phase10_1_independent_eval.py` | **540/540 passed** | `unseen_holdout=170/170`, `5/5` continuous voice |
| `eval_phase10_3_batch1_200.py` | **200/200 (100.0%)**, Holdout **40/40 (100.0%)** | `Counter()` |
| `phase10_3_audit_matrix.py` | **54/54 passed (100.0%)** | `Counter()` |
| `phase10_1_replay_diag.py` | **37/37 passed** | Replay pass |
| `eval_phase10_3_step3c1_100.py` | **106/106 passed (100.0%)** | `Counter()` |
