# Phase 10.2 — Root Cause Analysis

**Date:** December 11, 2026

## 1. Why the Original 160-Scenario Holdout Scored 66/160 (41.25%)

1. **Sentence-Prefix Coupling (`94` failures across `nearby`, `details`, `images`, `visit_named`):**
   - `_extract_explicit_property_query` in `orchestrator.py` and `explicit_visit_query` in `phase10_final_guard.py` depended on regex prefix stripping. Unseen phrasings (`"Could you pull up the details..."`, `"Share exterior and interior pics of..."`, `"Are there schools, hospitals, or metro near..."`, `"I want to tour..."`, `"Arrange a visit for..."`) failed prefix stripping and never reached `DemoDatasetService`.
2. **Word-Order-Dependent Preference Recall (`4` failures):**
   - `resolve_readonly_turn_context` required `current|active` before `preferences|filters`, failing `"What filters are currently active right now?"`.
3. **Mixed-Use Classification Mismatch (`26` search differences):**
   - The `Mixed` Excel sheet contains composite `Project_Type` values (`Apartment + Retail`, `Office + Retail`, `Logistics Hub`). `DemoDatasetService` includes mixed-use projects under matching categories, whereas the Phase 10.1 `openpyxl` oracle checked strict `Project_Type == query_type` equality.

## 2. Reminder Capability & Audio Lifecycle Findings

- **Reminder Capability:** `deliver_admin_reminder_notification` in `appointment_booking_service.py` persists internal admin notifications to `AuditLog` (`ADMIN_REMINDER_DELIVERED`) and tracks `AppointmentReminder.delivery_status`. No outbound customer SMS, email, or WhatsApp delivery channel is implemented.
- **Voice Lifecycle:** Backend `PerfDiag` (`578–969 ms` simple `first_assistant_audio`, `3641 ms` tool turn 31 in `customer_session_1796909010169`) and offline renewal simulations (`5/5 PASS`) confirm backend/driver turn safety; end-to-end live microphone-to-speaker audibility requires owner live testing.
