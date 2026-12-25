"""Subprocess helpers: run ffmpeg/ffprobe/python safely and quietly on Windows."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any, List, Optional, Union

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run(
    cmd: List[Union[str, Path, Any]],
    capture: bool = True,
    check: bool = True,
    timeout: Optional[int] = None,
    console: bool = False,
) -> subprocess.CompletedProcess:
    """Run a command. console=True opens a visible console window (for long interactive jobs)."""
    cmd = [str(c) for c in cmd]
    env = dict(os.environ)
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    flags = 0x00000010 if console else CREATE_NO_WINDOW  # CREATE_NEW_CONSOLE or hidden
    return subprocess.run(
        cmd,
        capture_output=capture,
        creationflags=flags,
        check=check,
        timeout=timeout,
        env=env,
    )


def run_text(cmd, timeout: Optional[int] = None) -> str:
    """Run a command, return stdout+stderr as text (ffmpeg logs to stderr).

    Raises RuntimeError with the tail of stderr on non-zero exit.
    """
    proc = run(cmd, capture=True, check=False, timeout=timeout)
    out = (proc.stdout or b"").decode("utf-8", errors="replace")
    err = (proc.stderr or b"").decode("utf-8", errors="replace")
    if proc.returncode != 0:
        tail = err.strip()[-2000:] or out.strip()[-2000:]
        raise RuntimeError(
            "command failed (code %d): %s\n%s"
            % (proc.returncode, " ".join(str(c) for c in cmd[:4]), tail)
        )
    return out + err


def spawn_detached(cmd) -> int:
    """Spawn a detached console process (used from inside Resolve so its UI is not blocked)."""
    cmd = [str(c) for c in cmd]
    env = dict(os.environ)
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    proc = subprocess.Popen(
        cmd,
        creationflags=0x00000010,  # CREATE_NEW_CONSOLE
        env=env,
    )
    return proc.pid
