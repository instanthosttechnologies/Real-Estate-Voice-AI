# PHASE 10.3 STEP 3H.1 — FROZEN EVALUATION RECONCILIATION

- **Project:** `D:\Brain Magic\RealEstate_Agentic_Voice_AI_Development` (`main`)
- **Date:** 2026-12-15

---

## 1. Current Frozen Evaluation Results (After Step 3H.1 Fixes, Python 3.12.16)

| Evaluation | Result | Notes |
| --- | --- | --- |
| `phase10_3_audit_matrix.py` | `54/54` (`100.0%`) | 0 failures |
| `phase10_1_replay_diag.py` | `37/37 turns` | `REPLAY PASS` |
| `eval_phase10_3_step3c1_100.py` | `106/106` (`100.0%`) | 0 failures |
| `eval_phase10_3_batch1_200.py` | `200/200` (`100.0%`) + `40/40` holdout | 0 failures |
| `eval_phase10_3_frozen_200.py` | `189/200` (`94.5%`), `unrequested_img_rate=0/58` | `retain_other: 10`, `image_categories: 1` |
| `phase10_1_frozen_holdout_audit.py` | `134/160` (`83.75%`) | `search: 26` |

---

## 2. Reconciliation of the 26 Search Mismatches in `phase10_1_frozen_holdout_audit.py`

Inspection of `phase10_1_frozen_holdout_audit.py` (`generate_and_freeze`, lines 89–95) confirms why `134/160` differs from `160/160` without indicating a defect in `search_properties`:
1. The frozen generator derived `expected` IDs using **strict exact equality** on `Project_Type` (`str(p.get("Project_Type")).strip().lower() == ptype.lower()`) and `Property_Status` (`str(p.get("Property_Status")).strip().lower() == st.lower()`).
2. By contrast, `DemoDatasetService.search_properties` performs **semantic/subtype matching** across the 200-project workbook (e.g. matching `"Apartment"` with mixed-use apartment projects such as `BM-0158` in Mumbai; `"Office Building"` with commercial office / IT park entries in Coimbatore and Pune such as `BM-0138`, `BM-0166`, `BM-0141`; `"Warehouse Park"` with industrial/warehouse entries in Bengaluru such as `BM-0186`, `BM-0194`, `BM-0198`; and `"Residential Plots"` with `"Villa Plots"` in Hyderabad such as `BM-0183`, `BM-0187`, `BM-0191`, `BM-0195`, `BM-0199`).
3. All frozen expectations were preserved unmodified. These 26 strict-vs-semantic mismatches are unrelated to the live Chennai villa requirement-retention defect.
