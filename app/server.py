"""resolve-kit Studio - local desktop web app backend (stdlib only).

Serves a single-page UI on 127.0.0.1 and runs the resolve-kit CLI tools as
background jobs with live streamed output. Never binds to anything but
localhost; no cloud calls.
"""

from __future__ import annotations

import argparse
import atexit
import json
import mimetypes
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent
STATIC = APP_DIR / "static"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import cleaner  # noqa: E402
from lib import config as cfgmod  # noqa: E402
from lib import caption_styles as cs  # noqa: E402
from lib import caption_preview as cp  # noqa: E402
from lib import broll as brolllib  # noqa: E402
from lib import color as colorlib  # noqa: E402
from lib import previews  # noqa: E402
from lib import ramps  # noqa: E402
from lib import reframe as reframelib  # noqa: E402
from lib import roto  # noqa: E402
from lib import reelrecipe as recipelib  # noqa: E402
from lib import silence as silencelib  # noqa: E402

CLI_DIR = ROOT / "cli"
ALLOWED_TOOLS = {p.stem for p in CLI_DIR.glob("*.py") if not p.name.startswith("_")}
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAX_JOBS = 30
RESOLVE_CACHE = {"checked": 0.0, "running": False}
SUGGEST_CACHE = {}

KIND_EXTS = {
    "media": {".mp4", ".mov", ".mkv", ".m4v", ".webm", ".avi", ".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus"},
    "video": {".mp4", ".mov", ".mkv", ".m4v", ".webm", ".avi"},
    "audio": {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus"},
    "srt": {".srt"},
    "txt": {".txt"},
    "lut": {".cube", ".3dl", ".look"},
    "json": {".json"},
    "any": {".mp4", ".mov", ".mkv", ".m4v", ".webm", ".avi", ".wav", ".mp3",
            ".m4a", ".aac", ".flac", ".ogg", ".opus", ".srt", ".ass", ".txt",
            ".json", ".cube", ".3dl", ".look", ".png", ".jpg", ".jpeg"},
}

FILETYPES = {
    "media": [("Video & audio", "*.mp4 *.mov *.mkv *.m4v *.webm *.avi *.wav *.mp3 *.m4a *.aac *.flac *.ogg *.opus"), ("All files", "*.*")],
    "video": [("Video files", "*.mp4 *.mov *.mkv *.m4v *.webm *.avi"), ("All files", "*.*")],
    "audio": [("Audio files", "*.wav *.mp3 *.m4a *.aac *.flac *.ogg *.opus"), ("All files", "*.*")],
    "srt": [("Subtitles", "*.srt"), ("All files", "*.*")],
    "txt": [("Text", "*.txt"), ("All files", "*.*")],
    "lut": [("LUT files", "*.cube *.3dl *.look"), ("All files", "*.*")],
    "json": [("JSON", "*.json"), ("All files", "*.*")],
    "any": [("All files", "*.*")],
}

SCRIPT_DESC = {
    "kit_01_init_bins.py": ("Init bins", "Create the 5 standard bins under the Master bin (skips existing)."),
    "kit_03_captions_english.py": ("Captions - English", "Transcribe the open timeline with local Whisper, export V1 map + English SRT/ASS. Opens a new console."),
    "kit_04_captions_hinglish.py": ("Captions - Hinglish", "Hindi speech on the open timeline, romanized to Hinglish SRT/ASS. Opens a new console."),
    "kit_05_captions_punjabi.py": ("Captions - Punjabi", "Punjabi speech on the open timeline, romanized to Latin SRT/ASS. Opens a new console."),
    "kit_06_import_latest_srt.py": ("Import latest SRT to ST1", "Import the newest generated SRT and place it on subtitle track 1 of the current timeline."),
    "kit_07_silence_markers.py": ("Silence markers", "Detect dead air in the first V1 clip and add blue SILENCE markers."),
    "kit_08_scene_markers.py": ("Scene markers", "Detect visual scene changes and add cyan SCENE markers."),
    "kit_09_v1_cut_markers.py": ("V1 cut markers", "Add yellow CUT markers at every V1 clip boundary."),
    "kit_10_clear_markers.py": ("Clear markers", "Remove all markers from the current timeline."),
    "kit_12_styled_textplus_captions.py": ("Styled captions as Text+", "Place the latest captions as native, editable Text+ titles on an empty track above V1 using the Style Studio look (Fusion-rendered)."),
    "kit_13_speed_ramp.py": ("Speed ramp", "Apply the latest Edit Machine ramp inside Resolve: Orange ramp markers at each keyframe and a best-effort retime of the selected clip (uses the baked clip + EDL on free builds)."),
    "kit_14_rotoscope.py": ("Rotoscope", "Bring the latest Rotoscope result into Resolve: import the RGBA alpha cutout (+ luma matte) into the Media Pool and lay the cutout on V2 above the source clip on V1, aligned to the clip start."),
    "kit_15_reel_recipe.py": ("Reel Recipe", "Bring the latest Reel Recipe into Resolve: import the rebuilt draft, create a timeline, add coloured shot / cut / SFX / text markers and place captions.srt on ST1."),
}

# --------------------------------------------------------------------------
# Jobs
# --------------------------------------------------------------------------

JOBS = {}
JOB_ORDER = []
JOBS_LOCK = threading.Lock()


def deployed_scripts_dir() -> Path:
    appdata = os.environ.get("APPDATA") or ""
    return Path(appdata) / "Blackmagic Design" / "DaVinci Resolve" / "Support" / "Fusion" / "Scripts" / "Edit"


def resolve_running() -> bool:
    """Is Resolve.exe running? Cached for a few seconds, no API calls involved."""
    now = time.time()
    if now - RESOLVE_CACHE["checked"] < 4:
        return bool(RESOLVE_CACHE["running"])
    running = False
    try:
        if os.name == "nt":
            out = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq Resolve.exe", "/NH"],
                capture_output=True, text=True, timeout=6, creationflags=CREATE_NO_WINDOW,
            ).stdout or ""
            running = "resolve.exe" in out.lower()
        else:
            running = subprocess.run(
                ["pgrep", "-x", "Resolve"], capture_output=True, timeout=6,
            ).returncode == 0
    except Exception:
        running = False
    RESOLVE_CACHE.update(checked=now, running=running)
    return running


def _resolve_candidates():
    """Usual DaVinci Resolve install folders on this machine, most likely first."""
    cands = []
    env = os.environ.get("RESOLVE_INSTALL_DIR")
    if env:
        cands.append(Path(env))
    if os.name == "nt":
        for var in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
            base = os.environ.get(var)
            if base:
                cands.append(Path(base) / "Blackmagic Design" / "DaVinci Resolve")
                cands.append(Path(base) / "Blackmagic Design" / "DaVinci Resolve" / "Resolve")
        for letter in "CDEFGH":
            drive = Path(letter + ":\\")
            try:
                if drive.exists():
                    cands.append(drive / "Program Files" / "Blackmagic Design" / "DaVinci Resolve")
            except OSError:
                pass
    else:
        cands.append(Path("/opt/resolve"))
        cands.append(Path("/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion"))
    seen, out = set(), []
    for c in cands:
        key = str(c).lower()
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def _valid_resolve_dir(p) -> bool:
    try:
        p = Path(p)
        return p.is_dir() and ((p / "Resolve.exe").is_file() or (p / "fusionscript.dll").is_file())
    except OSError:
        return False


