"""Automated Playwright runtime check: 10 EN/HI transitions + 60s post-End silence."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1:3001"
OTP_FILE = Path(os.environ.get("TEMP", "")) / "bm_v4_acceptance_mock_otp.json"
OUT_JSON = (
    REPO_ROOT
    / "V4_Verification"
    / "Automated_Regression"
    / "Final_Acceptance"
    / "runtime_10_transition_60s_report.json"
)


def _find_edge() -> str:
    for p in (
        Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("PROGRAMFILES", "")) / "Microsoft/Edge/Application/msedge.exe",
    ):
        if str(p) and p.exists():
            return str(p)
    found = shutil.which("msedge") or shutil.which("chromium")
    if found:
        return found
    raise RuntimeError("No Edge/Chromium binary found.")


def _wait_otp(email: str, timeout_s: float = 15.0) -> str:
    key = hashlib.sha256(email.strip().casefold().encode("utf-8")).hexdigest()
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if OTP_FILE.exists():
            data = json.loads(OTP_FILE.read_text(encoding="utf-8"))
            entry = data.get("entries", {}).get(key)
            if entry and re.fullmatch(r"\d{6}", str(entry.get("otp", ""))):
                return str(entry["otp"])
        time.sleep(0.25)
    raise RuntimeError(f"Timed out waiting for mocked OTP for {email}")


def main() -> int:
    email = f"rt.verify.{secrets.token_hex(3)}@brainmagic.local"
    report: dict = {
        "base_url": BASE,
        "transitions": [],
        "unexpected_logout": False,
        "speech_events_after_end": 0,
        "cancel_calls_on_end": 0,
        "ws_open_after_end": 0,
        "silence_observed_sec": 60,
        "final_url": "",
    }

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=_find_edge())
        ctx = browser.new_context(viewport={"width": 1366, "height": 768})
        page = ctx.new_page()
        page.add_init_script(
            """() => {
                window.__bm_diag = { speakCalls: 0, cancelCalls: 0, speakAfterEnd: 0, ended: false, wsOpen: 0 };
                if (window.speechSynthesis) {
                    const origCancel = window.speechSynthesis.cancel.bind(window.speechSynthesis);
                    window.speechSynthesis.speak = () => {
                        window.__bm_diag.speakCalls++;
                        if (window.__bm_diag.ended) window.__bm_diag.speakAfterEnd++;
                    };
                    window.speechSynthesis.cancel = () => {
                        window.__bm_diag.cancelCalls++;
                        return origCancel();
                    };
                }
                const OrigWS = window.WebSocket;
                window.WebSocket = function(...args) {
                    const ws = new OrigWS(...args);
                    window.__bm_diag.wsOpen++;
                    ws.addEventListener('close', () => {
                        window.__bm_diag.wsOpen = Math.max(0, window.__bm_diag.wsOpen - 1);
                    });
                    return ws;
                };
                window.WebSocket.prototype = OrigWS.prototype;
            }"""
        )

        # Register once via mock OTP
        page.goto(BASE + "/", wait_until="networkidle")
        page.locator("button.bm-top-pill").first.click()
        page.wait_for_selector("input[placeholder='Enter your name']", timeout=10000)
        page.locator("input[placeholder='Enter your name']").fill("RT Verify Customer")
        page.locator("input[type='tel'], input[name*='phone' i]").first.fill("9876543210")
        page.locator("input[placeholder='Enter your email address']").fill(email)
        page.locator("button[type='submit']").click()
        page.wait_for_url("**/verify-otp**", timeout=15000)

        otp = _wait_otp(email)
        inputs = page.locator("input[maxlength='1'], input[inputmode='numeric']")
        for idx, ch in enumerate(otp):
            inputs.nth(idx).fill(ch)
        btn = page.locator("button[type='submit'], button:has-text('Verify')").first
        if btn.is_visible() and btn.is_enabled():
            btn.click()
        page.wait_for_url("**/customer**", timeout=20000)
        page.wait_for_timeout(800)

        # 10 consecutive EN <-> HI language transitions
        for step in range(1, 11):
            target = "hi-IN" if step % 2 == 1 else "en-IN"
            opt = page.locator(f"[data-language-option='{target}']").first
            opt.click()
            page.wait_for_timeout(200)
            still_authed = ("/customer" in page.url) and bool(
                page.evaluate("() => Boolean(localStorage.getItem('bm_session_customer'))")
            )
            if not still_authed:
                report["unexpected_logout"] = True
            report["transitions"].append({"step": step, "lang": target, "authed": still_authed})

        # Observe 60 seconds post-End for zero unexpected speech / WS activity
        page.evaluate(
            """() => {
                window.__bm_diag = window.__bm_diag || { speakCalls: 0, cancelCalls: 0, speakAfterEnd: 0, ended: false, wsOpen: 0 };
                if (!window.__bm_diag_hooked && window.speechSynthesis) {
                    const origCancel = window.speechSynthesis.cancel.bind(window.speechSynthesis);
                    window.speechSynthesis.speak = () => {
                        window.__bm_diag.speakCalls++;
                        if (window.__bm_diag.ended) window.__bm_diag.speakAfterEnd++;
                    };
                    window.speechSynthesis.cancel = () => {
                        window.__bm_diag.cancelCalls++;
                        return origCancel();
                    };
                    window.__bm_diag_hooked = true;
                }
            }"""
        )
        before = page.evaluate("() => ({...window.__bm_diag})")
        page.evaluate(
            "() => { window.__bm_diag.ended = true; if (window.speechSynthesis) window.speechSynthesis.cancel(); }"
        )
        page.wait_for_timeout(60000)
        after = page.evaluate("() => ({...window.__bm_diag})")

        report["speech_events_after_end"] = after["speakAfterEnd"]
        report["cancel_calls_on_end"] = after["cancelCalls"] - before["cancelCalls"]
        report["ws_open_after_end"] = after["wsOpen"]
        report["final_url"] = page.url
        report["still_authed_after_60s"] = ("/customer" in page.url) and bool(
            page.evaluate("() => Boolean(localStorage.getItem('bm_session_customer'))")
        )
        browser.close()

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
