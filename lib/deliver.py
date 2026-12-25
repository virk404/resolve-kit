"""Delivery: render presets (ffmpeg + Resolve API), cut renders, timeline versioning."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import config as cfgmod, proc
from . import audio as audio_mod


# --------------------------------------------------------------------------
# ffmpeg render presets
# --------------------------------------------------------------------------

def render_preset(media, out, preset: str = "youtube", cfg: Optional[Dict] = None) -> Path:
    """Encode with a platform preset: youtube / shorts / review."""
    cfg = cfg or cfgmod.load_config()
    rc = cfg.get("render", {}).get(preset)
    if rc is None:
        raise ValueError("Unknown render preset '%s' (have: %s)" % (preset, list(cfg.get("render", {}))))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    proc.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(media),
        "-c:v", "libx264", "-preset", rc.get("preset", "medium"),
        "-crf", str(int(rc.get("crf", 18))),
        "-pix_fmt", "yuv420p", "-profile:v", "high",
        "-c:a", "aac", "-b:a", "%dk" % int(rc.get("audio_kb", 192)),
        "-movflags", "+faststart",
        str(out),
    ])
    return out


def render_cut(media, keeps: List[Tuple[float, float]], out, cfg: Optional[Dict] = None) -> Path:
    """Render only the keep segments as one file (trim + concat in one ffmpeg pass)."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    keeps = [(float(a), float(b)) for a, b in keeps if float(b) - float(a) > 0.05]
    if not keeps:
        raise ValueError("no keep segments to render")
    n = len(keeps)
    has_audio = audio_mod.has_audio(media)
    parts = []
    for i, (a, b) in enumerate(keeps):
        parts.append(
            "[0:v]trim=start=%.3f:end=%.3f,setpts=PTS-STARTPTS[v%d]" % (a, b, i)
        )
        if has_audio:
            parts.append(
                "[0:a]atrim=start=%.3f:end=%.3f,asetpts=PTS-STARTPTS[a%d]" % (a, b, i)
            )
    if has_audio:
        # concat expects streams per segment: [v0][a0][v1][a1]...
        labels = "".join("[v%d][a%d]" % (i, i) for i in range(n))
        parts.append("%sconcat=n=%d:v=1:a=1[v][a]" % (labels, n))
        maps = ["-map", "[v]", "-map", "[a]"]
        acodec = ["-c:a", "aac", "-b:a", "192k"]
    else:
        labels = "".join("[v%d]" % i for i in range(n))
        parts.append("%sconcat=n=%d:v=1:a=0[v]" % (labels, n))
        maps = ["-map", "[v]"]
        acodec = []
    proc.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(media),
        "-filter_complex", ";".join(parts),
        *maps,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
        *acodec,
        str(out),
    ])
    return out


# --------------------------------------------------------------------------
# Resolve render jobs (API, probed — varies by version)
# --------------------------------------------------------------------------

_RESOLVE_PRESETS = {
    "youtube": {"Format": "mp4", "Codec": "h264", "ResolutionWidth": 3840, "ResolutionHeight": 2160},
    "shorts": {"Format": "mp4", "Codec": "h264", "ResolutionWidth": 1080, "ResolutionHeight": 1920},
    "review": {"Format": "mp4", "Codec": "h264", "ResolutionWidth": 1280, "ResolutionHeight": 720},
}


def resolve_render(project, timeline, preset: str, target_dir, cfg: Optional[Dict] = None,
                   name: Optional[str] = None) -> Optional[str]:
    """Queue + start a Resolve render job. Returns job id or None."""
    cfg = cfg or cfgmod.load_config()
    base = dict(_RESOLVE_PRESETS.get(preset, {}))
    name = name or "%s_%s" % (timeline.GetName(), preset)
    base.update({
        "PresetName": "resolve-kit %s" % preset,
        "FilenamePrefix": re.sub(r"[^0-9A-Za-z_-]+", "_", name),
        "TargetDir": str(Path(target_dir)),
    })
    from . import resolve_api
    job_id = resolve_api.add_render_job(project, base)
    if job_id is None:
        return None
    if not resolve_api.start_render(project):
        return job_id  # queued but not started
    return job_id


# --------------------------------------------------------------------------
# Timeline versioning (snapshot approach — works on free)
# --------------------------------------------------------------------------

def version_snapshot(timeline, project, cfg: Optional[Dict] = None, note: str = "") -> Dict:
    """Snapshot the current timeline (map + markers) into versions/vNN.

    Resolve free has no duplicate-timeline API; this keeps restorable EDL-able
    state plus your own notes for every version.
    """
    cfg = cfg or cfgmod.load_config()
    from . import resolve_api
    vdir_root = cfgmod.state_subdir(cfg, "versions")
    tl_name = re.sub(r"[^0-9A-Za-z_-]+", "_", str(timeline.GetName() or "Timeline"))
    counter_file = vdir_root / ("%s.counter" % tl_name)
    n = int(counter_file.read_text().strip()) + 1 if counter_file.exists() else 1
    counter_file.write_text(str(n), encoding="ascii")

    vdir = vdir_root / ("%s_v%02d" % (tl_name, n))
    vdir.mkdir(parents=True, exist_ok=True)
    resolve_api.export_v1_map(timeline, project, vdir / "timeline_map.json")
    try:
        markers = timeline.GetMarkers() or {}
        (vdir / "markers.json").write_text(
            json.dumps({str(k): v for k, v in markers.items()}, indent=2, default=str),
            encoding="utf-8",
        )
    except Exception:
        pass
    meta = {
        "version": n,
        "timeline": str(timeline.GetName()),
        "created": datetime.now().isoformat(timespec="seconds"),
        "note": note,
    }
    (vdir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return {"version": n, "dir": str(vdir), "meta": meta}
