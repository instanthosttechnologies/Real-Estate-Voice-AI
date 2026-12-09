# Customer Demonstration Script

## A. Pre-Demo Health Check
1. Start via `Start_BrainMagic_Development_Safe.bat` and confirm `http://127.0.0.1:8001/health` returns `"status": "healthy"`, `"development_database_verified": true`, and `"approved_live_voice_profile_verified": true`.
2. Open `http://localhost:3001/customer`.

## B. Returning Customer Login
1. Sign in with a registered Development customer account and complete OTP verification.
2. Click **Start Voice Conversation** and confirm personalized greeting.

## C. Residential Enquiry (Precomputed Dataset Matches)
- **Customer:** *"I'm looking for a 2 BHK apartment in Bangalore below 80 lakh."*
- **Expected Matches:** 5 properties including **Brookfield Point** (`BM-0006`, Whitefield, ₹61.50 lakhs), **Southpoint Court** (`BM-0013`, Sarjapur Road, ₹41 lakhs), **Sapphire Residency** (`BM-0022`, Electronic City, ₹59 lakhs).
- **Follow-up:** *"Show me the interiors and exteriors of Southpoint Court."*
- **Expected Gallery:** 4 image reference slots (2 Exterior + 2 Interior; 3 unique URLs with accurate reference-photo disclosure).

## D. Commercial Enquiry (Precomputed Dataset Matches)
- **Customer:** *"I'm looking for commercial office space in Chennai."*
- **Expected Matches:** Includes **Parkside District** (`BM-0136`, Perungalathur, ₹3.59 crore), **Cobalt Business Park** (`BM-0143`, Perungudi, ₹2.53 crore), **Rosewood Green City** (`BM-0164`, Anna Nagar, ₹10.64 crore).
- **Verify:** Robot asks business-relevant questions (floor area, furnishing, conference hall/parking) and does NOT ask residential BHK/bedroom questions.

## E. Industrial Enquiry (Precomputed Dataset Matches)
- **Customer:** *"I need an industrial warehouse in Bangalore with truck parking and loading dock."*
- **Expected Matches:** Includes **Olive District** (`BM-0146`, Marathahalli, ₹2.19 crore), **Evergreen Integrated Park** (`BM-0150`, Marathahalli, ₹4.74 crore), **Parkside District 186** (`BM-0186`, Electronic City, ₹9.09 crore).

## F. Context Switching & Image Memory
- **Customer:** *"Show me the same pictures for Brookfield Point."*
- **Expected:** Robot retains interior+exterior intent and displays Brookfield Point's applicable interior & exterior references.

## G. Appointment Booking & Visitor Pass
- **Customer:** *"Book a site visit for Southpoint Court for day after tomorrow at 11 AM."*
- **Robot:** Reads back exact property, dynamically calculated future date, and `11:00 AM - 12:00 PM`, asking once for confirmation.
- **Customer:** *"Yes, confirmed."*
- **Expected:** Immediate server-side commit, unique `VIS-*` Visiting ID, inline Digital Visitor Pass, and **Download Visitor Pass PDF** (`Visitor_Pass_<VIS_ID>.pdf`).

## H. My Property Visits & Conversation PDF
1. Scroll to **My Property Visits** to confirm the new visit appears alongside existing visits, with **Reschedule** and **Cancel Visit** controls.
2. Click **Download Conversation PDF** to export `conversation-<ref>.pdf`.
