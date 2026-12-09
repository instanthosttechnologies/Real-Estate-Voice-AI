# System Architecture — BrainMagic Real Estate Agentic Voice AI

## 1. High-Level Topology
- **Frontend (`frontend/`):** Next.js App Router on `http://localhost:3001`
  - Customer Portal (`frontend/src/app/customer/page.tsx`): Voice-only UI (no text-entry `<input type="text">` fields), 3D Robot Avatar (`RobotAvatar3D`), live transcript (`frontend/src/lib/live-transcript.ts`), property catalogue (`frontend/src/lib/property-catalogue.ts`), `PropertyImageGallery`, `VisitorPass.tsx`, and `My Property Visits` with Reschedule/Cancel modals.
  - Admin Portal (`frontend/src/app/admin/page.tsx`, `frontend/src/app/admin/calendar/page.tsx`): RBAC-protected KPIs, appointment tickets, calendar view, reschedule/cancel modals, and internal reminder status (no customer audio/transcript access).
- **Backend (`backend/app/`):** FastAPI + Uvicorn on `http://127.0.0.1:8001`
  - **Voice WebSocket (`backend/app/api/v1/voice_ws.py`):** Explicit JSON auth handshake (no query-string JWT).
  - **AWS Nova Sonic Driver (`backend/app/services/voice/bedrock_streaming.py`, `nova_sonic_driver.py`):** Bi-directional audio/event streaming using configured `AWS_PROFILE=realestate-nova` and `AWS_REGION=ap-northeast-1`.
  - **Voice Orchestrator (`backend/app/services/voice/orchestrator.py`):** Coordinates session state (`session_state.py`), category intelligence (`conversation_engine.py`, `requirements.py`), tool execution (`tools.py`, `agent_tools.py`), same-turn read-only deduplication, and server-owned booking state (`booking_confirmation.py`).
  - **Dataset Service (`backend/app/services/real_estate/demo_dataset.py`):** Loads `BrainMagic_RealEstate_Updated.xlsx` with synthetic-inventory safeguards and reference photo disclosures.
  - **Appointment & Reminder Service (`backend/app/services/real_estate/appointment_booking_service.py`):** Transactional SQLite booking, duplicate/overlap rejection, `VIS-*` generation, reschedule/cancel, and `dispatch_due_reminders()` internal audit delivery.
  - **Client-Side PDF Generation:** `VisitorPass.tsx` (`Visitor_Pass_<VIS_ID>.pdf`) and `frontend/src/lib/conversation-pdf.ts` (`conversation-<ref>.pdf`) via `jsPDF`, with JWT/diagnostic sanitization.

## 2. Security Boundaries
- **Authentication:** Argon2id password hashing + JWT Bearer + refresh rotation (`frontend/src/lib/api.ts`).
- **Ownership & RBAC:** Customer appointment endpoints (`/api/v1/customer/appointments`, `/api/v1/appointments/{id}`) enforce customer ownership (`403` for other customers); Admin endpoints enforce `ADMIN_APPOINTMENT_ROLES` (`401`/`403`).
- **Startup Guardrails:** `scripts/Start_BrainMagic_Development_Safe.ps1` + `scripts/validate_development_startup.py` verify project root, SQLite DB integrity, approved Excel SHA-256, and AWS profile without hardcoded AWS keys.