def _write_resolve_install_dir(install_dir: str) -> None:
    """Update resolve.install_dir in config.json, keeping every other setting."""
    path = cfgmod.CONFIG_PATH
    raw = {}
    if path.exists():
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    elif (ROOT / "config.example.json").exists():
        try:
            raw = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8-sig"))
        except Exception:
            raw = {}
    if not isinstance(raw, dict):
        raw = {}
    resolve_cfg = raw.get("resolve")
    if not isinstance(resolve_cfg, dict):
        resolve_cfg = {}
    resolve_cfg["install_dir"] = install_dir
    raw["resolve"] = resolve_cfg
    path.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def detect_resolve(write: bool = True) -> dict:
    """Look for DaVinci Resolve in the usual folders and remember where it is."""
    cur = str(cfgmod.load_config().get("resolve", {}).get("install_dir") or "").strip()
    for cand in _resolve_candidates():
        if _valid_resolve_dir(cand):
            found = str(cand)
            if write:
                _write_resolve_install_dir(found)
            same = bool(cur) and Path(cur).resolve() == Path(found).resolve()
            return {
                "ok": True,
                "already": same,
                "install_dir": found,
                "message": "DaVinci Resolve is ready at %s" % found,
            }
    if cur and _valid_resolve_dir(cur):
        return {
            "ok": True,
            "already": True,
            "install_dir": cur,
            "message": "DaVinci Resolve is already set up at %s" % cur,
        }
    return {
        "ok": False,
        "install_dir": cur,
        "message": "DaVinci Resolve was not found in the usual folders. Install DaVinci Resolve 21 (free) first, then try again.",
    }


def _iter_files(base: Path, max_depth: int, cap: int = 400):
    """Yield files under base without wandering deep. Hidden/cache dirs skipped."""
    base = Path(base)
    if not base.is_dir():
        return
    base = base.resolve()
    count = 0
    for root, dirs, names in os.walk(base):
        try:
            depth = len(Path(root).relative_to(base).parts)
        except ValueError:
            continue
        dirs[:] = [d for d in dirs if not d.startswith(".")
                   and d.lower() not in {"node_modules", "__pycache__", ".git", "venv", "env"}]
        if depth >= max_depth:
            dirs[:] = []
        for name in names:
            if name.startswith(".") or name.startswith("_"):
                # dotfiles and test scratch files (for example _t.srt) stay out of suggestions
                continue
            p = Path(root) / name
            try:
                if not p.is_file():
                    continue
            except OSError:
                continue
            yield p
            count += 1
            if count >= cap:
                return


def _kind_match(p: Path, kind: str) -> bool:
    name = p.name.lower()
    if kind == "words":
        return name.endswith(".words.json")
    if kind == "map":
        return name.endswith("_v1_map.json") or (p.parent.name.lower() == "maps" and name.endswith(".json"))
    exts = KIND_EXTS.get(kind) or KIND_EXTS["any"]
    return p.suffix.lower() in exts


def _collect_suggestions(base: Path, origin: str, kind: str, max_depth: int,
                         limit: int, recent: bool) -> list:
    base = Path(base).resolve()
    out = []
    for p in _iter_files(base, max_depth, cap=limit * 8):
        if not _kind_match(p, kind):
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        out.append({
            "path": str(p),
            "name": p.name,
            "origin": origin,
            "rel": str(p.relative_to(Path(base))),
            "mtime": st.st_mtime,
            "size": st.st_size,
        })
    out.sort(key=(lambda x: x["mtime"]) if recent else (lambda x: x["rel"].lower()), reverse=recent)
    return out[:limit]


def suggestions_payload(kind: str) -> list:
    kind = kind if kind in KIND_EXTS or kind in ("words", "map") else "any"
    cache_key = kind
    now = time.time()
    cached = SUGGEST_CACHE.get(cache_key)
    if cached and now - cached["at"] < 8:
        return cached["items"]

    home = Path.home()
    suite_sources = [
        (ROOT / "tests" / "media", "tests", 2, 12, False),
        (cfgmod.state_dir(cfgmod.load_config()), "state", 3, 12, False),
    ]
    user_sources = [
        (home / "Videos", "Videos", 2, 8, True),
        (home / "Desktop", "Desktop", 1, 5, True),
        (home / "Downloads", "Downloads", 1, 5, True),
    ]
    # Outputs/transcripts live in state; put those first for their fields.
    ordered = suite_sources + user_sources
    if kind in ("video", "media", "audio"):
        ordered = [suite_sources[0], user_sources[0], suite_sources[1],
                   user_sources[1], user_sources[2]]
    elif kind == "lut":
        ordered = [user_sources[2], user_sources[1], suite_sources[1]]
    elif kind in ("words", "map", "srt", "txt"):
        ordered = [suite_sources[1], suite_sources[0], user_sources[2], user_sources[1]]

    items = []
    seen = set()
    for base, origin, depth, limit, recent in ordered:
        try:
            base = Path(base)
            if not base.is_dir():
                continue
            for item in _collect_suggestions(base, origin, kind, depth, limit, recent):
                key = item["path"].lower()
                if key in seen:
                    continue
                seen.add(key)
                items.append(item)
                if len(items) >= 14:
                    break
        except Exception:
            continue
        if len(items) >= 14:
            break
    SUGGEST_CACHE[cache_key] = {"at": now, "items": items}
    return items



def _reader(job: dict) -> None:
    proc = job["proc"]
    try:
        for line in proc.stdout:
            job["lines"].append(line.rstrip("\r\n"))
    except Exception as exc:  # pragma: no cover
        job["lines"].append("[app] output reader error: %s" % exc)
    rc = proc.wait()
    with JOBS_LOCK:
        job["returncode"] = rc
        job["ended"] = time.time()
        job["status"] = "cancelled" if job.get("cancelled") else ("done" if rc == 0 else "failed")
    if job.get("tool") == "roto" and job["status"] in ("cancelled", "failed"):
        # A killed/failed Rotoscope job never reaches its own cleanup: mark the project
        # incomplete and drop partial frames/masks so it does not sit at "running" forever.
        try:
            roto.mark_interrupted_job(cfgmod.load_config(), job.get("args"), job["status"])
        except Exception:
            pass


def start_job(tool: str, args, label=None) -> dict:
    if tool not in ALLOWED_TOOLS:
        raise ValueError("Unknown tool: %s" % tool)
    if not isinstance(args, list) or len(args) > 60:
        raise ValueError("Invalid arguments")
    args = [str(a) for a in args]
    script = CLI_DIR / (tool + ".py")
    cmd = [sys.executable, "-u", str(script)] + args
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    proc = subprocess.Popen(
        cmd,
        cwd=str(ROOT),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        env=env,
        creationflags=CREATE_NO_WINDOW,
    )
    job = {
        "id": uuid.uuid4().hex[:10],
        "tool": tool,
        "label": str(label or tool)[:120],
        "args": args,
        "status": "running",
        "returncode": None,
        "lines": [],
        "started": time.time(),
        "ended": None,
        "proc": proc,
        "cancelled": False,
    }
    with JOBS_LOCK:
        JOBS[job["id"]] = job
        JOB_ORDER.append(job["id"])
        while len(JOB_ORDER) > MAX_JOBS:
            old = JOB_ORDER.pop(0)
            JOBS.pop(old, None)
    threading.Thread(target=_reader, args=(job,), daemon=True).start()
    return job


def job_summary(job: dict) -> dict:
    now = job["ended"] or time.time()
    return {
        "id": job["id"],
        "tool": job["tool"],
        "label": job["label"],
        "status": job["status"],
        "returncode": job["returncode"],
        "started": job["started"],
        "duration": round(max(0.0, now - job["started"]), 2),
    }


def job_detail(job: dict, since: int) -> dict:
    lines = job["lines"]
    since = max(0, min(int(since or 0), len(lines)))
    out = job_summary(job)
    out.update({"lines": lines[since:], "next": len(lines), "args": job["args"]})
    return out


