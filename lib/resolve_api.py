"""DaVinci Resolve 21 (free) scripting API helpers.

Works both inside Resolve (Workspace menu scripts pass globals()) and from
external Python. Degrades gracefully when Resolve is closed: connect() and
get_context() return None instead of raising.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import config as cfgmod


# --------------------------------------------------------------------------
# Connection
# --------------------------------------------------------------------------

def ensure_script_env(cfg: Optional[Dict] = None) -> Tuple[Path, Path]:
    """Set RESOLVE_SCRIPT_LIB and put the Modules dir on sys.path."""
    cfg = cfg or cfgmod.load_config()
    paths = cfgmod.resolve_paths(cfg)
    if paths["script_dll"].exists():
        os.environ["RESOLVE_SCRIPT_LIB"] = str(paths["script_dll"])
    if str(paths["modules_dir"]) and paths["modules_dir"].exists() and str(paths["modules_dir"]) not in sys.path:
        sys.path.insert(0, str(paths["modules_dir"]))
    return paths["script_dll"], paths["modules_dir"]


def connect(script_globals: Optional[dict] = None, cfg: Optional[Dict] = None):
    """Return the Resolve app object or None (never raises)."""
    try:
        ensure_script_env(cfg)
    except Exception:
        pass
    if script_globals is not None:
        res = script_globals.get("resolve")
        if res is not None:
            return res
        bmd = script_globals.get("bmd")
        if bmd is not None:
            try:
                app = bmd.scriptapp("Resolve")
                if app is not None:
                    return app
            except Exception:
                pass
    try:
        import DaVinciResolveScript as dvr  # type: ignore
        return dvr.scriptapp("Resolve")
    except Exception:
        return None


def get_context(script_globals: Optional[dict] = None, cfg: Optional[Dict] = None):
    """Return (resolve, project, timeline); any may be None with a logged reason."""
    res = connect(script_globals, cfg)
    if res is None:
        print("[kit] DaVinci Resolve is not running or scripting is unavailable.")
        return None, None, None
    try:
        pm = res.GetProjectManager()
        project = pm.GetCurrentProject() if pm else None
    except Exception as exc:
        print("[kit] ProjectManager error: %s" % exc)
        return res, None, None
    if project is None:
        print("[kit] No project open in DaVinci Resolve.")
        return res, None, None
    try:
        timeline = project.GetCurrentTimeline()
    except Exception:
        timeline = None
    if timeline is None:
        print("[kit] No timeline open in the current project.")
    return res, project, timeline


def resolve_process_running() -> bool:
    """True if Resolve.exe is running (tasklist; no extra dependencies)."""
    try:
        import subprocess
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq Resolve.exe", "/NH"],
            capture_output=True, text=True, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        return "resolve.exe" in out.lower()
    except Exception:
        return False


def wait_for_resolve(timeout_sec: float = 120.0, cfg: Optional[Dict] = None):
    """Poll for the scripting API (used after launching Resolve)."""
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        res = connect(cfg=cfg)
        if res is not None:
            return res
        time.sleep(2.0)
    return None


# --------------------------------------------------------------------------
# Timeline helpers
# --------------------------------------------------------------------------

def _is_clip_enabled(item) -> bool:
    try:
        fn = getattr(item, "GetClipEnabled", None)
        if callable(fn):
            return bool(fn())
    except Exception:
        pass
    return True


def timeline_fps(timeline, project=None) -> float:
    """Parse the active timeline fps robustly ('29.97', '29.97 DF', numbers...)."""
    raw = None
    try:
        raw = timeline.GetSetting("timelineFrameRate")
    except Exception:
        raw = None
    if not raw and project is not None:
        try:
            raw = project.GetSetting("timelineFrameRate")
        except Exception:
            raw = None
    if isinstance(raw, (int, float)) and float(raw) > 0:
        return float(raw)
    if isinstance(raw, str):
        m = re.search(r"(\d+(?:\.\d+)?)", raw)
        if m and float(m.group(1)) > 0:
            return float(m.group(1))
    return 30.0


def export_v1_map(timeline, project, out_path) -> Dict:
    """Write a JSON map of enabled Track V1 clips (fps-correct, timeline-relative)."""
    fps = timeline_fps(timeline, project)
    tl_start_frame = int(timeline.GetStartFrame() or 0)
    raw_items = timeline.GetItemListInTrack("video", 1) or []
    items = [it for it in raw_items if it is not None and _is_clip_enabled(it)]
    items.sort(key=lambda it: int(it.GetStart() or 0))

    clips = []
    max_end = 0.0
    for item in items:
        file_path = ""
        try:
            mpi = item.GetMediaPoolItem()
            if mpi is not None:
                file_path = str(mpi.GetClipProperty("File Path") or "").strip()
        except Exception:
            pass
        tl_start_sec = max(0.0, (int(item.GetStart() or 0) - tl_start_frame) / fps)
        duration_sec = max(0.0, int(item.GetDuration() or 0) / fps)
        source_in_sec = max(0.0, int(item.GetLeftOffset() or 0) / fps)
        max_end = max(max_end, tl_start_sec + duration_sec)
        clips.append({
            "clip_name": str(item.GetName() or ""),
            "file_path": file_path,
            "timeline_start_sec": round(tl_start_sec, 6),
            "duration_sec": round(duration_sec, 6),
            "source_in_sec": round(source_in_sec, 6),
        })

    payload = {
        "timeline_name": str(timeline.GetName() or "Timeline"),
        "timeline_fps": round(fps, 4),
        "timeline_start_frame": tl_start_frame,
        "total_duration_sec": round(max_end, 4),
        "clip_count": len(clips),
        "clips": clips,
    }
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(out_path)
    return payload


def sec_to_timeline_frame(timeline, project, sec: float) -> int:
    """Timeline-relative seconds -> absolute frame id for AddMarker."""
    fps = timeline_fps(timeline, project)
    base = int(timeline.GetStartFrame() or 0)
    return base + int(round(float(sec) * fps))


def add_markers(timeline, project, times_sec: List[float], color: str = "Blue",
                name_prefix: str = "KIT", note: str = "", limit: int = 500) -> int:
    """Add colored markers at timeline-relative seconds. Returns count added."""
    added = 0
    for idx, t in enumerate(times_sec[:limit], start=1):
        frame = sec_to_timeline_frame(timeline, project, t)
        try:
            if timeline.AddMarker(frame, color, "%s %d" % (name_prefix, idx), note, 1):
                added += 1
        except Exception:
            pass
    return added


def clear_markers(timeline, colors: Optional[List[str]] = None) -> int:
    """Delete all (or specific colored) markers. Returns count removed."""
    try:
        markers = timeline.GetMarkers() or {}
    except Exception:
        return 0
    removed = 0
    for frame_id, data in list(markers.items()):
        try:
            if colors is None or (data.get("color") in colors if isinstance(data, dict) else True):
                if timeline.DeleteMarkerAtFrame(int(frame_id)):
                    removed += 1
        except Exception:
            pass
    return removed


# --------------------------------------------------------------------------
# Media pool / bins / timeline creation
# --------------------------------------------------------------------------

def import_media(project, paths) -> List:
    """Import media files into the Master bin. Returns imported pool items."""
    mp = project.GetMediaPool()
    if mp is None:
        raise RuntimeError("Could not access Media Pool.")
    try:
        mp.SetCurrentFolder(mp.GetRootFolder())
    except Exception:
        pass
    items = mp.ImportMedia([str(p) for p in paths]) or []
    return items


def init_bins(project, bin_names: List[str]) -> Dict[str, int]:
    """Create standard bins under Master bin. Returns {created, skipped}."""
    mp = project.GetMediaPool()
    root = mp.GetRootFolder() if mp else None
    if root is None:
        raise RuntimeError("Could not access the project Master bin.")
    existing = set()
    for sub in (root.GetSubFolderList() or []):
        try:
            existing.add(str(sub.GetName()))
        except Exception:
            pass
    created, skipped = [], []
    for name in bin_names:
        if name in existing:
            skipped.append(name)
        else:
            sub = mp.AddSubFolder(root, name)
            (created if sub is not None else skipped).append(name)
    return {"created": len(created), "skipped": len(skipped), "names_created": created}


def create_timeline_from_clip(project, name: str, mpi) -> Any:
    """Create a new timeline containing one whole clip, return it (or None)."""
    mp = project.GetMediaPool()
    try:
        tl = mp.CreateTimelineFromClips(str(name), [mpi])
        return tl
    except Exception as exc:
        print("[kit] CreateTimelineFromClips failed: %s" % exc)
        return None


def import_edl_as_timeline(project, edl_path) -> Any:
    """Import a CMX3600 EDL as a new timeline. Requires source media already in pool."""
    mp = project.GetMediaPool()
    try:
        tl = mp.ImportTimelineFromFile(str(edl_path))
        return tl
    except Exception as exc:
        print("[kit] ImportTimelineFromFile failed: %s" % exc)
        return None


def append_segments(project, timeline, mpi, segments_sec: List[Tuple[float, float]],
                    track_index: int = 1) -> int:
    """Append source segments [(start_sec, end_sec), ...] to the CURRENT timeline V1."""
    fps = timeline_fps(timeline, project)
    rec_frame = int(timeline.GetEndFrame() or 0)
    clip_infos = []
    for start_sec, end_sec in segments_sec:
        clip_infos.append({
            "mediaPoolItem": mpi,
            "startFrame": int(round(start_sec * fps)),
            "endFrame": int(round(end_sec * fps)),
            "trackIndex": track_index,
            "recordFrame": int(rec_frame),
        })
        rec_frame += int(round((end_sec - start_sec) * fps))
    mp = project.GetMediaPool()
    ok = None
    try:
        ok = mp.AppendToTimeline(clip_infos)
    except Exception as exc:
        print("[kit] AppendToTimeline failed: %s" % exc)
    return len(clip_infos) if ok else 0


# --------------------------------------------------------------------------
# Subtitle track (ST1) placement
# --------------------------------------------------------------------------

def place_srt_on_st1(project, timeline, srt_path) -> int:
    """Import an SRT and place it on subtitle track 1 (replaces existing ST1)."""
    srt_path = Path(srt_path)
    if not srt_path.exists():
        raise FileNotFoundError("SRT not found: %s" % srt_path)
    mp = project.GetMediaPool()
    if mp is None:
        raise RuntimeError("Could not access Media Pool.")

    # Clear existing ST1 content so the new file anchors at frame 0.
    try:
        existing = timeline.GetItemListInTrack("subtitle", 1) or []
        if existing:
            timeline.DeleteClips(existing, False)
            remaining = timeline.GetItemListInTrack("subtitle", 1) or []
            if remaining:
                timeline.DeleteTrack("subtitle", 1)
                timeline.AddTrack("subtitle")
    except Exception:
        pass
    # Ensure a subtitle track exists.
    try:
        if int(timeline.GetTrackCount("subtitle") or 0) == 0:
            timeline.AddTrack("subtitle")
    except Exception:
        pass

    root = mp.GetRootFolder()
    if root is not None:
        try:
            mp.SetCurrentFolder(root)
            # Remove stale pool item with the same srt filename.
            srt_name = srt_path.name.lower()
            stale = []
            for c in (root.GetClipList() or []):
                try:
                    cname = str(c.GetName() or "").strip().lower()
                    if cname == srt_name:
                        stale.append(c)
                except Exception:
                    pass
            if stale:
                mp.DeleteClips(stale)
        except Exception:
            pass

    imported = mp.ImportMedia([str(srt_path)])
    if not imported:
        raise RuntimeError("Resolve failed to import the SRT: %s" % srt_path)
    item = imported[0]
    try:
        mp.AppendToTimeline([item])
    except Exception:
        try:
            mp.AppendToTimeline([{"mediaPoolItem": item}])
        except Exception as exc:
            raise RuntimeError("AppendToTimeline for subtitle failed: %s" % exc)
    try:
        placed = timeline.GetItemListInTrack("subtitle", 1) or []
    except Exception:
        placed = []
    return len(placed)


# --------------------------------------------------------------------------
# Project management (probed — API varies by version)
# --------------------------------------------------------------------------

def create_project(name: str, cfg: Optional[Dict] = None):
    res = connect(cfg=cfg)
    if res is None:
        return None
    pm = res.GetProjectManager()
    try:
        return pm.CreateProject(name)
    except Exception as exc:
        print("[kit] CreateProject failed: %s" % exc)
        return None


def close_project(project, cfg: Optional[Dict] = None) -> bool:
    res = connect(cfg=cfg)
    if res is None:
        return False
    pm = res.GetProjectManager()
    for meth, args in (("CloseProject", (project,)), ("CloseProject", (project.GetName(),))):
        try:
            fn = getattr(pm, meth, None)
            if callable(fn) and fn(*args):
                return True
        except Exception:
            continue
    return False


def delete_project(name: str, cfg: Optional[Dict] = None) -> bool:
    res = connect(cfg=cfg)
    if res is None:
        return False
    pm = res.GetProjectManager()
    try:
        return bool(pm.DeleteProject(name))
    except Exception as exc:
        print("[kit] DeleteProject failed (delete '%s' manually in Resolve): %s" % (name, exc))
        return False


def save_project(project) -> bool:
    try:
        return bool(project.SaveProject())
    except Exception:
        return False


# --------------------------------------------------------------------------
# Render jobs (probed)
# --------------------------------------------------------------------------

def add_render_job(project, settings: Dict) -> Optional[str]:
    try:
        job_id = project.AddRenderJob(settings)
        return str(job_id) if job_id else None
    except Exception as exc:
        print("[kit] AddRenderJob failed: %s" % exc)
        return None


def start_render(project, limit: Optional[int] = None) -> bool:
    try:
        ok = project.StartRender() if limit is None else project.StartRender(limit)
        return bool(ok)
    except Exception as exc:
        print("[kit] StartRender failed: %s" % exc)
        return False
