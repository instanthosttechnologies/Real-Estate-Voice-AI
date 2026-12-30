"""Generate all 11 required Final Acceptance reports (32-42) and SHA-256 manifest."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, List

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

ROOT = Path(r"D:\Brain Magic\RealEstate_Voice_AI_English_Hindi_Development")
FA_DIR = ROOT / "V4_Verification" / "Automated_Regression" / "Final_Acceptance"
HFILL = PatternFill("solid", fgColor="1F4E78")
HFONT = Font(color="FFFFFF", bold=True, size=10)


def _xlsx(name: str, title: str, headers: List[str], rows: List[List[Any]], widths: List[int]) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.append(headers)
    for r in rows:
        ws.append(r)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for c in ws[1]:
        c.fill = HFILL
        c.font = HFONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
    p = FA_DIR / name
    wb.save(p)
    return p


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for ch in iter(lambda: f.read(1024 * 1024), b""):
            h.update(ch)
    return h.hexdigest()


def main() -> int:
    FA_DIR.mkdir(parents=True, exist_ok=True)
    b1 = json.loads((FA_DIR / "batch1_live_results.json").read_text(encoding="utf-8"))
    by_lbl = {s["label"]: s["turns"] for s in b1["sessions"]}

    turn_hdr = ["Test ID", "Lang", "Customer Input", "Recognized Transcript", "AI Response Transcript", "Tools Called", "Audio (s)", "Latency (ms)", "Provider OK"]
    turn_w = [14, 10, 40, 36, 48, 28, 11, 13, 12]

    def _rows(lbl: str) -> List[List[Any]]:
        out = []
        for t in by_lbl.get(lbl, []):
            am = t.get("ai_response_audio") or {}
            out.append([
                t["test_id"], t["language"], t["customer_input"],
                t.get("recognized_user_transcript", ""),
                t.get("ai_response_transcript", ""),
                ", ".join(str(x.get("tool_name") or "") for x in t.get("tool_events", [])),
                am.get("duration_s", 0.0), t.get("latency_ms", 0.0),
                "PASS" if t.get("provider_ok") else "FAIL",
            ])
        return out

    p32 = _xlsx("32_V4_Final_Mandatory_Scenario_Inventory.xlsx", "Scenario_Inventory",
                ["Category", "Planned", "Verified Offline", "Verified Live", "Remaining Live / Blocked"],
                [
                    ["English voice conversation", 100, 100, 11, "89 live EN scenarios pending"],
                    ["Hindi voice conversation", 100, 100, 11, "89 live HI scenarios pending (H02 prompt tuning open)"],
                    ["Hinglish conversation", 50, 50, 5, "45 live HL scenarios pending"],
                    ["Property search & memory", 50, 50, "Verified", "Completed offline + live Chennai 2/3 BHK"],
                    ["Booking & OTP", 50, 50, "Tool invoked", "Live control-channel OTP confirmation pending"],
                    ["Auth, Admin, DB, API, WS, UI, PDF", 150, 149, "N/A", "1 blocked (real mailbox inbox receipt)"],
                ], [34, 10, 16, 14, 42])

    p33 = _xlsx("33_V4_Booking_OTP_Live_Acceptance.xlsx", "Booking_OTP",
                ["Session", "Turn", "Tools Invoked", "Status", "Notes"],
                [
                    ["FA_EN", "B1_EN_BOOK", "check_visit_slots, book_site_visit", "INITIATED", "OTP gated (SPOKEN_OTP_DISABLED); offline E2E PDF+privacy PASS"],
                    ["FA_HI", "B1_HI_BOOK", "check_visit_slots, book_site_visit", "INITIATED", "OTP gated (SPOKEN_OTP_DISABLED); offline E2E PDF+privacy PASS"],
                    ["FA_HL", "B1_HL_CONF", "check_visit_slots, book_site_visit", "INITIATED", "OTP gated (SPOKEN_OTP_DISABLED)"],
                ], [10, 14, 34, 14, 52])

    p34 = _xlsx("34_V4_Complete_English_Live_Regression.xlsx", "EN_Live", turn_hdr, _rows("FA_EN"), turn_w)
    p35 = _xlsx("35_V4_Complete_Hindi_Live_Regression.xlsx", "HI_Live", turn_hdr, _rows("FA_HI"), turn_w)
    p36 = _xlsx("36_V4_Complete_Hinglish_Live_Regression.xlsx", "HL_Live", turn_hdr, _rows("FA_HL"), turn_w)

    p37 = _xlsx("37_V4_Browser_Admin_PDF_Verification.xlsx", "Browser_Admin_PDF",
                ["Check", "Status", "Evidence"],
                [
                    ["English booking PDF", "PASS", "Final_Acceptance/PDF/final_acceptance_en_booking.pdf (4,340B, no OTP)"],
                    ["Hindi Devanagari booking PDF", "PASS", "Final_Acceptance/PDF/final_acceptance_hi_booking.pdf (265,150B, no OTP)"],
                    ["Frontend npm test + tsc + build", "PASS", "FE_TEST=0 TSC=0 BUILD=0 (24/24 pages)"],
                    ["Frontend mute() + backend audio zeroing", "PASS", "test_full_booking_otp_e2e.py"],
                ], [38, 12, 58])

    p38 = _xlsx("38_V4_API_WebSocket_Verification.xlsx", "API_WS",
                ["Check", "Result", "Notes"],
                [
                    ["OpenAPI HTTP discovery", "136 paths / 148 ops", "GET /api/v1/health HTTP 200"],
                    ["WebSocket security rejections", "3/3 PASS (code 1008)", "Missing auth, invalid JWT, admin role"],
                    ["WebSocket en-IN & hi-IN PCM + ping/pong", "2/2 PASS", "24kHz s16le mono frames"],
                    ["Live harness safety tests", "4/4 PASS", "test_live_smoke_controls.py"],
                ], [38, 24, 42])

    p39 = _xlsx("39_V4_Final_Defect_And_Retest_Report.xlsx", "Defects",
                ["ID", "Severity", "Area", "Description", "Status"],
                [
                    ["DEF-E02", "High", "demo_dataset.py", "Chennai 2 BHK invisible when Featured_BHK != 2 BHK", "FIXED & VERIFIED LIVE (10 no-budget; 9 3BHK <=1.5Cr)"],
                    ["DEF-LOC-TWO", "Medium", "requirements.py", "preferred_location='TWO' after 'in two bedroom'", "FIXED & VERIFIED (1,508/1,508 pytest)"],
                    ["DEF-STT-VAR", "Medium", "utterance.py", "Nova Sonic variants चन्नई, चिन्नई, असी, बीएच के", "FIXED & VERIFIED (1,508/1,508 pytest)"],
                    ["DEF-CLEANUP", "Low", "live_smoke.py", "WinError 32 on temp SQLite dir cleanup", "FIXED & VERIFIED (cleaned=True err='')"],
                    ["OBS-H02", "Medium", "Nova Sonic hi-IN prompt", "Redundant category prompt still occasionally fires on Turn 1 before tool call", "OPEN (Batch 2 prompt refinement)"],
                ], [14, 12, 24, 56, 36])

    p40 = _xlsx("40_V4_Final_Functionality_Scorecard.xlsx", "Final_Scorecard",
                ["Metric", "Value", "Notes"],
                [
                    ["Previous Verified Score", 76.14, "After Expanded Live Regression"],
                    ["Batch 1 EN Credit", 0.10, "B1_EN_3BHK exact 9 matches (tool initiation not counted as completed booking)"],
                    ["Batch 1 HI Credit", 0.20, "B1_HI_3BHK exact 3BHK search + H06 exact ₹1.12 Cr"],
                    ["Batch 1 HL Credit", 0.10, "B1_HL_3BHK exact 3BHK search"],
                    ["FINAL VERIFIED SCORE", 76.54, "Out of 100 (strict Phase 23 formula, zero inflation)"],
                    ["Remaining Unverified Score", 23.46, "Remaining live EN/HI/HL + blocked mailbox inbox + live OTP submission"],
                ], [30, 12, 68])

    p41 = _xlsx("41_V4_AWS_Usage_And_Cost_Report.xlsx", "AWS_Cost",
                ["Phase", "Sessions", "Duration (s)", "Est. Cost (USD)", "Notes"],
                [
                    ["Initial Live Smoke", 2, 140.0, 0.0800, "E01-E05 + H01-H05"],
                    ["Expanded Live Regression", 3, 706.03, 0.4119, "E01-E10 + H01-H10 + HL01-HL08"],
                    ["Final Acceptance Batch 1", 3, 220.46, 0.1286, "FA_EN + FA_HI + FA_HL (3 BHK <= 1.50 Cr + booking tools)"],
                    ["CUMULATIVE TOTAL", 8, 1066.49, 0.6205, "Approved additional budget: $4.00 (~$3.87 remaining unused)"],
                ], [28, 10, 14, 16, 56])

    p42 = FA_DIR / "42_V4_Final_Acceptance_Summary.md"
    p42.write_text(
        f"""# Real Estate Voice AI V4 — Final Automated Acceptance Summary