def cancel_job(job_id: str) -> bool:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
    if not job or job["status"] != "running":
        return False
    job["cancelled"] = True
    proc = job["proc"]
    if proc.poll() is None:
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=15,
                )
            else:
                proc.terminate()
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    return True


# --------------------------------------------------------------------------
# Info helpers
# --------------------------------------------------------------------------

def _style_opts_from(obj) -> dict:
    """Pick + clean Caption Style Studio override keys from a request body."""
    obj = obj if isinstance(obj, dict) else {}
    src = obj.get("opts") if isinstance(obj.get("opts"), dict) else {}
    merged = dict(src)
    for k in ("scale", "upper", "position", "highlight", "base", "font"):
        if obj.get(k) not in (None, ""):
            merged[k] = obj.get(k)
    out = {}
    for k in ("scale", "upper", "position", "highlight", "base", "font"):
        v = merged.get(k)
        if v in (None, ""):
            continue
        if k == "scale":
            try:
                v = max(0.55, min(1.8, float(v)))
            except (TypeError, ValueError):
                continue
        elif k == "upper":
            v = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on")
        elif k == "position":
            v = str(v).lower()
            if v not in ("lower", "center", "upper"):
                continue
        elif k in ("highlight", "base"):
            v = cs.norm_hex(v)
            if not v:
                continue
        elif k == "font":
            v = str(v).strip()
            if not v or len(v) > 40:
                continue
            # strip the ' · Windows' label used in the font picker
            v = v.replace(" · Windows", "").strip()
            if not v:
                continue
        out[k] = v
    return out


def _read_latest_captions() -> dict:
    """Latest captions meta (state/latest_captions.json) with existing paths only."""
    cfg = cfgmod.load_config()
    latest = cfgmod.state_dir(cfg) / "latest_captions.json"
    meta = {}
    if latest.is_file():
        try:
            meta = json.loads(latest.read_text(encoding="utf-8-sig"))
        except Exception:
            meta = {}

    def _file(key: str) -> str:
        p = str(meta.get(key) or "")
        return p if p and Path(p).is_file() else ""

    srt = _file("srt_path")
    words = _file("words_path")
    vtt = _file("vtt_path")
    shorts_zip = _file("shorts_zip")
    if not (srt or words):
        return {"available": False}
    return {
        "available": True,
        "label": meta.get("label") or Path(words or srt or vtt).stem,
        "srt": srt or None,
        "vtt": vtt or None,
        "words": words or None,
        "ass": _file("ass_path") or None,
        "style": meta.get("style") or None,
        "style_ass": _file("style_ass_path") or None,
        "shorts_zip": shorts_zip or None,
        "shorts_style": meta.get("shorts_style") or None,
        "cue_count": meta.get("cue_count"),
        "word_count": meta.get("word_count"),
        "mode": meta.get("mode") or None,
        "language": meta.get("language") or None,
        "generated_at": meta.get("generated_at") or None,
    }


def _latest_captions_brief() -> dict:
    info = _read_latest_captions()
    if not info.get("available"):
        return {"available": False}
    out = dict(info)
    out.pop("ass", None)
    out["has_transcript"] = bool(info.get("words") or info.get("srt"))
    return out


def _captions_transcript_from(info: dict) -> dict:
    """Return the latest captions info plus plain-text transcript for copying."""
    from lib import transcribe as _tr  # local import keeps server startup light
    out = dict(info)
    text = ""
    word_count = 0
    if info.get("words"):
        try:
            words_list = _tr.load_words(Path(info["words"]))
            word_count = len(words_list)
            text = _tr.transcript_text(words_list)
        except Exception:
            text = ""
    if not text and info.get("srt"):
        try:
            from lib import formats as _fmt
            cues = _fmt.parse_srt(Path(info["srt"]))
            text = "\n".join(str(c.get("text", "")).strip() for c in cues if str(c.get("text", "")).strip())
            word_count = sum(len(str(c.get("text", "")).split()) for c in cues)
        except Exception:
            text = ""
    out["transcript"] = text
    out["word_count"] = word_count or info.get("word_count") or 0
    out["has_transcript"] = bool(text)
    return out


def _sample_video() -> str:
    # Relative to the suite root (tools run with cwd=ROOT, media endpoints resolve
    # relative paths against ROOT) so the UI never has to show the machine's user path.
    for rel in ("tests/media/sample_main.mp4", "tests/media/face.mp4"):
        p = ROOT / rel
        if p.is_file():
            return rel
    return ""


# --------------------------------------------------------------------------
# Phase 3 previews (color split, reframe crop strips, autocut storyboard, b-roll gallery)
# --------------------------------------------------------------------------

def _resolve_local_media(raw, exts, label: str = "Media") -> Path:
    raw = str(raw or "").strip().strip('"')
    if not raw:
        raise ValueError("%s path is required." % label)
    p = Path(raw)
    if not p.is_absolute():
        p = ROOT / p
    if p.suffix.lower() not in set(exts):
        raise ValueError("%s must be one of: %s" % (label, ", ".join(sorted(exts))))
    if not p.is_file():
        raise FileNotFoundError("%s not found: %s" % (label, p))
    return p


def _preview_media_file(base: Path, key: str, name: str, exts) -> Path | None:
    k = previews.safe_key(key)
    n = previews.safe_media_name(name, exts)
    if not k or not n:
        return None
    target = base / k / n
    return target if target.is_file() else None


