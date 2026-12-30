"""Report generator for all 12 required V4 Automated Regression reports (Phase 26)."""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from .config import EVIDENCE_ROOT, SCORING_WEIGHTS

HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=10)
PASS_FILL = PatternFill("solid", fgColor="E2EFDA")
FAIL_FILL = PatternFill("solid", fgColor="FCE4D6")
BLOCK_FILL = PatternFill("solid", fgColor="FFF2CC")
NOT_EXEC_FILL = PatternFill("solid", fgColor="EDEDED")


def _style_sheet(ws, col_widths: List[int] | None = None) -> None:
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for cell in ws[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    if col_widths:
        for idx, w in enumerate(col_widths, 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(idx)].width = w


def _status_fill(status: str):
    s = (status or "").upper()
    if s == "PASS":
        return PASS_FILL
    if s == "FAIL":
        return FAIL_FILL
    if s == "BLOCKED":
        return BLOCK_FILL
    return NOT_EXEC_FILL


def _write_scenario_xlsx(path: Path, title: str, rows: List[Dict[str, Any]]) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title[:31]
    headers = [
        "Test ID",
        "Category",
        "Scoring Module",
        "Language",
        "Preconditions",
        "Customer Input",
        "Hindi Input",
        "Roman Hindi",
        "English Translation",
        "Expected Intent",
        "Expected Behavior",
        "Expected Dataset Result",
        "Actual Response",
        "Actual Transcript",
        "Audio Evidence",
        "Response Time (ms)",
        "Execution Mode",
        "Status",
        "Notes / Defect Ref",
        "Retest Result",
    ]
    ws.append(headers)
    for r in rows:
        ws.append([
            r.get("test_id", ""),
            r.get("category", ""),
            r.get("module", ""),
            r.get("language", ""),
            r.get("preconditions", ""),
            r.get("customer_input", ""),
            r.get("hindi_input", ""),
            r.get("roman_hindi", ""),
            r.get("english_translation", ""),
            r.get("expected_intent", ""),
            r.get("expected_behavior", ""),
            r.get("expected_dataset_result", ""),
            str(r.get("actual_response", ""))[:1000],
            str(r.get("actual_transcript", ""))[:1000],
            r.get("audio_evidence", ""),
            r.get("response_time_ms", 0),
            r.get("execution_mode", ""),
            r.get("status", "NOT EXECUTED"),
            str(r.get("notes", ""))[:500],
            r.get("retest_result", ""),
        ])
        cell = ws.cell(row=ws.max_row, column=18)
        cell.fill = _status_fill(r.get("status", ""))
    _style_sheet(ws, [10, 26, 28, 10, 26, 36, 32, 32, 34, 18, 30, 24, 38, 34, 28, 14, 16, 13, 30, 14])
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def _write_kv_xlsx(path: Path, title: str, headers: List[str], rows: List[List[Any]], widths: List[int]) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.append(headers)
    for row in rows:
        ws.append(row)
    _style_sheet(ws, widths)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def generate_all_reports(
    results: List[Dict[str, Any]],
    meta: Dict[str, Any],
    defects: List[Dict[str, Any]] | None = None,
) -> Dict[str, str]:
    """Generate all 12 Phase 26 reports + JSON + SHA-256 manifest."""
    report_dir = EVIDENCE_ROOT / "Test_Reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    defects = defects or []

    # Group by module for strict Phase 23 formula-based scorecard
    by_module: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in results:
        by_module[r["module"]].append(r)

    # 1. 01_V4_Master_Functionality_Scorecard.xlsx (with Excel formulas!)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Master_Scorecard"
    ws.append([
        "Functional Module",
        "Max Score",
        "Planned Scenarios",
        "Executed",
        "Verified Passed",
        "Failed",
        "Blocked",
        "Skipped",
        "Not Executed",
        "Execution Coverage %",
        "Verified Module Score",
        "Notes",
    ])
    live_voice_modules = {
        "English voice conversation",
        "Hindi voice conversation",
        "Hinglish understanding",
    }
    row_idx = 2
    for mod_name, max_score in SCORING_WEIGHTS.items():
        m_rows = by_module.get(mod_name, [])
        planned = len(m_rows)
        # Strict Phase 23 rule: live voice credit requires ACTUAL LIVE execution, NOT mocked/offline-only.
        if mod_name in live_voice_modules:
            verified_passed = sum(
                1 for x in m_rows
                if x.get("status") == "PASS" and str(x.get("execution_mode", "")).startswith("LIVE")
            )
            note = "Live AWS voice approval pending (0 credit for mocked/offline-only per Phase 23)"
        else:
            verified_passed = sum(1 for x in m_rows if x.get("status") == "PASS")
            note = "Verified via automated offline execution"
        failed = sum(1 for x in m_rows if x.get("status") == "FAIL")
        blocked = sum(1 for x in m_rows if x.get("status") == "BLOCKED")
        skipped = sum(1 for x in m_rows if x.get("status") == "SKIPPED")
        not_exec = sum(1 for x in m_rows if x.get("status") == "NOT EXECUTED")
        executed = planned - not_exec - skipped

        ws.append([
            mod_name,
            max_score,
            planned,
            executed,
            verified_passed,
            failed,
            blocked,
            skipped,
            not_exec,
            f"=IF(C{row_idx}=0,0,ROUND(D{row_idx}/C{row_idx}*100,1))",
            f"=IF(C{row_idx}=0,0,ROUND(B{row_idx}*E{row_idx}/C{row_idx},2))",
            note,
        ])
        row_idx += 1

    last_data_row = row_idx - 1
    ws.append([
        "TOTAL (Current Scope)",
        f"=SUM(B2:B{last_data_row})",
        f"=SUM(C2:C{last_data_row})",
        f"=SUM(D2:D{last_data_row})",
        f"=SUM(E2:E{last_data_row})",
        f"=SUM(F2:F{last_data_row})",
        f"=SUM(G2:G{last_data_row})",
        f"=SUM(H2:H{last_data_row})",
        f"=SUM(I2:I{last_data_row})",
        f"=IF(C{row_idx}=0,0,ROUND(D{row_idx}/C{row_idx}*100,1))",
        f"=SUM(K2:K{last_data_row})",
        "Mid-call language switching tracked separately outside 100-point scope",
    ])
    for c in range(1, 13):
        ws.cell(row=row_idx, column=c).font = Font(bold=True)
    _style_sheet(ws, [34, 11, 16, 11, 15, 10, 10, 10, 13, 19, 19, 52])

    # Summary metrics tab
    ws2 = wb.create_sheet("Separate_Metrics")
    ws2.append(["Metric", "Value", "Detail"])
    for k, v, d in meta.get("separate_metrics", []):
        ws2.append([k, v, d])
    _style_sheet(ws2, [38, 18, 60])

    # Outstanding / Out-of-scope tab
    ws3 = wb.create_sheet("Pending_And_Limits")
    ws3.append(["Item", "Status", "Notes"])
    ws3.append(["Mid-call language switching", "OUT OF CURRENT SCOPE (DISABLED)", "_live_language_switch_enabled = False; reported separately per Phase 07/23"])
    ws3.append(["Physical microphone & speaker test", "NOT PHYSICALLY TESTED", "Automated PCM + CDP simulation used; physical mic/speaker hardware test pending"])
    ws3.append(["Live AWS English voice (E01-E05)", "PENDING OWNER APPROVAL", "Mode B prepared; no paid AWS calls made"])
    ws3.append(["Live AWS Hindi voice (H01-H05)", "PENDING OWNER APPROVAL", "Mode B prepared; no paid AWS calls made"])
    ws3.append(["Actual Gmail/SMTP inbox receipt", "BLOCKED (MAILBOX ACCESS)", "SMTP config keys present; inbox receipt requires owner-authorized mailbox check"])
    _style_sheet(ws3, [34, 28, 68])

    p01 = report_dir / "01_V4_Master_Functionality_Scorecard.xlsx"
    wb.save(p01)

    # 2. 02_V4_500_Scenario_Regression_Report.xlsx
    p02 = report_dir / "02_V4_500_Scenario_Regression_Report.xlsx"
    _write_scenario_xlsx(p02, "All_500_Scenarios", results)

    # 3. 03_V4_English_Voice_Regression.xlsx
    p03 = report_dir / "03_V4_English_Voice_Regression.xlsx"
    _write_scenario_xlsx(p03, "English_Voice_100", [r for r in results if r["category"] == "English voice conversation"])

    # 4. 04_V4_Hindi_Voice_Regression.xlsx
    p04 = report_dir / "04_V4_Hindi_Voice_Regression.xlsx"
    _write_scenario_xlsx(p04, "Hindi_Voice_100", [r for r in results if r["category"] == "Hindi voice conversation"])

    # 5. 05_V4_Hinglish_Voice_Regression.xlsx
    p05 = report_dir / "05_V4_Hinglish_Voice_Regression.xlsx"
    _write_scenario_xlsx(p05, "Hinglish_50", [r for r in results if r["category"] == "Hinglish conversation"])

    # 6. 06_V4_API_WebSocket_Verification.xlsx
    p06 = report_dir / "06_V4_API_WebSocket_Verification.xlsx"
    _write_scenario_xlsx(p06, "API_WS_Security", [r for r in results if r["category"] == "API, security and error recovery"])

    # 7. 07_V4_Booking_OTP_Verification.xlsx
    p07 = report_dir / "07_V4_Booking_OTP_Verification.xlsx"
    _write_scenario_xlsx(p07, "Booking_And_OTP", [r for r in results if r["category"] in ("Appointment and site visit booking", "Authentication and OTP")])

    # 8. 08_V4_Admin_Database_Verification.xlsx
    p08 = report_dir / "08_V4_Admin_Database_Verification.xlsx"
    _write_scenario_xlsx(p08, "Admin_And_DB", [r for r in results if r["category"] == "Admin portal and database"])

    # 9. 09_V4_Browser_PDF_Verification.xlsx
    p09 = report_dir / "09_V4_Browser_PDF_Verification.xlsx"
    _write_scenario_xlsx(p09, "Browser_And_PDF", [r for r in results if r["category"] == "UI and PDF verification"])

    # 10. 10_V4_Defect_And_Retest_Report.xlsx
    p10 = report_dir / "10_V4_Defect_And_Retest_Report.xlsx"
    defect_rows = [
        [d.get("id"), d.get("severity"), d.get("module"), d.get("title"), d.get("root_cause"), d.get("files"), d.get("status"), d.get("retest_result")]
        for d in defects
    ]
    _write_kv_xlsx(
        p10,
        "Defects_And_Retest",
        ["Defect ID", "Severity", "Module", "Title", "Root Cause", "Affected Files", "Status", "Retest Result"],
        defect_rows or [["NONE-001", "Info", "Current Run", "No new functional defects detected in offline run", "N/A", "N/A", "CLOSED", "PASS"]],
        [12, 12, 24, 38, 38, 34, 14, 14],
    )

    # 11. 11_V4_AWS_Usage_And_Cost_Report.xlsx
    p11 = report_dir / "11_V4_AWS_Usage_And_Cost_Report.xlsx"
    aws_rows = meta.get("aws_usage_rows") or [
        ["OFFLINE-MODE", "N/A", "mock", "0", "0", "$0.00", "No paid AWS calls executed; awaiting owner approval for LiveSmoke (1 EN + 1 HI, max 300s/session)"],
    ]
    _write_kv_xlsx(
        p11,
        "AWS_Usage_Cost",
        ["Session ID", "Language", "Provider", "Duration (s)", "Turns", "Estimated Cost (USD)", "Notes"],
        aws_rows,
        [20, 12, 14, 14, 10, 22, 60],
    )

    # Compute summary numbers for MD report
    total = len(results)
    passed = sum(1 for r in results if r.get("status") == "PASS")
    failed = sum(1 for r in results if r.get("status") == "FAIL")
    blocked = sum(1 for r in results if r.get("status") == "BLOCKED")
    skipped = sum(1 for r in results if r.get("status") == "SKIPPED")
    not_exec = sum(1 for r in results if r.get("status") == "NOT EXECUTED")
    weighted_score = 0.0
    for mod_name, max_score in SCORING_WEIGHTS.items():
        m_rows = by_module.get(mod_name, [])
        if not m_rows:
            continue
        if mod_name in live_voice_modules:
            vp = sum(1 for x in m_rows if x.get("status") == "PASS" and str(x.get("execution_mode", "")).startswith("LIVE"))
        else:
            vp = sum(1 for x in m_rows if x.get("status") == "PASS")
        weighted_score += round(max_score * vp / len(m_rows), 2)
    weighted_score = round(weighted_score, 2)

    # 12. 12_V4_Final_Regression_Summary.md
    p12 = report_dir / "12_V4_Final_Regression_Summary.md"
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    md = f"""# Real Estate Voice AI V4 — Final Automated Regression Summary

- **Generated:** {ts}
- **Workspace:** `D:\\Brain Magic\\RealEstate_Voice_AI_English_Hindi_Development`
- **Branch:** `development/v4-hindi-complete`
- **Execution Mode:** `{meta.get("mode", "Offline")}`
- **Master Excel SHA-256:** `{meta.get("excel_sha256", "")}` (Valid: `{meta.get("excel_checksum_valid", False)}`)
- **Weighted Verified Score (Current Scope):** **{weighted_score} / 100**
- **Status:** `V4_AUTOMATED_REGRESSION_FRAMEWORK_COMPLETE_LIVE_ACCEPTANCE_PENDING`

## 500-Scenario Inventory Results

| Metric | Count |
|---|---:|
| Total Planned Scenarios | {total} |
| Passed | {passed} |
| Failed | {failed} |
| Blocked | {blocked} |
| Skipped | {skipped} |
| Not Executed | {not_exec} |

## Phase 23 Strict Scoring Note

Per Phase 23, **0 live-voice credit** is awarded for mocked or offline-only testing of English voice (10), Hindi voice (10), and Hinglish (5). Those 25 points remain pending explicit owner approval for controlled `LiveSmoke` execution against Amazon Nova 2.5 Sonic.

Mid-call language switching (`_live_language_switch_enabled = False`) is tracked separately outside this 100-point current-scope model.

## External Suites Summary

```json
{json.dumps(meta.get("external_suites", {}), indent=2)}
```

## Reports Generated

1. `01_V4_Master_Functionality_Scorecard.xlsx`
2. `02_V4_500_Scenario_Regression_Report.xlsx`
3. `03_V4_English_Voice_Regression.xlsx`
4. `04_V4_Hindi_Voice_Regression.xlsx`
5. `05_V4_Hinglish_Voice_Regression.xlsx`
6. `06_V4_API_WebSocket_Verification.xlsx`
7. `07_V4_Booking_OTP_Verification.xlsx`
8. `08_V4_Admin_Database_Verification.xlsx`
9. `09_V4_Browser_PDF_Verification.xlsx`
10. `10_V4_Defect_And_Retest_Report.xlsx`
11. `11_V4_AWS_Usage_And_Cost_Report.xlsx`
12. `12_V4_Final_Regression_Summary.md`
"""
    p12.write_text(md, encoding="utf-8")

    # Machine-readable JSON results + SHA-256 manifest
    json_path = report_dir / "v4_500_results.json"
    json_path.write_text(json.dumps({"meta": meta, "weighted_score": weighted_score, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest_files = [p01, p02, p03, p04, p05, p06, p07, p08, p09, p10, p11, p12, json_path]
    manifest = {f.name: {"size_bytes": f.stat().st_size, "sha256": _sha256(f)} for f in manifest_files if f.exists()}
    manifest_path = report_dir / "SHA256_MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return {
        "scorecard": str(p01),
        "all_500": str(p02),
        "summary_md": str(p12),
        "results_json": str(json_path),
        "manifest": str(manifest_path),
        "weighted_score": str(weighted_score),
    }
