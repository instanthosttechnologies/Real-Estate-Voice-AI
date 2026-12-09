# Admin Demonstration Script

## A. Admin Login & Dashboard Overview
1. Open `http://localhost:3001/admin` and sign in with an authorized Admin account.
2. Verify KPI cards show live database totals (baseline before new demo bookings: 7 customers, 3 confirmed appointments `VIS-20261208-EDDF08`, `VIS-20261210-545BF9`, `VIS-20261211-85C0B6`).
3. Confirm Admin Dashboard displays zero raw customer audio or conversation transcripts (privacy boundary).

## B. Admin Calendar & Today View
1. Open `http://localhost:3001/admin/calendar`.
2. Click **Today** and verify it jumps to the actual current calendar date.
3. Verify confirmed appointments appear on their scheduled dates with Visiting ID, property name, customer name, and time slot.

## C. Reschedule & Cancel Workflow (Use a Test/Demo Booking Only)
1. Select a newly created demo appointment (do NOT modify `VIS-20261208-EDDF08`, `VIS-20261210-545BF9`, or `VIS-20261211-85C0B6`).
2. Click **Reschedule**, pick a future date/slot, confirm, and verify status updates to `rescheduled` while preserving the `VIS-*` ID.
3. Click **Cancel**, provide an optional reason, confirm, and verify status updates to `cancelled` and associated scheduled reminders transition to `cancelled`.

## D. Internal Reminder Lifecycle
1. Inspect the Reminders panel on `/admin/calendar` to verify 24-hour and 1-hour reminder records (`scheduled` / `delivered` / `cancelled`).
2. Note: Reminder delivery is recorded internally in SQLite audit logs; external SMS/email/WhatsApp delivery is not enabled in this build.