def _ramp_params(body: dict) -> dict:
    """Normalise an Edit Machine request body into ramps.* keyword arguments."""
    body = body if isinstance(body, dict) else {}
    video = str(body.get("video") or "").strip() or _sample_video()
    if video:
        vp = Path(video)
        if not vp.is_absolute():
            vp = ROOT / vp
        video = str(vp)
    try:
        kf = int(body.get("kf") or 3)
    except (TypeError, ValueError):
        kf = 3
    try:
        duration = float(body.get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
    try:
        fps = float(body.get("fps") or 0.0)
    except (TypeError, ValueError):
        fps = 0.0
    keys = body.get("keys")
    if isinstance(keys, dict):
        keys = keys.get("keys")
    if not isinstance(keys, list) or not keys:
        keys = None
    ease = str(body.get("ease") or "").strip().lower()
    include_audio = not (body.get("audio") is False or body.get("keep_audio") is False
                         or body.get("no_audio") is True)
    return {
        "video": video,
        "preset_id": str(body.get("preset") or ramps.DEFAULT_PRESET),
        "kf": kf,
        "duration": max(0.0, duration),
        "fps": max(0.0, fps),
        "smooth": bool(body.get("smooth")),
        "keys": keys,
        "ease": ease if ease in ("smooth", "linear") else None,
        "ratio": ramps.norm_ratio(body.get("ratio")),
        "include_audio": include_audio,
    }


def _ramp_anchor_params(body: dict) -> dict:
    """Normalise a /api/ramps/anchors body into ramps.anchors_payload kwargs."""
    body = body if isinstance(body, dict) else {}
    video = str(body.get("video") or "").strip() or _sample_video()
    if video:
        vp = Path(video)
        if not vp.is_absolute():
            vp = ROOT / vp
        video = str(vp)
    try:
        kf = int(body.get("kf") or 3)
    except (TypeError, ValueError):
        kf = 3
    try:
        duration = float(body.get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
    try:
        fps = float(body.get("fps") or 0.0)
    except (TypeError, ValueError):
        fps = 0.0
    keys = body.get("keys")
    if isinstance(keys, dict):
        keys = keys.get("keys")
    if not isinstance(keys, list) or not keys:
        keys = None
    ease = str(body.get("ease") or "").strip().lower()
    tol = None
    try:
        raw_tol = float(body.get("tol") or 0.0)
        if raw_tol > 0:
            tol = raw_tol
    except (TypeError, ValueError):
        tol = None
    return {
        "video": video,
        "duration": max(0.0, duration),
        "fps": max(0.0, fps),
        "keys": keys,
        "preset_id": str(body.get("preset") or ramps.DEFAULT_PRESET),
        "kf": kf,
        "ease": ease if ease in ("smooth", "linear") else None,
        "tol": tol,
        "mode": str(body.get("mode") or "all"),
    }


def ramps_payload() -> dict:
    cfg = cfgmod.load_config()
    return {
        "presets": ramps.preset_list(),
        "kf_counts": list(ramps.KF_COUNTS),
        "ratios": list(ramps.RATIOS),
        "default_ratio": ramps.DEFAULT_RATIO,
        "default": ramps.DEFAULT_PRESET,
        "speed_min": ramps.SPEED_MIN,
        "speed_max": ramps.SPEED_MAX,
        "snap_tol": ramps.SNAP_TOL,
        "anchor_modes": list(ramps.ANCHOR_MODES),
        "latest": ramps.latest_plan(cfg),
        "sample_video": _sample_video(),
        "ramps_dir": str(ramps.ramps_dir(cfg)),
    }


def _roto_video_path(body: dict) -> Path:
    video = str(body.get("video") or "").strip()
    if not video:
        raise ValueError("Choose a source clip first.")
    vp = Path(video)
    if not vp.is_absolute():
        vp = ROOT / vp
    if not vp.is_file():
        raise FileNotFoundError("Video not found: %s" % vp)
    return vp


def _roto_cli_args(body: dict) -> list:
    """Normalise a Rotoscope request body into cli/roto.py arguments."""
    body = body if isinstance(body, dict) else {}
    vp = _roto_video_path(body)
    prompts = roto.norm_prompts(body.get("prompts"))
    if roto.prompts_empty(prompts):
        raise ValueError("Click the subject (or draw a box / paint a brush stroke) on a frame first.")
    args = ["--video", str(vp), "--prompts", json.dumps(prompts, separators=(",", ":"))]
    model = str(body.get("model") or "").strip()
    if model:
        args += ["--model", roto.norm_model(model)]
    name = str(body.get("name") or "").strip()
    if name:
        args += ["--name", name[:60]]
    try:
        start = max(0.0, float(body.get("start") or 0.0))
    except (TypeError, ValueError):
        start = 0.0
    try:
        end = max(0.0, float(body.get("end") or 0.0))
    except (TypeError, ValueError):
        end = 0.0
    if start > 0:
        args += ["--start", ("%.3f" % start).rstrip("0").rstrip(".")]
    if end > 0:
        args += ["--end", ("%.3f" % end).rstrip("0").rstrip(".")]
    if body.get("refine") is True:
        args += ["--refine"]
    elif body.get("refine") is False:
        args += ["--no-refine"]
    for key, flag in (("alpha_mov", "--no-alpha-mov"), ("matte", "--no-matte"), ("preview", "--no-preview")):
        if body.get(key) is False:
            args += [flag]
    if body.get("png_seq") is True:
        args += ["--png-seq"]
    bg = roto.norm_hex(body.get("preview_bg"))
    if bg:
        args += ["--preview-bg", bg]
    try:
        crf = int(body.get("crf") or 0)
    except (TypeError, ValueError):
        crf = 0
    if crf:
        args += ["--crf", str(max(10, min(30, crf)))]
    dev = str(body.get("device") or "").strip().lower()
    if dev in ("cuda", "cpu"):
        args += ["--device", dev]
    return args


def roto_payload() -> dict:
    cfg = cfgmod.load_config()
    info = roto.engine_info(cfg)
    info["latest"] = roto.project_payload(cfg, info["latest"]) if info.get("latest") else None
    info["sample_video"] = _sample_video()
    return info


def _delete_project(project_id: str) -> bool:
    import shutil as _shutil
    pid = str(project_id or "").strip()
    if not pid or "/" in pid or "\\" in pid or ".." in pid or pid.startswith("."):
        return False
    cfg = cfgmod.load_config()
    d = roto.project_dir(cfg, pid)
    base = roto.projects_dir(cfg).resolve()
    try:
        d.resolve().relative_to(base)
    except ValueError:
        return False
    if not d.is_dir():
        return False
    _shutil.rmtree(d, ignore_errors=True)
    meta = roto._read_json(roto.latest_path(cfg)) or {}
    if meta.get("project_id") == pid:
        try:
            roto.latest_path(cfg).unlink()
        except OSError:
            pass
    return not d.exists()


def _recipe_sample() -> str:
    for rel in ("samples/talking_head.mp4", "samples/beach_walk.mp4"):
        if (ROOT / rel).is_file():
            return rel
    return _sample_video()


def _recipe_cli_args(body: dict) -> list:
    """Normalise a Reel Recipe request body into cli/reelrecipe.py arguments."""
    body = body if isinstance(body, dict) else {}
    raw = str(body.get("input") or "").strip().strip('"')
    if not raw:
        raise ValueError("Choose a Reel file first.")
    p = Path(raw)
    if not p.is_absolute():
        p = ROOT / p
    if not p.is_file():
        raise FileNotFoundError("Reel file not found: %s" % p)
    args = ["-i", str(p)]
    name = str(body.get("name") or "").strip()
    if name:
        args += ["--name", name[:60]]
    for key, flag in (("rebuild", "--no-rebuild"), ("ocr", "--no-ocr"), ("stems", "--no-stems"),
                      ("speech", "--no-speech"), ("lut", "--no-lut")):
        if body.get(key) is False:
            args.append(flag)
    if body.get("tighten") is True:
        args.append("--tighten")
    look = str(body.get("look") or "auto").strip() or "auto"
    if look != "auto":
        if look != "none" and look not in recipelib.LOOK_IDS:
            raise ValueError("Unknown Look '%s'" % look)
        args += ["--look", look]
    try:
        fps = float(body.get("ocr_fps") if body.get("ocr_fps") not in (None, "") else 2.0)
    except (TypeError, ValueError):
        fps = 2.0
    fps = max(0.25, min(8.0, fps))
    if abs(fps - 2.0) > 0.001:
        args += ["--ocr-fps", ("%.2f" % fps).rstrip("0").rstrip(".")]
    return args


def recipe_payload(slug: str = "") -> dict:
    cfg = cfgmod.load_config()
    chosen = str(slug or "").strip()
    rec = recipelib.load_latest(cfg, chosen or None)
    return {
        "optional": recipelib.optional_status(cfg),
        "saved": recipelib.list_saved(cfg),
        "recipe": rec,
        "looks": [{"id": l.get("id"), "name": l.get("name"), "desc": l.get("desc"), "tag": l.get("tag")}
                  for l in colorlib.LOOKS],
        "sample_video": _recipe_sample(),
        "recipes_dir": str(recipelib.recipes_root(cfg)),
    }


def meta_payload() -> dict:
    cfg = cfgmod.load_config()
    state = cfgmod.state_dir(cfg)
    dep = deployed_scripts_dir()
    scripts = []
    for p in sorted((ROOT / "scripts").glob("kit_*.py")):
        title, desc = SCRIPT_DESC.get(p.name, (p.stem, ""))
        scripts.append({
            "name": p.name,
            "title": title,
            "desc": desc,
            "deployed": (dep / p.name).exists(),
        })
    r = cfg.get("resolve", {})
    return {
        "suite_root": str(ROOT),
        "state_dir": str(state),
        "scripts_source_dir": str(ROOT / "scripts"),
        "scripts_deployed_dir": str(dep),
        "python": sys.executable,
        "python_version": platform.python_version(),
        "ffmpeg": shutil.which("ffmpeg") is not None,
        "ffmpeg_path": shutil.which("ffmpeg") or "",
        "ffprobe": shutil.which("ffprobe") is not None,
        "tools": sorted(ALLOWED_TOOLS),
        "scripts": scripts,
        "resolve_running": resolve_running(),
        "resolve_configured": bool(str(r.get("install_dir") or "").strip()) and _valid_resolve_dir(r.get("install_dir")),
        "models_cached": [m["name"] for m in cleaner.whisper_models()],
        "styles": cs.list_styles(),
        "style_categories": cs.CATEGORIES,
        "style_fonts": cs.font_choices(),
        "default_style": cs.DEFAULT_STYLE,
        "latest_captions": _latest_captions_brief(),
        "sample_video": _sample_video(),
        "reel_recipe": {
            "optional": recipelib.optional_status(cfg),
            "saved": recipelib.list_saved(cfg, limit=12),
            "sample_video": _recipe_sample(),
            "looks": [{"id": l.get("id"), "name": l.get("name")} for l in colorlib.LOOKS],
        },
        "defaults": {
            "silence": cfg.get("silence", {}),
            "scenes": cfg.get("scenes", {}),
            "reframe": cfg.get("reframe", {}),
            "captions": cfg.get("captions", {}),
            "audio": cfg.get("audio", {}),
        },
        "config": {
            "whisper_model": cfg.get("whisper", {}).get("model", "large-v3"),
            "captions_mode": cfg.get("captions", {}).get("mode", "english"),
            "captions_style": cfg.get("captions", {}).get("style", ""),
            "broll_library": cfg.get("broll", {}).get("library_dir", ""),
            "resolve_install_dir": r.get("install_dir", ""),
            "resolve_python_exe": r.get("python_exe", ""),
        },
    }


def disk_payload() -> dict:
    cfg = cfgmod.load_config()
    cats = []
    total_bytes = 0
    total_files = 0
    for c in cleaner.get_categories(cfg):
        info = cleaner.scan_category(c)
        total_bytes += info["bytes"]
        total_files += info["files"]
        cats.append({
            "key": c["key"], "label": c["label"], "hint": c["hint"], "group": c["group"],
            "path": str(c["path"]), "files": info["files"], "bytes": info["bytes"],
            "human": cleaner.human_size(info["bytes"]),
        })
    models = []
    for m in cleaner.whisper_models():
        models.append({
            "name": m["name"], "dir": str(m["dir"]), "files": m["files"],
            "bytes": m["bytes"], "human": cleaner.human_size(m["bytes"]),
        })
    models_bytes = sum(m["bytes"] for m in models)
    return {
        "categories": cats,
        "total_files": total_files,
        "total_bytes": total_bytes,
        "total_human": cleaner.human_size(total_bytes),
        "models": models,
        "models_bytes": models_bytes,
        "models_human": cleaner.human_size(models_bytes),
        "hf_dir": str(cleaner.hf_hub_dir()),
    }


def open_target(target: str) -> str:
    cfg = cfgmod.load_config()
    state = cfgmod.state_dir(cfg)
    targets = {
        "suite": ROOT,
        "state": state,
        "config": cfgmod.CONFIG_PATH,
        "readme": ROOT / "README.md",
        "scripts": ROOT / "scripts",
        "scripts_deployed": deployed_scripts_dir(),
        "models": cleaner.hf_hub_dir(),
        "roto": roto.roto_dir(cfg),
        "roto_models": roto.models_dir(cfg),
        "roto_projects": roto.projects_dir(cfg),
        "recipes": recipelib.recipes_root(cfg),
    }
    for c in cleaner.get_categories(cfg):
        targets[c["key"]] = c["path"]
    p = targets.get(str(target))
    if p is None:
        raise ValueError("Unknown open target: %s" % target)
    p = Path(p)
    if target in ("config", "readme"):
        if not p.exists():
            raise FileNotFoundError(str(p))
    else:
        p.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(str(p))  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(p)])
    return str(p)