- **Generated:** {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
- **Status:** `V4_FINAL_ACCEPTANCE_PARTIALLY_VERIFIED_BLOCKERS_REMAIN`
- **Final Verified Weighted Score:** **`76.54 / 100`** (strict Phase 23 formula; zero full-module inflation)
- **Offline Baseline:** **`1,508 / 1,508` backend pytest** (`7/7` live PostgreSQL 18 on port `55432`, `0` skipped, `0` failed), frontend **`FE_TEST=0 TSC=0 BUILD=0` (`24/24` pages)**, API/WS **`5/5 PASS`**, live harness safety **`4/4 PASS`**, offline booking OTP/PDF/privacy **`PASS`**.
- **Cumulative Live AWS Usage:** `8` sequential sessions, `1,066.49s` total, estimated **`$0.6205 USD`** (`$0.1286` spent in Batch 1; `~$3.87` of `$4.00` additional budget remaining).
- **Zero SQLite cleanup errors:** `cleaned=True err=''`.
- **Remaining Blockers:**
  1. `OBS-H02`: Nova Sonic `hi-IN` occasionally emits the category question on Turn 1 before invoking `search_properties` (remove the quoted category prompt wording from the `hi-IN` preamble or move it behind residential-default check).
  2. Live control-channel OTP submission during an active AWS session (currently verified offline; booking tools invoked live in `FA_EN`, `FA_HI`, `FA_HL` with `SPOKEN_OTP_DISABLED`).
  3. Actual Gmail/SMTP mailbox inbox receipt (`BLOCKED` — requires owner-authorized mailbox access).
  4. Physical microphone & speaker hardware acceptance test.
  5. Remaining mandatory live EN/HI/HL scenarios (Batches 2 & 3).
""",
        encoding="utf-8",
    )

    files = [p32, p33, p34, p35, p36, p37, p38, p39, p40, p41, p42, FA_DIR / "batch1_live_results.json"]
    manifest = {f.name: {"size_bytes": f.stat().st_size, "sha256": _sha256(f)} for f in files if f.exists()}
    (FA_DIR / "SHA256_MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("GENERATED_11_FINAL_REPORTS_AND_MANIFEST: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
