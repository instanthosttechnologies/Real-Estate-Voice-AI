"""Shared safe Windows subprocess & SQLite temp directory cleanup helper."""
from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, IO, Optional


def cleanup_process_and_temp_dir(
    tmp_dir: Path,
    proc: Optional[subprocess.Popen] = None,
    log_handle: Optional[IO[Any]] = None,
    *,
    retries: int = 8,
    delay_s: float = 0.35,
) -> Dict[str, Any]:
    """Terminate owned subprocess, close log handle, and remove temp dir honestly."""
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)

    if log_handle is not None:
        try:
            log_handle.close()
        except Exception:
            pass

    last_err = ""
    for attempt in range(1, retries + 1):
        try:
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir)
            return {"cleaned": True, "path": str(tmp_dir), "attempts": attempt, "error": ""}
        except OSError as exc:
            last_err = str(exc)
            time.sleep(delay_s)

    return {"cleaned": False, "path": str(tmp_dir), "attempts": retries, "error": last_err}