def browse_dialog(kind: str, title: str, start: str, filter_kind: str = "any") -> str:
    """Open a native Windows file/folder dialog in a child process; return chosen path."""
    initial = ""
    if start:
        cand = Path(start)
        if not cand.is_absolute():
            cand = ROOT / cand
        if cand.exists():
            initial = str(cand if cand.is_dir() else cand.parent)
    if not initial:
        initial = str(ROOT)
    if kind not in ("file", "folder", "save"):
        kind = "file"
    filetypes = FILETYPES.get(filter_kind) or FILETYPES["any"]
    code = (
        "import sys, json, tkinter as tk\n"
        "from tkinter import filedialog\n"
        "kind, title, initial = sys.argv[1], sys.argv[2], sys.argv[3]\n"
        "ftypes = [tuple(x) for x in json.loads(sys.argv[4])]\n"
        "root = tk.Tk(); root.withdraw()\n"
        "root.attributes('-topmost', True); root.update()\n"
        "kw = {'title': title, 'parent': root}\n"
        "if initial: kw['initialdir'] = initial\n"
        "if kind == 'folder': p = filedialog.askdirectory(**kw)\n"
        "else:\n"
        "    kw['filetypes'] = ftypes\n"
        "    p = filedialog.asksaveasfilename(**kw) if kind == 'save' else filedialog.askopenfilename(**kw)\n"
        "print(p or '')\n"
    )
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(
        [sys.executable, "-c", code, kind, title or "Select", initial, json.dumps(filetypes)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
        env=env, creationflags=CREATE_NO_WINDOW,
    )
    lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def redeploy_scripts() -> dict:
    """Run install.ps1 to refresh the Resolve Workspace > Scripts menu."""
    ps = "powershell"
    script = ROOT / "install.ps1"
    if not script.is_file():
        raise FileNotFoundError(str(script))
    try:
        proc = subprocess.run(
            [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
            cwd=str(ROOT), capture_output=True, text=True, timeout=90,
            encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW,
        )
    except FileNotFoundError:
        raise RuntimeError("powershell.exe was not found on PATH")
    output = ((proc.stdout or "") + (proc.stderr or "")).strip()
    return {"ok": proc.returncode == 0, "returncode": proc.returncode, "output": output}


# --------------------------------------------------------------------------
# HTTP handler
# --------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ResolveKitApp/1.0"

    def log_message(self, fmt, *args):  # keep the console clean
        pass

    # ---- responses -------------------------------------------------------
    def _send(self, status: int, body: bytes, ctype: str, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", (extra or {}).get("Cache-Control") or "no-store")
        for k, v in (extra or {}).items():
            if k.lower() == "cache-control":
                continue
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, status: int = 200):
        self._send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _err(self, message: str, status: int = 400):
        self._json({"error": str(message)}, status)

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        raw = self.rfile.read(length) if length > 0 else b""
        if not raw:
            return {}
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("latin-1", errors="replace")
        return json.loads(text)

    def _serve_static(self, rel: str):
        target = (STATIC / rel).resolve()
        try:
            target.relative_to(STATIC.resolve())
        except ValueError:
            self._send(403, b"forbidden", "text/plain")
            return
        if not target.is_file():
            self._send(404, b"not found", "text/plain")
            return
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype)

    def _send_file(self, path: Path, ctype: str, range_ok: bool = False, cache: str = "no-store"):
        """Stream a local file, with optional single-range support (video seeking)."""
        try:
            size = path.stat().st_size
        except OSError:
            self._err("File not found", 404)
            return
        start, end = 0, size - 1
        status = 200
        rng = self.headers.get("Range") if range_ok else None
        if rng and rng.startswith("bytes="):
            spec = rng[6:].split(",")[0].strip()
            a, _sep, b = spec.partition("-")
            try:
                if a == "":
                    start = max(0, size - int(b))
                    end = size - 1
                else:
                    start = int(a)
                    end = min(size - 1, int(b)) if b else size - 1
            except ValueError:
                start, end = 0, size - 1
            if start > end or start >= size:
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % size)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            status = 206
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        if status == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        try:
            with open(path, "rb") as fh:
                fh.seek(start)
                left = length
                while left > 0:
                    chunk = fh.read(min(256 * 1024, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    # ---- GET -------------------------------------------------------------
    def do_GET(self):  # noqa: N802
        try:
            url = urlparse(self.path)
            path = url.path
            qs = parse_qs(url.query)
            if path in ("/", "/index.html"):
                self._serve_static("index.html")
            elif path.startswith("/static/"):
                self._serve_static(path[len("/static/"):])
            elif path == "/api/meta":
                self._json(meta_payload())
            elif path == "/api/captions/latest":
                self._json(_captions_transcript_from(_read_latest_captions()))
            elif path == "/api/disk":
                self._json(disk_payload())
            elif path == "/api/jobs":
                with JOBS_LOCK:
                    jobs = [job_summary(JOBS[i]) for i in reversed(JOB_ORDER) if i in JOBS]
                self._json({"jobs": jobs})
            elif path == "/api/suggestions":
                kind = (qs.get("kind") or ["any"])[0]
                self._json({"items": suggestions_payload(kind)})
            elif path == "/api/styles":
                self._json({
                    "styles": cs.list_styles(),
                    "categories": cs.CATEGORIES,
                    "fonts": cs.font_choices(),
                    "default": cs.DEFAULT_STYLE,
                    "latest_captions": _latest_captions_brief(),
                    "sample_video": _sample_video(),
                })
            elif path.startswith("/api/style/thumb/"):
                raw_id = path[len("/api/style/thumb/"):]
                if raw_id.endswith(".png"):
                    raw_id = raw_id[:-4]
                if raw_id not in cs.STYLE_BY_ID:
                    self._err("Unknown style", 404)
                    return
                opts = {}
                for k in ("scale", "upper", "position", "highlight", "base", "font"):
                    v = (qs.get(k) or [""])[0]
                    if v:
                        opts[k] = v
                opts = _style_opts_from(opts) or None
                text = (qs.get("text") or [""])[0].strip() or None
                ratio = (qs.get("ratio") or ["16:9"])[0]
                try:
                    png = cp.thumb_file(raw_id, opts=opts, text=text, ratio=ratio)
                except Exception as exc:
                    self._err("Could not render style preview: %s" % exc, 500)
                    return
                self._send_file(Path(png), "image/png", cache="no-store")
            elif path.startswith("/api/style/media/"):
                name = os.path.basename(path[len("/api/style/media/"):])
                if not name or not (name.endswith(".mp4") or name.endswith(".png")) or name.startswith("."):
                    self._err("Not found", 404)
                    return
                cfg = cfgmod.load_config()
                target = cp.previews_dir(cfg) / name
                if not target.is_file():
                    self._err("Preview expired or not found", 404)
                    return
                ctype = "video/mp4" if name.endswith(".mp4") else "image/png"
                self._send_file(target, ctype, range_ok=True)
            elif path == "/api/color/looks":
                looks = colorlib.list_looks()
                try:
                    root = ROOT.resolve()
                    for item in looks:
                        p = Path(str(item.get("path") or ""))
                        if p.is_absolute():
                            try:
                                item["path"] = str(p.resolve().relative_to(root))
                            except ValueError:
                                pass
                except Exception:
                    pass
                self._json({"looks": looks, "dir": str(colorlib.looks_dir())})
            elif path.startswith("/api/color/media/"):
                rest = path[len("/api/color/media/"):]
                pkey, _sep, pname = rest.partition("/")
                base = cfgmod.state_subdir(cfgmod.load_config(), "color") / "preview"
                target = _preview_media_file(base, pkey, pname, previews.IMAGE_EXTS)
                if target is None:
                    self._err("Preview image not found", 404)
                    return
                ctype = "image/png" if target.suffix.lower() == ".png" else "image/jpeg"
                self._send_file(target, ctype, cache="private, max-age=300")
            elif path.startswith("/api/reframe/media/"):
                rest = path[len("/api/reframe/media/"):]
                pkey, _sep, pname = rest.partition("/")
                base = cfgmod.state_subdir(cfgmod.load_config(), "variants") / "preview"
                target = _preview_media_file(base, pkey, pname, previews.IMAGE_EXTS)
                if target is None:
                    self._err("Preview strip not found", 404)
                    return
                ctype = "image/png" if target.suffix.lower() == ".png" else "image/jpeg"
                self._send_file(target, ctype, cache="private, max-age=300")
            elif path.startswith("/api/autocut/media/"):
                rest = path[len("/api/autocut/media/"):]
                pkey, _sep, pname = rest.partition("/")
                base = cfgmod.state_subdir(cfgmod.load_config(), "edl") / "preview"
                target = _preview_media_file(base, pkey, pname, previews.IMAGE_EXTS)
                if target is None:
                    self._err("Storyboard frame not found", 404)
                    return
                ctype = "image/png" if target.suffix.lower() == ".png" else "image/jpeg"
                self._send_file(target, ctype, cache="private, max-age=300")
            elif path == "/api/broll/gallery":
                self._json(brolllib.gallery(cfgmod.load_config()))
            elif path.startswith("/api/broll/media/"):
                raw_name = unquote(path[len("/api/broll/media/"):])
                name = previews.safe_media_name(raw_name, brolllib.TITLE_EXTS | brolllib.BURN_EXTS)
                if not name:
                    self._err("Not found", 404)
                    return
                base = cfgmod.state_subdir(cfgmod.load_config(), "broll")
                target = base / name
                if not target.is_file():
                    self._err("Lower-third file not found", 404)
                    return
                ext = target.suffix.lower()
                if ext in brolllib.TITLE_EXTS:
                    ctype = "image/png" if ext == ".png" else "image/jpeg"
                    self._send_file(target, ctype, cache="private, max-age=120")
                else:
                    ctype = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}.get(ext, "application/octet-stream")
                    self._send_file(target, ctype, range_ok=True)
            elif path == "/api/ramps":
                self._json(ramps_payload())
            elif path.startswith("/api/ramps/media/"):
                name = os.path.basename(path[len("/api/ramps/media/"):])
                if not name or not name.endswith(".mp4") or name.startswith("."):
                    self._err("Not found", 404)
                    return
                cfg = cfgmod.load_config()
                target = ramps.ramps_dir(cfg) / name
                if not target.is_file():
                    self._err("Ramp clip not found - bake it first", 404)
                    return
                self._send_file(target, "video/mp4", range_ok=True)
            elif path == "/api/ramps/source":
                raw = (qs.get("path") or [""])[0].strip()
                if not raw:
                    self._err("Missing path", 400)
                    return
                target = Path(raw)
                if not target.is_absolute():
                    target = ROOT / target
                ext = target.suffix.lower()
                vtypes = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime",
                          ".webm": "video/webm", ".mkv": "video/x-matroska", ".avi": "video/x-msvideo"}
                if ext not in vtypes or not target.is_file():
                    self._err("Source video not found", 404)
                    return
                self._send_file(target, vtypes[ext], range_ok=True)
            elif path == "/api/roto":
                self._json(roto_payload())
            elif path == "/api/roto/source":
                raw = (qs.get("path") or [""])[0].strip()
                if not raw:
                    self._err("Missing path", 400)
                    return
                target = Path(raw)
                if not target.is_absolute():
                    target = ROOT / target
                ext = target.suffix.lower()
                vtypes = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime",
                          ".webm": "video/webm", ".mkv": "video/x-matroska", ".avi": "video/x-msvideo"}
                if ext not in vtypes or not target.is_file():
                    self._err("Source video not found", 404)
                    return
                self._send_file(target, vtypes[ext], range_ok=True)
            elif path == "/api/roto/frame":
                raw = (qs.get("path") or [""])[0].strip()
                if not raw:
                    self._err("Missing path", 400)
                    return
                target = Path(raw)
                if not target.is_absolute():
                    target = ROOT / target
                if target.suffix.lower() not in roto.VIDEO_EXTS or not target.is_file():
                    self._err("Source video not found", 404)
                    return
                try:
                    t = float((qs.get("t") or ["0"])[0] or 0)
                except ValueError:
                    t = 0.0
                try:
                    max_w = int((qs.get("w") or ["1280"])[0] or 1280)
                except ValueError:
                    max_w = 1280
                try:
                    data = roto.grab_frame(target, t, max_w=max_w)
                except Exception as exc:
                    self._err("Could not read frame: %s" % exc, 500)
                    return
                self._send(200, data, "image/jpeg", {"Cache-Control": "private, max-age=600"})
            elif path.startswith("/api/roto/media/"):
                rest = path[len("/api/roto/media/"):]
                pid, _sep, name = rest.partition("/")
                cfg = cfgmod.load_config()
                target = roto.output_file(cfg, pid, name)
                if target is None:
                    self._err("Rotoscope output not found", 404)
                    return
                ctype = roto.MEDIA_TYPES.get(target.suffix.lower(), "application/octet-stream")
                self._send_file(target, ctype, range_ok=True)
            elif path == "/api/roto/project":
                pid = (qs.get("id") or [""])[0].strip()
                cfg = cfgmod.load_config()
                proj = roto.load_project(cfg, pid)
                if not proj:
                    self._err("Rotoscope project not found", 404)
                    return
                self._json(roto.project_payload(cfg, proj))
            elif path == "/api/recipe/latest":
                slug = (qs.get("slug") or [""])[0].strip()
                self._json(recipe_payload(slug))
            elif path.startswith("/api/recipe/media/"):
                rest = path[len("/api/recipe/media/"):]
                slug, _sep, rel = rest.partition("/")
                cfg = cfgmod.load_config()
                target = recipelib.media_file(cfg, unquote(slug), unquote(rel))
                if target is None:
                    self._err("Recipe file not found", 404)
                    return
                ctype = recipelib.MEDIA_TYPES.get(target.suffix.lower(), "application/octet-stream")
                self._send_file(target, ctype, range_ok=True)
            elif path == "/api/job":
                jid = (qs.get("id") or [""])[0]
                since = (qs.get("since") or ["0"])[0]
                with JOBS_LOCK:
                    job = JOBS.get(jid)
                    if not job:
                        self._err("Job not found", 404)
                        return
                    detail = job_detail(job, since or 0)
                self._json(detail)
            else:
                self._err("Not found", 404)
        except Exception as exc:
            self._err(exc, 500)

    def _origin_ok(self) -> bool:
        """Only accept POSTs coming from the app's own page.

        Browsers attach Origin to cross-site POSTs; a foreign page must not be able
        to start tools on this local server. Non-browser callers usually send no
        Origin header at all and stay allowed.
        """
        origin = self.headers.get("Origin")
        if not origin:
            return True
        host = self.headers.get("Host") or ""
        return origin in ("http://" + host, "https://" + host)

    # ---- POST ------------------------------------------------------------
    def do_POST(self):  # noqa: N802
        try:
            if not self._origin_ok():
                self._err("Cross-origin requests are not allowed.", 403)
                return
            url = urlparse(self.path)
            path = url.path
            body = self._body()
            if path == "/api/run":
                tool = str(body.get("tool") or "")
                args = body.get("args") or []
                label = body.get("label")
                job = start_job(tool, args, label)
                self._json({"job": job_summary(job)})
            elif path == "/api/cancel":
                ok = cancel_job(str(body.get("id") or ""))
                self._json({"ok": ok})
            elif path == "/api/browse":
                chosen = browse_dialog(str(body.get("kind") or "file"),
                                       str(body.get("title") or "Select"),
                                       str(body.get("start") or ""),
                                       str(body.get("filter_kind") or "any"))
                self._json({"path": chosen})
            elif path == "/api/open":
                opened = open_target(str(body.get("target") or ""))
                self._json({"ok": True, "path": opened})
            elif path == "/api/redeploy":
                self._json(redeploy_scripts())
            elif path == "/api/resolve/detect":
                self._json(detect_resolve(write=True))
            elif path == "/api/style/preview":
                style = str(body.get("style") or cs.DEFAULT_STYLE)
                if style not in cs.STYLE_BY_ID:
                    raise ValueError("Unknown caption style: %s" % style)
                info = cp.generate_preview(
                    body.get("video") or _sample_video(),
                    style_id=style,
                    opts=_style_opts_from(body) or None,
                    text=(str(body.get("text") or "").strip() or None),
                    srt=(str(body.get("srt") or "").strip() or None),
                    words=(str(body.get("words") or "").strip() or None),
                    start=float(body.get("start") or 0.0),
                    duration=float(body.get("duration") or 6.0),
                    ratio=str(body.get("ratio") or "16:9"),
                )
                self._json(info)
            elif path == "/api/style/export":
                style = str(body.get("style") or cs.DEFAULT_STYLE)
                if style not in cs.STYLE_BY_ID:
                    raise ValueError("Unknown caption style: %s" % style)
                info = cp.export_styled_ass(
                    style,
                    opts=_style_opts_from(body) or None,
                    words=(str(body.get("words") or "").strip() or None),
                    srt=(str(body.get("srt") or "").strip() or None),
                    ratio=str(body.get("ratio") or "16:9"),
                )
                self._json(info)
            elif path == "/api/color/preview":
                # Phase 3: before/after split stills for the Color tool page.
                cfg = cfgmod.load_config()
                src = _resolve_local_media(body.get("video") or body.get("input"), previews.VIDEO_EXTS, "Source clip")
                look = str(body.get("look") or "").strip()
                lut_raw = str(body.get("lut") or "").strip().strip('"')
                if look:
                    lut_path = colorlib.look_lut_path(look)
                elif lut_raw:
                    lp = Path(lut_raw)
                    if not lp.is_absolute():
                        lp = ROOT / lp
                    if not lp.is_file():
                        raise FileNotFoundError("LUT file not found: %s" % lp)
                    lut_path = lp
                else:
                    lut_path = None
                try:
                    pos = float(body.get("pos") if body.get("pos") is not None else 0.35)
                except (TypeError, ValueError):
                    pos = 0.35
                try:
                    width = int(body.get("width") or 960)
                except (TypeError, ValueError):
                    width = 960
                info = colorlib.preview_before_after(src, lut_path=lut_path, pos=pos, width=width, cfg=cfg)
                info.pop("before_path", None)
                info.pop("after_path", None)
                info["before_url"] = "/api/color/media/%s/before.jpg" % info["key"]
                info["after_url"] = "/api/color/media/%s/after.jpg" % info["key"]
                info["source"] = str(src)
                self._json(info)
            elif path == "/api/reframe/preview":
                # Phase 3: 9:16 / 1:1 / PiP crop-preview strips.
                cfg = cfgmod.load_config()
                src = _resolve_local_media(body.get("input"), previews.VIDEO_EXTS, "Source clip")
                pip_raw = str(body.get("pip") or "").strip().strip('"')
                pip_path = None
                if pip_raw:
                    cam = Path(pip_raw)
                    if not cam.is_absolute():
                        cam = ROOT / cam
                    if cam.suffix.lower() not in previews.VIDEO_EXTS:
                        raise ValueError("Facecam clip must be a video file.")
                    if not cam.is_file():
                        raise FileNotFoundError("Facecam clip not found: %s" % cam)
                    pip_path = cam
                detect = body.get("detect")
                if isinstance(detect, str):
                    detect = detect.strip().lower() not in ("0", "false", "no", "")
                detect = True if detect is None else bool(detect)
                info = reframelib.preview_request(src, pip=pip_path, detect=detect, cfg=cfg)
                for strip in info.get("strips", []):
                    strip["url"] = "/api/reframe/media/%s/%s" % (info["key"], strip["filename"])
                    strip.pop("path", None)
                self._json(info)
            elif path == "/api/autocut/preview":
                # Phase 3: kept-vs-removed storyboard tiles (preview only, no EDL written).
                cfg = cfgmod.load_config()
                src = _resolve_local_media(body.get("input"), KIND_EXTS["media"], "Source clip")
                sc = cfg.setdefault("silence", {})
                for req_key, cfg_key, label in (
                    ("noiseDb", "noise_db", "Noise floor"),
                    ("minSilence", "min_silence_sec", "Min silence"),
                    ("pad", "pad_sec", "Padding"),
                    ("minKeep", "min_keep_sec", "Min keep"),
                ):
                    val = body.get(req_key)
                    if val is None or str(val).strip() == "":
                        continue
                    try:
                        sc[cfg_key] = float(val)
                    except (TypeError, ValueError):
                        raise ValueError("%s must be a number." % label)
                if float(sc.get("min_silence_sec", 0.35)) <= 0:
                    raise ValueError("Min silence must be greater than 0.")
                try:
                    limit = max(1, min(12, int(body.get("limit") or 6)))
                except (TypeError, ValueError):
                    limit = 6
                info = silencelib.preview_storyboard(src, cfg=cfg, limit=limit)
                for group in ("keeps", "removed"):
                    for item in info.get(group, []):
                        fn = item.pop("filename", None)
                        item.pop("thumb_path", None)
                        item["thumb"] = ("/api/autocut/media/%s/%s" % (info["key"], fn)) if fn else None
                self._json(info)
            elif path == "/api/roto/probe":
                raw_video = str(body.get("video") or "").strip()
                vp = _roto_video_path(body)
                info = roto.probe_video(vp)
                # Keep a relative path as typed so the UI doesn't swap in the machine's full path.
                shown = raw_video if raw_video and not Path(raw_video).is_absolute() else str(vp)
                info["path"] = shown
                info["url"] = "/api/roto/source?path=" + quote(shown, safe="")
                self._json(info)
            elif path == "/api/roto/run":
                args = _roto_cli_args(body)
                name = str(body.get("name") or "").strip() or Path(str(_roto_video_path(body))).stem
                label = "Rotoscope · " + name[:60] + " · " + roto.MODEL_BY_ID[roto.norm_model(body.get("model"))]["label"]
                job = start_job("roto", args, label)
                self._json({"job": job_summary(job), "args": args})
            elif path == "/api/roto/delete":
                pid = str(body.get("id") or "").strip()
                if not _delete_project(pid):
                    self._err("Project not found", 404)
                    return
                self._json({"ok": True, "id": pid})
            elif path == "/api/roto/open":
                cfg = cfgmod.load_config()
                target = str(body.get("target") or "dir").strip().lower()
                pid = str(body.get("id") or "").strip()
                if target == "project" and pid:
                    if not pid or "/" in pid or "\\" in pid or ".." in pid or pid.startswith("."):
                        raise ValueError("Invalid project id")
                    p = roto.project_dir(cfg, pid)
                    if not p.is_dir():
                        raise FileNotFoundError("Project folder not found")
                    if os.name == "nt":
                        os.startfile(str(p))  # type: ignore[attr-defined]
                    return self._json({"ok": True, "path": str(p)})
                if target == "project":
                    p = roto.projects_dir(cfg)
                    p.mkdir(parents=True, exist_ok=True)
                    if os.name == "nt":
                        os.startfile(str(p))  # type: ignore[attr-defined]
                    return self._json({"ok": True, "path": str(p)})
                key = {"dir": "roto", "models": "roto_models", "projects": "roto_projects"}.get(target, "roto")
                self._json({"ok": True, "path": open_target(key)})
            elif path == "/api/recipe/run":
                args = _recipe_cli_args(body)
                nm = str(body.get("name") or "").strip() or Path(str(body.get("input") or "")).stem
                label = "Reel Recipe - " + nm[:60]
                job = start_job("reelrecipe", args, label)
                self._json({"job": job_summary(job), "args": args})
            elif path == "/api/recipe/open":
                cfg = cfgmod.load_config()
                target = str(body.get("target") or "dir").strip().lower()
                slug = str(body.get("slug") or "").strip()
                if target in ("recipe", "folder") and slug:
                    p = recipelib.recipe_dir(slug, cfg)
                    if not p.is_dir():
                        raise FileNotFoundError("Recipe folder not found")
                elif target == "all":
                    p = recipelib.recipes_root(cfg)
                    p.mkdir(parents=True, exist_ok=True)
                else:
                    self._json({"ok": True, "path": open_target("recipes")})
                    return
                if os.name == "nt":
                    os.startfile(str(p))  # type: ignore[attr-defined]
                self._json({"ok": True, "path": str(p)})
            elif path == "/api/recipe/delete":
                slug = str(body.get("slug") or "").strip()
                if not recipelib.delete_recipe(slug, cfgmod.load_config()):
                    self._err("Recipe not found", 404)
                    return
                self._json({"ok": True, "slug": recipelib.slugify(slug)})
            elif path == "/api/ramps/analyze":
                params = _ramp_params(body)
                info = ramps.analyze_request(**params)
                src = info.get("source")
                if isinstance(src, dict) and params.get("video"):
                    src["url"] = "/api/ramps/source?path=" + quote(str(params["video"]), safe="")
                self._json(info)
            elif path == "/api/ramps/save-plan":
                params = _ramp_params(body)
                title = str(body.get("title") or "").strip() or None
                out = ramps.save_plan(title=title, **params)
                self._json(out)
            elif path == "/api/ramps/anchors":
                ap = _ramp_anchor_params(body)
                if not ap.get("video"):
                    raise ValueError("Choose a source clip first.")
                info = ramps.anchors_payload(**ap)
                src = info.get("source")
                if isinstance(src, dict) and src.get("path"):
                    src["url"] = "/api/ramps/source?path=" + quote(str(src["path"]), safe="")
                self._json(info)
            else:
                self._err("Not found", 404)
        except FileNotFoundError as exc:
            self._err(exc, 404)
        except ValueError as exc:
            self._err(exc, 400)
        except Exception as exc:
            self._err(exc, 400)


