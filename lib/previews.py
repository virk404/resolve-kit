"""Shared helpers for Phase 3 preview generators (stills, cache keys, safe names).

Everything here is local-only and stdlib + ffmpeg. Preview images are written under
the matching state sub-folder (state\\color\\preview, state\\variants\\preview,
state\\edl\\preview) so the Disk Cleaner footprint covers them like any other output.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Optional

from . import proc

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".m4v", ".webm", ".avi"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg"}
KEY_RE = re.compile(r"^[0-9a-f]{6,40}$")


def sha1_key(*parts) -> str:
    """Stable short key from path/mtime/params tuples."""
    h = hashlib.sha1()
    for part in parts:
        h.update(str(part).encode("utf-8", "replace"))
        h.update(b"|")
    return h.hexdigest()[:16]


def file_sig(path) -> str:
    """Signature of a local file: absolute path + size + mtime (empty when missing)."""
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return "missing"
    return "%s:%d:%d" % (str(p.resolve()).lower(), st.st_size, st.st_mtime_ns)


def safe_key(key: str) -> Optional[str]:
    key = str(key or "")
    return key if KEY_RE.match(key) else None


_BAD_NAME_CHARS = set('<>:"/\\|?*')


def safe_media_name(name: str, exts) -> Optional[str]:
    """A bare file name (no folders, drives, streams or traversal) with an allowed extension."""
    name = str(name or "")
    if not name or name.startswith(".") or ".." in name:
        return None
    if name != name.strip() or name.endswith("."):
        return None
    if any(ch in _BAD_NAME_CHARS or ord(ch) < 32 for ch in name):
        return None
    if Path(name).suffix.lower() not in set(exts):
        return None
    return name


def grab_still(media, t: float, out, vf: Optional[str] = None) -> Path:
    """Grab one frame with ffmpeg (fast seek) and save as JPEG (or the out extension)."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    if t and t > 0.001:
        cmd += ["-ss", "%.3f" % float(t)]
    cmd += ["-i", str(media), "-frames:v", "1"]
    if vf:
        cmd += ["-vf", vf]
    if out.suffix.lower() in (".jpg", ".jpeg"):
        cmd += ["-q:v", "3"]
    cmd += [str(out)]
    proc.run(cmd)
    return out


def human_size(n) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1024.0
    return "0 B"


def esc_lut_path(path) -> str:
    """Escape a Windows path for use inside an ffmpeg filter argument."""
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
