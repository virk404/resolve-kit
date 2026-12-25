"""Scene detection via ffmpeg (no extra dependencies) -> markers / EDL splits."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional

from . import config as cfgmod
from . import audio as audio_mod, formats


def detect_scenes(media, threshold: float = 0.35, min_interval: float = 0.8,
                  limit: float = 0.0) -> List[float]:
    """Return scene-change timestamps (sec) using ffmpeg's scene score.

    ``limit`` > 0 stops decoding after that many seconds (Edit Machine anchors).
    """
    from . import proc
    cmd = [
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(media),
        "-vf", "select='gt(scene,%.3f)',showinfo" % float(threshold),
        "-f", "null", "-",
    ]
    if limit and float(limit) > 0:
        cmd[5:5] = ["-t", "%.3f" % float(limit)]  # output option, after "-i media"
    text = proc.run_text(cmd)
    times: List[float] = []
    for m in re.finditer(r"pts_time:([0-9]+(?:\.[0-9]+)?)", text):
        t = float(m.group(1))
        if not times or t - times[-1] >= min_interval:
            times.append(round(t, 3))
    return times


def scenes_to_segments(total_dur: float, scene_times: List[float]) -> List[List[float]]:
    """Convert scene times into [start, end] segments covering the whole file."""
    cuts = [0.0]
    for t in scene_times:
        if t > 0.5 and t < total_dur - 0.5 and t > cuts[-1] + 0.5:
            cuts.append(t)
    cuts.append(total_dur)
    return [[round(cuts[i], 3), round(cuts[i + 1], 3)] for i in range(len(cuts) - 1)]


def split_on_scenes(media, cfg: Optional[Dict] = None, out_edl: Optional[Path] = None) -> Dict:
    """Write an EDL that cuts the media at every detected scene change."""
    cfg = cfg or cfgmod.load_config()
    sc = cfg.get("scenes", {})
    media = Path(media)
    times = detect_scenes(
        media,
        threshold=float(sc.get("threshold", 0.35)),
        min_interval=float(sc.get("min_interval_sec", 0.8)),
    )
    total = audio_mod.probe_duration(media)
    segments = scenes_to_segments(total, times)
    fps = audio_mod.probe_fps(media) or 30.0

    events = []
    rec = 0.0
    for a, b in segments:
        events.append({
            "src_in": a, "src_out": b, "rec_in": rec, "rec_out": rec + (b - a),
            "clip_name": media.name,
        })
        rec += b - a
    if out_edl is None:
        out_edl = cfgmod.state_subdir(cfg, "edl") / ("%s_scenes.edl" % media.stem)
    edl_text = formats.build_edl(events, "%s scene split" % media.stem, fps)
    return {
        "media": str(media),
        "scene_count": len(times),
        "scenes": times,
        "segment_count": len(segments),
        "edl": str(formats.write_edl(edl_text, out_edl)),
    }