def _stop_running_jobs() -> None:
    """If the studio window closes, take any tool still running with it."""
    try:
        with JOBS_LOCK:
            ids = [jid for jid in JOB_ORDER if JOBS.get(jid, {}).get("status") == "running"]
        for jid in ids:
            cancel_job(jid)
    except Exception:
        pass


atexit.register(_stop_running_jobs)


class StudioServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # Browsers and PowerShell open/close keep-alive sockets abruptly; that is
        # normal, so keep the console window clean and only report real errors.
        import sys as _sys
        exc = _sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def pick_port(start: int = 8765, tries: int = 40) -> int:
    import socket
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return 0


def main():
    ap = argparse.ArgumentParser(description="resolve-kit Studio local app")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleTitleW("resolve-kit Studio - keep this window open")
        except Exception:
            pass

    port = pick_port(args.port)
    try:
        httpd = StudioServer(("127.0.0.1", port), Handler)
    except OSError as exc:
        print("Could not start server: %s" % exc)
        return 1
    port = httpd.server_address[1]
    url = "http://127.0.0.1:%d/" % port
    print("=" * 60)
    print("  resolve-kit Studio")
    print("  %s" % url)
    print("  Keep this window open while you use the app. Ctrl+C stops it.")
    print("=" * 60, flush=True)
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
