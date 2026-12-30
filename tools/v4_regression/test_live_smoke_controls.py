"""Offline unit tests for live_smoke.py safety controls and cleanup (Tasks 04 & 06)."""
from __future__ import annotations

import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(r"D:\Brain Magic\RealEstate_Voice_AI_English_Hindi_Development")
sys.path.insert(0, str(ROOT))

from tools.v4_regression.live_smoke import (
    _safe_cleanup_temp_dir,
    evaluate_session_acceptance,
    evaluate_turn_business_ok,
)


def main() -> int:
    # 1. Provider OK but E02 pre-budget no-match -> functional_ok MUST be False
    e02 = evaluate_turn_business_ok(
        "E02",
        "I couldn't find published property matches in Chennai. Would you like to try another area?",
        10000,
        [],
    )
    assert e02["provider_ok"] is True
    assert e02["functional_ok"] is False
    assert "E02_pre_budget_chennai_no_match" in e02["failure_reasons"]

    # 2. Provider OK but H02 redundant category question -> functional_ok MUST be False
    h02 = evaluate_turn_business_ok(
        "H02",
        "क्या आप आवासीय, वाणिज्यिक या औद्योगिक प्रॉपर्टी देख रहे हैं?",
        10000,
        [],
    )
    assert h02["provider_ok"] is True
    assert h02["functional_ok"] is False
    assert "H02_redundant_category_question" in h02["failure_reasons"]

    # 3. Session acceptance MUST block Hindi when any English turn fails functionally
    sess = evaluate_session_acceptance([e02], 1, "")
    assert sess["provider_ok"] is True
    assert sess["functional_ok"] is False
    assert sess["session_ok"] is False

    # 4. Safe cleanup deletes disposable SQLite dir cleanly without ignoring errors
    tmp = Path(tempfile.mkdtemp(prefix="bm_v4_ls_ctrl_"))
    dbp = tmp / "test.sqlite3"
    con = sqlite3.connect(str(dbp))
    con.execute("CREATE TABLE x (id INT)")
    con.commit()
    con.close()
    res = _safe_cleanup_temp_dir(tmp)
    assert res["cleaned"] is True and not tmp.exists()

    print("LIVE_SMOKE_CONTROLS_OFFLINE: 4/4 PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
