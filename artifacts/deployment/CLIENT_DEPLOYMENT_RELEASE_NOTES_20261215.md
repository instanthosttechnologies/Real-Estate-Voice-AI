# Brainmagic Real Estate Agentic Voice AI — Client Deployment Release Notes (2026-12-15)

**Package:** `BrainMagic_RealEstate_Voice_AI_AWS_Final_20261215.zip`  
**Source Baseline:** Track A Stable Client Release (`D:\Brain Magic\RealEstate_Agentic_Voice_AI`)  
**Target Domain:** `https://realestate.brainmagicai.com/` (deployment performed by the deployment team)

## Summary of Approved Changes

1. **Customer Onboarding (`New Customer` & `Existing Customer`):**
   - Replaced public Customer Login / Registration OTP gates with a single **Customer Onboarding** workflow inside the homepage (`frontend/src/app/page.tsx`).
   - **New Customer:** Collects `Full Name`, `Phone Number`, and `Email Address` with live per-field format validation, blue checkmarks (`CheckCircle2`), and an inactive-until-valid `Start Conversation` button that turns Brainmagic blue when ready.
   - **Existing Customer:** Collects `Email Address` only with live format validation and blue checkmark, launching an independent guest voice session immediately without OTP or password and without exposing or authenticating into prior customer records.
   - **Duplicate-Contact & Double-Click Support:** Every intentional onboarding creates an independent `Customer` record and guest session token (`guest_onboarding=true`), while `submission_id` guards against accidental double-clicks/retries.
   - **Voice Greeting:** Personalized (`Welcome, <Name>! I'm your property assistant. How can I help you today?`) for New Customer sessions, and general (`Welcome! I'm your property assistant. How can I help you today?`) for email-only Existing Customer sessions.

2. **Booking-Only Site Visit OTP & Branded Email Templates:**
   - Property search, details, pricing, images, and comparisons require **no OTP**.
   - Confirming a site visit triggers a booking-specific 6-digit HMAC-SHA256 OTP (`backend/app/services/booking_otp.py`) bound to `(challenge_id, customer_id, session_id, turn_id, email, arguments)` with 5-minute TTL, max 5 attempts, single-use consumption, and resend/rate throttling.
   - For email-only Existing Customer sessions, missing `full_name` and `phone` are collected during booking before issuing the OTP challenge.
   - Branded HTML + plain-text emails (`backend/app/services/branded_email.py`, `email_assets/`) use exact subjects:
     - `Verify Your Site Visit | Brainmagic Real Estate AI`
     - `Site Visit Confirmed | Brainmagic Real Estate AI`

3. **Database & Security:**
   - Replaced unique `ix_customers_phone` with a non-unique index (`tools/migrate_customer_contacts.py`).
   - Direct customer `POST /api/v1/appointments` is blocked (`403`) so customer site visits can only be created via verified booking OTP.
   - WebSocket (`voice_ws.py`) strictly binds customer sessions to the token's `customer_id` and blocks hijacking.
   - Administrator sign-in (`/login`) and RBAC remain protected.

4. **Responsive Full-Screen UI:**
   - Preserved the responsive homepage (`bm-landing-fit`) and Customer Viewport Fix (`bm-voice-fit` in `customer/page.tsx` and `globals.css`) with internal scrolling for transcripts/property cards and accessible controls across desktop, laptop, tablet, and mobile viewports.
