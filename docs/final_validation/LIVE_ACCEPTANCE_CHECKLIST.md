# Combined Live Acceptance Checklist

All items below are **PENDING** combined manual live acceptance by the project owner (except Phase 1 booking & Admin Dashboard baseline already verified live). Do NOT modify `VIS-20261208-EDDF08`, `VIS-20261210-545BF9`, or `VIS-20261211-85C0B6`.

| Test ID | Objective | Customer Speech / Browser Action | Preconditions | Expected Result | Evidence Required | Actual Result | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **LA-01** | Startup & Health | Run `Start_BrainMagic_Development_Safe.bat` | Ports 8001/3001 free | `/health` healthy; Excel SHA-256 & DB verified | Console output + `/health` JSON | | PENDING |
| **LA-02** | Customer Login & Greeting | Login + OTP; click Start Voice | Registered customer | Personalized greeting; mic active only after click | Browser screenshot | | PENDING |
| **LA-03** | Residential Multi-Attr | *"2 BHK apartment in Bangalore below 80 lakh"* | Voice active | Returns 5 matches incl. Brookfield Point & Southpoint Court | Transcript + property cards | | PENDING |
| **LA-04** | Commercial Enquiry | *"Commercial office space in Chennai"* | Voice active | Asks business questions (no BHK); returns Chennai commercial matches | Transcript + property cards | | PENDING |
| **LA-05** | Industrial Enquiry | *"Industrial warehouse in Bangalore with truck parking"* | Voice active | Asks area/loading dock (no BHK/pool); returns industrial matches | Transcript + property cards | | PENDING |
| **LA-06** | Combined Images & Slots | *"Show interiors and exteriors of Southpoint Court"* | BM-0013 active | Displays 4 reference slots (2 Ext + 2 Int, 3 unique URLs) | Gallery screenshot | | PENDING |
| **LA-07** | Image Memory & Switch | *"Show the same pictures for Brookfield Point"* | Prior image intent | Retains interior+exterior intent for BM-0006 | Gallery screenshot | | PENDING |
| **LA-08** | Voice Latency & Barge-In | Interrupt robot mid-sentence; mute/unmute mic | Active Nova Sonic stream | Audio stops promptly on barge-in; mute keeps WS connected | Audio/WS observation | | PENDING |
| **LA-09** | WS Stability | Maintain 3+ min multi-turn conversation | Active WS | No unexpected 1006 disconnect; clean reconnect if dropped | Browser console / WS log | | PENDING |
| **LA-10** | Negative Confirmation | *"Book Southpoint Court tomorrow 11 AM"* -> *"No, don't book"* | Customer logged in | Zero appointments created | DB / My Visits check | | PENDING |
| **LA-11** | Positive Booking & Pass | *"Book Southpoint Court day after tomorrow 11 AM"* -> *"Yes, confirmed"* | Free slot | 1 confirmed appt, `VIS-*` ID, inline Visitor Pass, PDF downloads | Downloaded PDF + screenshot | | PENDING |
| **LA-12** | Conversation PDF | Click **Download Conversation PDF** | Active transcript | Valid paginated PDF, no JWTs or `[BookingDiag]` tags | Downloaded PDF inspection | | PENDING |
| **LA-13** | Customer Reschedule/Cancel | In **My Property Visits**, reschedule then cancel the LA-11 test booking | LA-11 booking exists | Status updates to `rescheduled` (same `VIS-*`), then `cancelled` | UI + DB status | | PENDING |
| **LA-14** | Admin Dashboard & Calendar | Open `/admin` and `/admin/calendar`, click **Today** | Admin logged in | Baseline 7 customers, 3 baseline appts intact; Today selects current date; reminders visible | Admin screenshots | | PENDING |
