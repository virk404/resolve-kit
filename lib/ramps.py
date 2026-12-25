"""Speed-ramp engine for the Edit Machine (local, stdlib + ffmpeg only).

Concepts
--------
* A ramp is a list of keyframes ``{"t": 0..1, "v": speed_multiplier}`` over the
  clip's output timeline.  ``v = 2.0`` plays twice as fast, ``v = 0.5`` is
  half-speed slow motion.
* Speed is interpolated between keys (smoothstep or linear).  Because a
  variable-speed clip consumes ``integral(speed)`` source seconds, the output
  duration is ``source_duration / average_speed``.
* For ffmpeg we build the exact inverse map (source time -> output time) as a
  piecewise-linear ``setpts`` expression, so the baked MP4 really plays the
  ramp.  When the source has audio, the same piecewise map is mirrored onto
  the audio stream with per-segment ``atrim`` + ``atempo`` (pitch-preserving)
  so the baked file keeps sound in sync; ``include_audio=False`` (or a silent
  source) gives a video-only bake.
* Beat / cut anchors (``anchors_for``) expose musical beats (optional librosa)
  and scene cuts in source seconds; ``snap_keys_to_anchors`` moves interior
  keyframes so the speed change lands on a nearby anchor.
* For Resolve, the same plan is written as JSON + CMX3600 EDL for the baked
  clip; ``scripts/kit_13_speed_ramp.py`` reads the latest plan, tries the
  native speed API if present, always drops Orange keyframe markers and never
  fails hard when the free build cannot retime.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import config as cfgmod
from . import formats, proc

KF_COUNTS = (3, 4, 5)
SPEED_MIN = 0.1
SPEED_MAX = 8.0
RATIOS = ("16:9", "9:16")
DEFAULT_RATIO = "16:9"
SNAP_TOL = 0.18  # seconds (output timeline) a keyframe may move to reach an anchor
ANCHOR_MODES = ("all", "beats", "cuts")


def norm_ratio(value: Any) -> str:
    """Normalise a canvas choice to '16:9' (long-form) or '9:16' (reels)."""
    s = str(value or "").strip().lower()
    if s in ("9:16", "vertical", "portrait", "reel", "reels", "short", "shorts"):
        return "9:16"
    return "16:9"


def ratio_dims(width: Any = 0, height: Any = 0, ratio: Any = None) -> Tuple[int, int]:
    """Output (width, height) for the baked clip.

    16:9 keeps the source dimensions (even-rounded for x264/yuv420p).
    9:16 centre-crops to a vertical reel canvas: 720x1280 for 720p-and-under
    sources, 1080x1920 for larger ones (same rule as the caption previews).
    """
    w = int(width or 0)
    h = int(height or 0)
    if norm_ratio(ratio) == "9:16":
        oh = 1280 if h <= 720 else 1920
        return (720, 1280) if oh == 1280 else (1080, 1920)
    if w <= 0 or h <= 0:
        return (1280, 720)
    return (w - (w % 2), h - (h % 2))


def ratio_filter(ratio: Any = None, width: Any = 0, height: Any = 0) -> str:
    """ffmpeg filter prefix for the output canvas ('' for 16:9, centre-crop for 9:16)."""
    if norm_ratio(ratio) != "9:16":
        return ""
    ow, oh = ratio_dims(width, height, "9:16")
    return "scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d" % (ow, oh, ow, oh)

# --------------------------------------------------------------------------
# 16 ramp presets.  Keys are [t, speed]; t runs 0..1 on the output timeline.
# The first 12 ids are stable (saved plans/URLs reference them); the last 4
# are the Edit Machine extras: freeze-frame, zigzag, double-dip, ladder.
# --------------------------------------------------------------------------

PRESETS: List[Dict[str, Any]] = [
    {
        "id": "smooth-bell", "name": "Smooth Bell", "ease": "smooth",
        "desc": "Slow in, fast through the middle, slow out.",
        "keys": {
            3: [[0, 0.25], [0.5, 2.5], [1, 0.25]],
            4: [[0, 0.25], [0.34, 2.2], [0.66, 2.2], [1, 0.25]],
            5: [[0, 0.25], [0.25, 1.5], [0.5, 2.8], [0.75, 1.5], [1, 0.25]],
        },
    },
    {
        "id": "ramp-up", "name": "Ramp Up", "ease": "smooth",
        "desc": "Eases in slowly, finishes at full speed.",
        "keys": {
            3: [[0, 0.25], [0.5, 1.1], [1, 4]],
            4: [[0, 0.25], [0.33, 0.65], [0.66, 1.6], [1, 4]],
            5: [[0, 0.25], [0.25, 0.45], [0.5, 1.0], [0.75, 2.1], [1, 4]],
        },
    },
    {
        "id": "ramp-down", "name": "Ramp Down", "ease": "smooth",
        "desc": "Starts fast, settles into slow motion.",
        "keys": {
            3: [[0, 4], [0.5, 1.1], [1, 0.25]],
            4: [[0, 4], [0.33, 2.1], [0.66, 0.65], [1, 0.25]],
            5: [[0, 4], [0.25, 2.4], [0.5, 1.0], [0.75, 0.45], [1, 0.25]],
        },
    },
    {
        "id": "valley-dip", "name": "Valley Dip", "ease": "smooth",
        "desc": "Fast in, slow-motion dip, fast out.",
        "keys": {
            3: [[0, 4], [0.5, 0.25], [1, 4]],
            4: [[0, 4], [0.33, 0.45], [0.66, 0.45], [1, 4]],
            5: [[0, 4], [0.25, 1.5], [0.5, 0.25], [0.75, 1.5], [1, 4]],
        },
    },
    {
        "id": "cliff", "name": "Cliff", "ease": "smooth",
        "desc": "Holds fast, then drops off a cliff into slow motion.",
        "keys": {
            3: [[0, 4], [0.55, 0.25], [1, 0.25]],
            4: [[0, 4], [0.4, 4], [0.58, 0.25], [1, 0.25]],
            5: [[0, 4], [0.35, 4], [0.55, 0.25], [0.78, 0.25], [1, 0.25]],
        },
    },
    {
        "id": "stair", "name": "Stair Step", "ease": "smooth",
        "desc": "Slow, a flat fast plateau, then slow again.",
        "keys": {
            3: [[0, 0.25], [0.5, 2.8], [1, 0.25]],
            4: [[0, 0.25], [0.3, 3.2], [0.7, 3.2], [1, 0.25]],
            5: [[0, 0.25], [0.22, 3.2], [0.5, 3.2], [0.78, 3.2], [1, 0.25]],
        },
    },
    {
        "id": "heartbeat", "name": "Heartbeat", "ease": "smooth",
        "desc": "Two quick pulses with a slow breath between them.",
        "keys": {
            3: [[0, 0.3], [0.5, 3.2], [1, 0.3]],
            4: [[0, 0.3], [0.28, 3.6], [0.58, 0.35], [1, 2.6]],
            5: [[0, 0.3], [0.22, 3.6], [0.46, 0.35], [0.72, 3.6], [1, 0.3]],
        },
    },
    {
        "id": "whip-in", "name": "Whip In", "ease": "smooth",
        "desc": "Snaps in fast, then eases down to slow motion.",
        "keys": {
            3: [[0, 5], [0.5, 1], [1, 0.35]],
            4: [[0, 5], [0.25, 2.0], [0.55, 0.6], [1, 0.35]],
            5: [[0, 5], [0.2, 3.0], [0.42, 1.2], [0.68, 0.5], [1, 0.35]],
        },
    },
    {
        "id": "whip-out", "name": "Whip Out", "ease": "smooth",
        "desc": "Starts slow and whips out at the end.",
        "keys": {
            3: [[0, 0.35], [0.5, 1], [1, 5]],
            4: [[0, 0.35], [0.33, 0.6], [0.65, 2.0], [1, 5]],
            5: [[0, 0.35], [0.25, 0.5], [0.5, 1.2], [0.75, 3.0], [1, 5]],
        },
    },
    {
        "id": "flash", "name": "Flash", "ease": "smooth",
        "desc": "A short fast spike in the middle of slow motion.",
        "keys": {
            3: [[0, 0.35], [0.5, 4], [1, 0.35]],
            4: [[0, 0.35], [0.4, 4.5], [0.6, 0.35], [1, 0.35]],
            5: [[0, 0.35], [0.35, 0.5], [0.5, 5], [0.65, 0.5], [1, 0.35]],
        },
    },
    {
        "id": "triple-peak", "name": "Triple Peak", "ease": "smooth",
        "desc": "Three fast hits across the clip.",
        "keys": {
            3: [[0, 3.6], [0.5, 0.35], [1, 3.6]],
            4: [[0, 3.6], [0.33, 0.35], [0.66, 3.6], [1, 0.35]],
            5: [[0, 3.6], [0.25, 0.35], [0.5, 3.6], [0.75, 0.35], [1, 3.6]],
        },
    },
    {
        "id": "double-ramp", "name": "Double Ramp", "ease": "smooth",
        "desc": "Two stacked surges — speed, dip, speed again.",
        "keys": {
            3: [[0, 0.3], [0.5, 1], [1, 4]],
            4: [[0, 0.3], [0.33, 3.2], [0.66, 0.55], [1, 3.4]],
            5: [[0, 0.3], [0.25, 3.2], [0.5, 0.5], [0.75, 3.2], [1, 0.3]],
        },
    },
    {
        "id": "freeze-frame", "name": "Freeze Frame", "ease": "smooth",
        "desc": "Drops into a deep slow-motion hold mid-clip, then speeds out.",
        "keys": {
            3: [[0, 2.2], [0.5, 0.15], [1, 2.2]],
            4: [[0, 2.4], [0.25, 0.15], [0.75, 0.15], [1, 2.4]],
            5: [[0, 2.4], [0.22, 0.15], [0.5, 0.15], [0.78, 0.15], [1, 2.4]],
        },
    },
    {
        "id": "zigzag", "name": "Zig Zag", "ease": "smooth",
        "desc": "Alternating slow-motion and fast swings across the clip.",
        "keys": {
            3: [[0, 0.4], [0.5, 3.2], [1, 0.4]],
            4: [[0, 0.4], [0.3, 3.2], [0.65, 0.4], [1, 3.2]],
            5: [[0, 0.4], [0.25, 3.2], [0.5, 0.4], [0.75, 3.2], [1, 0.4]],
        },
    },
    {
        "id": "double-dip", "name": "Double Dip", "ease": "smooth",
        "desc": "Two slow-motion valleys with a fast pulse between them.",
        "keys": {
            3: [[0, 0.35], [0.5, 3.6], [1, 0.35]],
            4: [[0, 0.35], [0.3, 3.6], [0.6, 0.35], [1, 3.6]],
            5: [[0, 0.35], [0.22, 3.6], [0.5, 0.35], [0.78, 3.6], [1, 0.35]],
        },
    },
    {
        "id": "ladder", "name": "Ladder", "ease": "smooth",
        "desc": "Three stepped speeds — slow, medium, then fast.",
        "keys": {
            3: [[0, 0.3], [0.5, 1.1], [1, 3.8]],
            4: [[0, 0.3], [0.3, 0.3], [0.62, 1.1], [1, 3.8]],
            5: [[0, 0.3], [0.25, 0.3], [0.5, 1.1], [0.75, 1.1], [1, 3.8]],
        },
    },
]
PRESET_BY_ID = {p["id"]: p for p in PRESETS}
DEFAULT_PRESET = "smooth-bell"

_PROBE_CACHE: Dict[str, Tuple[float, float, Dict[str, Any]]] = {}


# --------------------------------------------------------------------------
# Presets & keys
# --------------------------------------------------------------------------

def preset_list() -> List[Dict[str, Any]]:
    """Public preset list (deep-ish copy safe for JSON)."""
    out = []
    for p in PRESETS:
        out.append({
            "id": p["id"], "name": p["name"], "desc": p["desc"], "ease": p["ease"],
            "keys": {str(n): [{"t": float(t), "v": float(v)} for t, v in p["keys"][n]] for n in KF_COUNTS},
        })
    return out


def get_preset(preset_id: Optional[str]) -> Dict[str, Any]:
    p = PRESET_BY_ID.get(str(preset_id or ""))
    if not p:
        raise ValueError("Unknown ramp preset: %s" % preset_id)
    return p


def norm_kf(value: Any) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = 3
    if n not in KF_COUNTS:
        n = min(KF_COUNTS, key=lambda k: abs(k - n))
    return n


def clean_keys(raw: Any) -> List[Dict[str, float]]:
    """Validate an arbitrary keyframe list: sorted, t clamped 0..1, first t=0, last t=1."""
    out: List[Dict[str, float]] = []
    if isinstance(raw, (list, tuple)):
        for item in raw:
            try:
                if isinstance(item, dict):
                    t, v = float(item.get("t")), float(item.get("v"))
                else:
                    t, v = float(item[0]), float(item[1])
            except (TypeError, ValueError, IndexError):
                continue
            if not (math.isfinite(t) and math.isfinite(v)):
                continue
            out.append({"t": max(0.0, min(1.0, t)), "v": max(SPEED_MIN, min(SPEED_MAX, v))})
    if len(out) < 2:
        raise ValueError("A ramp needs at least two keyframes.")
    out.sort(key=lambda k: k["t"])
    # enforce strictly increasing t so interpolation never divides by zero
    clean: List[Dict[str, float]] = []
    for k in out:
        if clean and k["t"] <= clean[-1]["t"] + 0.005:
            if len(clean) == 1:
                k = {"t": min(0.99, clean[-1]["t"] + 0.01), "v": k["v"]}
            else:
                continue
        clean.append(k)
    clean[0]["t"] = 0.0
    clean[-1]["t"] = 1.0
    if len(clean) > 9:
        clean = clean[:8] + [clean[-1]]
    return clean


def keys_for(preset_id: Optional[str], kf: int = 3, custom_keys: Any = None) -> List[Dict[str, float]]:
    if custom_keys:
        return clean_keys(custom_keys)
    p = get_preset(preset_id)
    n = norm_kf(kf)
    return [{"t": float(t), "v": float(v)} for t, v in p["keys"][n]]


def ease_value(u: float, ease: str = "smooth") -> float:
    u = max(0.0, min(1.0, float(u)))
    if str(ease).lower() == "linear":
        return u
    return u * u * (3.0 - 2.0 * u)


def speed_at(keys: Sequence[Dict[str, float]], t: float, ease: str = "smooth") -> float:
    """Speed multiplier at normalized output time t (0..1)."""
    t = max(0.0, min(1.0, float(t)))
    if t <= keys[0]["t"]:
        return float(keys[0]["v"])
    if t >= keys[-1]["t"]:
        return float(keys[-1]["v"])
    for i in range(len(keys) - 1):
        a, b = keys[i], keys[i + 1]
        if a["t"] <= t <= b["t"]:
            span = b["t"] - a["t"]
            if span <= 1e-9:
                return float(b["v"])
            u = ease_value((t - a["t"]) / span, ease)
            return float(a["v"] + (b["v"] - a["v"]) * u)
    return float(keys[-1]["v"])


# --------------------------------------------------------------------------
# Speed curve -> source remap
# --------------------------------------------------------------------------

def _sample_count(keys: Sequence[Dict[str, float]]) -> int:
    return max(48, (len(keys) - 1) * 24)


def remap_table(keys: Sequence[Dict[str, float]], duration: float, ease: str = "smooth",
                samples: Optional[int] = None) -> Dict[str, Any]:
    """Integrate speed over the output timeline.

    Returns knots in output time (u, 0..1) with the normalized source position
    q(u) = integral_0^u speed / integral_0^1 speed, plus output duration.
    """
    duration = max(0.05, float(duration))
    n = int(samples or _sample_count(keys))
    us = [i / n for i in range(n + 1)]
    vs = [speed_at(keys, u, ease) for u in us]
    cum = [0.0]
    for i in range(1, n + 1):
        cum.append(cum[-1] + 0.5 * (vs[i] + vs[i - 1]) * (us[i] - us[i - 1]))
    total = cum[-1]
    if total <= 1e-9:
        total = 1.0
        cum = list(us)
    avg = total  # integral over u in [0,1]
    out_duration = duration / avg
    q = [c / total for c in cum]
    return {
        "u": us, "v": vs, "q": q, "cum": cum, "total": total,
        "avg_speed": avg, "out_duration": out_duration, "duration": duration,
        "samples": n,
    }


def source_fraction_at(keys: Sequence[Dict[str, float]], u: float, ease: str = "smooth") -> float:
    """Normalized source position (0..1) at normalized output time u."""
    u = max(0.0, min(1.0, float(u)))
    tab = remap_table(keys, 1.0, ease)
    us, q = tab["u"], tab["q"]
    for i in range(len(us) - 1):
        if us[i] <= u <= us[i + 1]:
            span = us[i + 1] - us[i]
            f = (u - us[i]) / span if span > 1e-12 else 0.0
            return q[i] + (q[i + 1] - q[i]) * f
    return q[-1]


def analyze(preset_id: Optional[str], kf: int = 3, duration: float = 10.0, fps: float = 30.0,
            custom_keys: Any = None, ease: Optional[str] = None, smooth: bool = False,
            curve_samples: int = 96, ratio: Any = None, src_width: Any = 0,
            src_height: Any = 0) -> Dict[str, Any]:
    """Full ramp analysis used by the UI, CLI, ffmpeg bake and Resolve plan."""
    duration = max(0.2, float(duration or 10.0))
    fps = max(1.0, float(fps or 30.0))
    r = norm_ratio(ratio)
    ow, oh = ratio_dims(src_width, src_height, r)
    if custom_keys:
        keys = clean_keys(custom_keys)
        preset_id = str(preset_id or DEFAULT_PRESET)
        p = PRESET_BY_ID.get(preset_id) or {"id": preset_id, "name": "Custom Ramp", "desc": "", "ease": "smooth"}
        ease = ease or p.get("ease", "smooth")
    else:
        p = get_preset(preset_id)
        preset_id = p["id"]
        keys = keys_for(preset_id, kf)
        ease = ease or p.get("ease", "smooth")
    ease = "linear" if str(ease).lower() == "linear" else "smooth"
    tab = remap_table(keys, duration, ease)
    out_duration = tab["out_duration"]
    avg = tab["avg_speed"]

    # dense curve for the graph (speed vs normalized output time)
    curve = [{"t": i / curve_samples, "v": speed_at(keys, i / curve_samples, ease)} for i in range(curve_samples + 1)]
    remap = [{"t": tab["u"][i], "src": tab["q"][i]} for i in range(len(tab["u"]))]
    keyframes = []
    for idx, k in enumerate(keys):
        src_frac = source_fraction_at(keys, k["t"], ease)
        keyframes.append({
            "index": idx,
            "t": k["t"], "speed": k["v"],
            "out_sec": k["t"] * out_duration,
            "src_sec": src_frac * duration,
        })
    markers = []
    for k in keyframes:
        markers.append({
            "out_sec": round(k["out_sec"], 3),
            "frame": int(round(k["out_sec"] * fps)),
            "speed": round(k["speed"], 3),
            "name": "RAMP %.2fx" % k["speed"],
            "note": "%s · key %d/%d · src %.2fs" % (p["name"], k["index"] + 1, len(keys), k["src_sec"]),
        })
    expr = setpts_expression(keys, duration, ease)
    vf = build_vf(expr, fps, smooth, ratio=r, width=src_width, height=src_height)
    return {
        "preset": {"id": preset_id, "name": p["name"], "desc": p.get("desc", ""), "ease": ease},
        "kf": len(keys), "keys": keys, "ease": ease, "smooth": bool(smooth),
        "ratio": r, "out_width": ow, "out_height": oh,
        "duration": round(duration, 3), "fps": round(fps, 3),
        "avg_speed": round(avg, 4), "out_duration": round(out_duration, 3),
        "min_speed": round(min(k["v"] for k in keys), 3),
        "max_speed": round(max(k["v"] for k in keys), 3),
        "curve": curve, "remap": remap, "keyframes": keyframes, "markers": markers,
        "ffmpeg_expr": expr, "vf": vf,
    }


# --------------------------------------------------------------------------
# ffmpeg setpts expression + bake
# --------------------------------------------------------------------------

def _fmt(x: float) -> str:
    s = ("%.6f" % float(x)).rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def _remap_knots(tab: Dict[str, Any], duration: float,
                 segments: int = 24) -> Tuple[List[float], List[float]]:
    """Sample the ramp as (source_sec, output_sec) knot pairs (shared by video + audio)."""
    n = max(8, int(segments))
    xs: List[float] = []
    ys: List[float] = []
    for i in range(n + 1):
        u = i / n
        q = _interp(tab["u"], tab["q"], u)
        xs.append(duration * q)
        ys.append(u * tab["out_duration"])
    return xs, ys


def setpts_expression(keys: Sequence[Dict[str, float]], duration: float, ease: str = "smooth",
                      segments: int = 24) -> str:
    """Piecewise-linear source-time -> output-time map for ffmpeg's setpts.

    Expression is in seconds (divide by TB in build_vf).  X = source seconds.
    """
    tab = remap_table(keys, duration, ease)
    xs, ys = _remap_knots(tab, duration, segments)
    # drop duplicate x knots (slow-mo can make source progress tiny but never zero)
    X = "((PTS-STARTPTS)*TB)"
    expr = _fmt(ys[-1])
    for i in range(len(xs) - 2, -1, -1):
        x0, x1 = xs[i], xs[i + 1]
        y0, y1 = ys[i], ys[i + 1]
        span = x1 - x0
        slope = (y1 - y0) / span if span > 1e-9 else 0.0
        seg = "(%s+%s*(%s-%s))" % (_fmt(y0), _fmt(slope), X, _fmt(x0))
        expr = "if(lt(%s,%s),%s,%s)" % (X, _fmt(x1), seg, expr)
    return "(%s)/TB" % expr


def _interp(xs: Sequence[float], ys: Sequence[float], x: float) -> float:
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    for i in range(len(xs) - 1):
        if xs[i] <= x <= xs[i + 1]:
            span = xs[i + 1] - xs[i]
            f = (x - xs[i]) / span if span > 1e-12 else 0.0
            return ys[i] + (ys[i + 1] - ys[i]) * f
    return ys[-1]


def atempo_chain(speed: float) -> List[str]:
    """ffmpeg ``atempo`` filters multiplying to ``speed`` (each stage stays in 0.5..2)."""
    s = float(speed)
    if not math.isfinite(s) or s <= 0:
        s = 1.0
    out: List[str] = []
    guard = 0
    while s > 2.0 + 1e-6 and guard < 12:
        out.append("atempo=2")
        s /= 2.0
        guard += 1
    while s < 0.5 - 1e-6 and guard < 12:
        out.append("atempo=0.5")
        s /= 0.5
        guard += 1
    out.append("atempo=%s" % _fmt(s))
    return out


def audio_filter_chain(keys: Sequence[Dict[str, float]], duration: float, ease: str = "smooth",
                       segments: int = 24) -> str:
    """ffmpeg filter_complex chain retiming ``[0:a]`` to match the video ramp.

    Each piecewise segment is cut from the source (atrim), tempo-shifted with
    atempo (pitch preserved) and concatenated into ``[aout]``.  Returns '' when
    no usable segment exists.
    """
    tab = remap_table(keys, duration, ease)
    xs, ys = _remap_knots(tab, duration, segments)
    parts: List[str] = []
    labels: List[str] = []
    idx = 0
    for i in range(len(xs) - 1):
        x0, x1 = xs[i], xs[i + 1]
        y0, y1 = ys[i], ys[i + 1]
        dy = y1 - y0
        dx = x1 - x0
        if dy <= 1e-6 or dx <= 1e-7:
            continue
        speed = dx / dy
        chain = "atrim=start=%s:end=%s,asetpts=PTS-STARTPTS,%s" % (
            _fmt(x0), _fmt(x1), ",".join(atempo_chain(speed)))
        parts.append("[0:a]%s[a%d]" % (chain, idx))
        labels.append("[a%d]" % idx)
        idx += 1
    if not idx:
        return ""
    tail = "concat=n=%d:v=0:a=1,apad,atrim=0:%s,asetpts=PTS-STARTPTS[aout]" % (
        idx, _fmt(tab["out_duration"]))
    parts.append("".join(labels) + tail)
    return ";".join(parts)


def _ffmpeg_command(video: Any, vf: str, mp4_path: str,
                    audio_chain: Optional[str] = None) -> List[str]:
    """ffmpeg command line: video setpts/fps (+ optional retimed audio); ``-an`` otherwise."""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video)]
    if audio_chain:
        cmd += [
            "-filter_complex", "[0:v]%s[vout];%s" % (vf, audio_chain),
            "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
        ]
    else:
        cmd += [
            "-vf", vf, "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        ]
    cmd += ["-movflags", "+faststart", str(mp4_path)]
    return cmd


def _audio_plan(include_audio: bool, has_audio: bool, chain: Optional[str]) -> Dict[str, Any]:
    """Human note + structured flags describing how the bake handles audio."""
    if not has_audio:
        return {
            "audio_kept": False, "audio_mode": "none",
            "audio_note": "Video-only bake: source clip has no audio stream.",
        }
    if not include_audio:
        return {
            "audio_kept": False, "audio_mode": "muted",
            "audio_note": "Audio muted by request (video-only bake).",
        }
    if chain:
        return {
            "audio_kept": True, "audio_mode": "retimed",
            "audio_note": "Audio kept: source audio is retimed piecewise with atempo to match the ramp (pitch preserved).",
        }
    return {
        "audio_kept": False, "audio_mode": "none",
        "audio_note": "Video-only bake: audio retime chain unavailable.",
    }


def build_vf(expr: str, fps: float, smooth: bool = False, ratio: Any = None,
             width: Any = 0, height: Any = 0) -> str:
    """Build the -vf chain: optional 9:16 centre-crop + setpts + fps or optical flow."""
    parts: List[str] = []
    rf = ratio_filter(ratio, width, height)
    if rf:
        parts.append(rf)
    parts.append("setpts='%s'" % expr)
    if smooth:
        # Optical-flow interpolation smooths duplicated frames in slow-mo; slower to render.
        parts.append("minterpolate=fps=%s:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1" % _fmt(fps))
    else:
        parts.append("fps=%s" % _fmt(fps))
    return ",".join(parts)


def _probe(path: Path) -> Dict[str, Any]:
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        raise FileNotFoundError("Video not found: %s" % p)
    ck = str(p.resolve())
    hit = _PROBE_CACHE.get(ck)
    if hit and abs(hit[0] - st.st_mtime) < 1e-6 and hit[1] == st.st_size:
        return dict(hit[2])
    out = proc.run_text([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate:format=duration",
        "-of", "json", str(p),
    ], timeout=40)
    try:
        data = json.loads(out[out.find("{"):]) if "{" in out else {}
    except ValueError:
        data = {}
    streams = data.get("streams") or []
    if not streams:
        raise ValueError("No video stream in %s" % p.name)
    s = streams[0]
    fps = 0.0
    for key in ("avg_frame_rate", "r_frame_rate"):
        raw = str(s.get(key) or "")
        if "/" in raw:
            a, b = raw.split("/", 1)
            try:
                if float(b) > 0 and float(a) > 0:
                    fps = float(a) / float(b)
                    break
            except ValueError:
                pass
    try:
        dur = float((data.get("format") or {}).get("duration") or 0.0)
    except (TypeError, ValueError):
        dur = 0.0
    has_audio = False
    try:
        aout = proc.run_text([
            "ffprobe", "-v", "error", "-select_streams", "a:0",
            "-show_entries", "stream=codec_name", "-of", "json", str(p),
        ], timeout=30)
        adata = json.loads(aout[aout.find("{"):]) if "{" in aout else {}
        has_audio = bool(adata.get("streams"))
    except Exception:
        has_audio = False
    info = {
        "width": int(s.get("width") or 0), "height": int(s.get("height") or 0),
        "fps": round(fps or 30.0, 3), "duration": round(dur, 3), "name": p.name,
        "has_audio": has_audio,
    }
    _PROBE_CACHE[ck] = (st.st_mtime, st.st_size, dict(info))
    return info


def probe_media(path: Any) -> Dict[str, Any]:
    return _probe(Path(str(path)))


def ramps_dir(cfg: Optional[Dict[str, Any]] = None) -> Path:
    cfg = cfg or cfgmod.load_config()
    d = cfgmod.state_subdir(cfg, "ramps")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _sha(payload: Any, n: int = 8) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str, ensure_ascii=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:n]


def _stem(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", str(name)).strip("_")
    return (s or "clip")[:40]


def output_paths(cfg: Dict[str, Any], video: Any, preset_id: str, kf: int, duration: float,
                 fps: float, smooth: bool, keys: Any = None, ratio: Any = None,
                 include_audio: bool = True) -> Dict[str, str]:
    """Deterministic output names (no files written). 9:16 reels get a `_reels` suffix.

    Muted bakes (``include_audio=False``) get their own hash tag so they never
    overwrite the audio-kept render; 16:9 + audio-kept keeps the original tag.
    """
    vp = Path(str(video))
    try:
        st = vp.stat()
        sig = [str(vp.resolve()), st.st_size, round(st.st_mtime, 3)]
    except OSError:
        sig = [str(vp)]
    use_keys = clean_keys(keys) if keys else None
    r = norm_ratio(ratio)
    # 16:9 keeps the original tag so earlier baked clips stay recognised.
    tag_payload: List[Any] = [sig, preset_id, norm_kf(kf), round(float(duration), 2), round(float(fps), 2),
                              bool(smooth), use_keys]
    if r != DEFAULT_RATIO:
        tag_payload.append(r)
    if not include_audio:
        tag_payload.append("muted")
    tag = _sha(tag_payload)
    base = "%s_%s_%dkf%s_%s" % (_stem(vp.stem), _stem(preset_id).lower(), norm_kf(kf),
                                 "_reels" if r == "9:16" else "", tag)
    d = ramps_dir(cfg)
    names = {
        "mp4": base + ".mp4", "json": base + ".json", "edl": base + ".edl",
        "mp4_path": str(d / (base + ".mp4")),
        "json_path": str(d / (base + ".json")),
        "edl_path": str(d / (base + ".edl")),
    }
    return names


def _edl_for(name: str, out_duration: float, fps: float, title: str) -> str:
    return formats.build_edl([{
        "src_in": 0.0, "src_out": out_duration, "rec_in": 0.0, "rec_out": out_duration,
        "clip_name": name,
    }], title, fps)


def _build_plan(cfg: Dict[str, Any], video: Any, preset_id: str, kf: int, duration: float,
                fps: float, smooth: bool, keys: Any, ease: Optional[str], baked: Optional[str],
                ratio: Any = None, include_audio: bool = True) -> Dict[str, Any]:
    info = probe_media(video)
    if not duration or float(duration) <= 0:
        duration = info["duration"] or 10.0
    elif info["duration"] and float(duration) > info["duration"]:
        duration = info["duration"]
    if not fps or float(fps) <= 0:
        fps = info["fps"] or 30.0
    r = norm_ratio(ratio)
    an = analyze(preset_id, kf, duration, fps, custom_keys=keys, ease=ease, smooth=smooth,
                 ratio=r, src_width=info["width"], src_height=info["height"])
    has_audio = bool(info.get("has_audio"))
    chain = audio_filter_chain(an["keys"], duration, an["ease"]) if (include_audio and has_audio) else None
    am = _audio_plan(include_audio, has_audio, chain)
    names = output_paths(cfg, video, an["preset"]["id"], an["kf"], duration, fps, smooth,
                         keys=keys if keys else None, ratio=r, include_audio=include_audio)
    cmd = _ffmpeg_command(video, an["vf"], names["mp4_path"], chain if am["audio_kept"] else None)
    plan = {
        "version": 1,
        "tool": "resolve-kit Edit Machine",
        "preset": an["preset"], "kf": an["kf"], "keys": an["keys"], "ease": an["ease"],
        "smooth": bool(smooth), "duration": an["duration"], "fps": an["fps"],
        "ratio": r, "out_width": an["out_width"], "out_height": an["out_height"],
        "avg_speed": an["avg_speed"], "out_duration": an["out_duration"],
        "min_speed": an["min_speed"], "max_speed": an["max_speed"],
        "keyframes": an["keyframes"], "markers": an["markers"],
        "source": {"path": str(Path(str(video))), "name": Path(str(video)).name,
                   "width": info["width"], "height": info["height"], "has_audio": has_audio},
        "files": {
            "mp4": names["mp4"], "json": names["json"], "edl": names["edl"],
            "mp4_path": names["mp4_path"], "json_path": names["json_path"],
            "edl_path": names["edl_path"],
        },
        "baked": bool(baked), "baked_path": baked if baked else None,
        "has_audio": has_audio,
        "audio_kept": bool(am["audio_kept"]),
        "audio_mode": am["audio_mode"],
        "audio": am["audio_note"],
        "audio_chain": chain if am["audio_kept"] else None,
        "vf": an["vf"],
        "ffmpeg_command": cmd,
        "ffmpeg_expr": an["ffmpeg_expr"],
        "resolve_note": "Run Workspace > Scripts > kit_13 Speed ramp in Resolve to add ramp markers and try native retime.",
    }
    return plan


def analyze_request(video: Any, preset_id: Optional[str] = None, kf: int = 3,
                    duration: float = 0.0, fps: float = 0.0, smooth: bool = False,
                    keys: Any = None, ease: Optional[str] = None, ratio: Any = None,
                    include_audio: bool = True,
                    cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Probe + analyze + return expected output names + ffmpeg command (nothing written)."""
    cfg = cfg or cfgmod.load_config()
    if not str(video or "").strip():
        raise ValueError("Choose a source clip first.")
    vp = Path(str(video))
    if not vp.is_file():
        raise FileNotFoundError("Video not found: %s" % vp)
    info = probe_media(vp)
    dur = float(duration) if duration and float(duration) > 0 else (info["duration"] or 10.0)
    if info["duration"] and dur > info["duration"]:
        dur = info["duration"]
    fps_v = float(fps) if fps and float(fps) > 0 else (info["fps"] or 30.0)
    r = norm_ratio(ratio)
    an = analyze(preset_id, kf, dur, fps_v, custom_keys=keys, ease=ease, smooth=smooth,
                 ratio=r, src_width=info["width"], src_height=info["height"])
    has_audio = bool(info.get("has_audio"))
    chain = audio_filter_chain(an["keys"], dur, an["ease"]) if (include_audio and has_audio) else None
    am = _audio_plan(include_audio, has_audio, chain)
    names = output_paths(cfg, vp, an["preset"]["id"], an["kf"], dur, fps_v, smooth,
                         keys=keys if keys else None, ratio=r, include_audio=include_audio)
    an["source"] = info
    an["output"] = {
        "mp4": names["mp4"], "json": names["json"], "edl": names["edl"],
        "url": "/api/ramps/media/" + names["mp4"],
        "exists": Path(names["mp4_path"]).is_file(),
    }
    an["has_audio"] = has_audio
    an["audio_kept"] = bool(am["audio_kept"])
    an["audio_mode"] = am["audio_mode"]
    an["audio_note"] = am["audio_note"]
    an["audio_chain"] = chain if am["audio_kept"] else None
    an["command"] = _ffmpeg_command(vp, an["vf"], names["mp4_path"], chain if am["audio_kept"] else None)
    return an


def _write_plan_files(cfg: Dict[str, Any], plan: Dict[str, Any], title: str) -> Dict[str, Any]:
    d = ramps_dir(cfg)
    jp = Path(plan["files"]["json_path"])
    ep = Path(plan["files"]["edl_path"])
    jp.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    edl_text = _edl_for(plan["files"]["mp4"], float(plan["out_duration"]), float(plan["fps"]), title)
    formats.write_edl(edl_text, ep)
    latest = d / "latest.json"
    latest.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    return {"json_path": str(jp), "edl_path": str(ep), "latest_path": str(latest)}


def save_plan(video: Any, preset_id: Optional[str] = None, kf: int = 3, duration: float = 0.0,
              fps: float = 0.0, smooth: bool = False, keys: Any = None, ease: Optional[str] = None,
              ratio: Any = None, include_audio: bool = True, cfg: Optional[Dict[str, Any]] = None,
              title: Optional[str] = None) -> Dict[str, Any]:
    """Write plan JSON + EDL for kit_13 without baking video."""
    cfg = cfg or cfgmod.load_config()
    if not str(video or "").strip():
        raise ValueError("Choose a source clip first.")
    vp = Path(str(video))
    if not vp.is_file():
        raise FileNotFoundError("Video not found: %s" % vp)
    plan = _build_plan(cfg, vp, preset_id, kf, duration, fps, smooth, keys, ease, baked=None,
                       ratio=ratio, include_audio=include_audio)
    ttl = title or ("%s - %s" % (vp.stem, plan["preset"]["name"]))
    files = _write_plan_files(cfg, plan, ttl)
    plan["written"] = files
    return {"plan": plan, "files": files}


def bake_ramp(video: Any, preset_id: Optional[str] = None, kf: int = 3, duration: float = 0.0,
              fps: float = 0.0, smooth: bool = False, keys: Any = None, ease: Optional[str] = None,
              ratio: Any = None, include_audio: bool = True, cfg: Optional[Dict[str, Any]] = None,
              title: Optional[str] = None, progress=print, crf: int = 20) -> Dict[str, Any]:
    """Bake the ramped clip with ffmpeg + write plan JSON + EDL.

    Audio is kept and retimed to match the ramp when the source has sound and
    ``include_audio`` is True; otherwise (or if the audio retime fails) the MP4
    is a video-only bake with a note in the plan/console.
    """
    cfg = cfg or cfgmod.load_config()
    if not str(video or "").strip():
        raise ValueError("Choose a source clip first.")
    vp = Path(str(video))
    if not vp.is_file():
        raise FileNotFoundError("Video not found: %s" % vp)
    d = ramps_dir(cfg)
    names = None
    plan = _build_plan(cfg, vp, preset_id, kf, duration, fps, smooth, keys, ease, baked=None,
                       ratio=ratio, include_audio=include_audio)
    names = plan["files"]
    mp4 = Path(names["mp4_path"])
    ttl = title or ("%s - %s" % (vp.stem, plan["preset"]["name"]))
    # write the plan first so Resolve / the UI can see it even if ffmpeg fails
    plan["baked"] = True
    plan["baked_path"] = str(mp4)
    _write_plan_files(cfg, plan, ttl)
    if progress:
        progress("[kit] Speed ramp '%s' · %d KF · %.2fs -> %.2fs (avg %.2fx) · %.0f fps%s%s · %s" % (
            plan["preset"]["name"], plan["kf"], plan["duration"], plan["out_duration"],
            plan["avg_speed"], plan["fps"], " · optical flow" if smooth else "",
            " · 9:16 reels" if plan.get("ratio") == "9:16" else "",
            "audio kept" if plan.get("audio_kept") else "video-only"))
        progress("[kit] Baking %s ..." % vp.name)
    cmd = list(plan["ffmpeg_command"])
    cmd[cmd.index("-crf") + 1] = str(int(crf))
    try:
        proc.run(cmd, timeout=1800)
    except Exception as exc:
        detail = ""
        try:
            detail = (getattr(exc, "stderr", "") or "")[-600:]
        except Exception:
            detail = ""
        if not plan.get("audio_kept"):
            raise RuntimeError("ffmpeg ramp bake failed: %s %s" % (exc, detail.strip()))
        # Audio retime failed: retry as a plain video-only bake so the user still gets a clip.
        if progress:
            progress("[kit] Audio retime failed - retrying as a video-only bake ...")
        fb = _ffmpeg_command(vp, plan.get("vf") or "", str(mp4), None)
        fb[fb.index("-crf") + 1] = str(int(crf))
        try:
            proc.run(fb, timeout=1800)
        except Exception as exc2:
            detail2 = ""
            try:
                detail2 = (getattr(exc2, "stderr", "") or "")[-600:]
            except Exception:
                detail2 = ""
            raise RuntimeError("ffmpeg ramp bake failed: %s %s" % (exc2, detail2.strip()))
        plan["audio_kept"] = False
        plan["audio_mode"] = "muted_fallback"
        plan["audio"] = "Audio retime failed during bake - this file is video-only (see console)."
        plan["audio_chain"] = None
        plan["ffmpeg_command"] = fb
        plan["audio_fallback_reason"] = (str(exc) + " " + detail)[:300].strip()
        Path(names["json_path"]).write_text(json.dumps(plan, indent=2), encoding="utf-8")
        (d / "latest.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    if not mp4.is_file() or mp4.stat().st_size < 800:
        raise RuntimeError("ffmpeg did not produce a ramped clip")
    try:
        got = probe_media(mp4)
        plan["result"] = got
        Path(names["json_path"]).write_text(json.dumps(plan, indent=2), encoding="utf-8")
        (d / "latest.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    except Exception:
        pass
    if progress:
        mode = "audio kept, retimed with the ramp" if plan.get("audio_kept") else "video-only baked ramp"
        progress("[kit] Rendered file: %s (%s)" % (mp4, mode))
        progress("[kit] Plan + EDL written. In Resolve run Workspace > Scripts > kit_13 Speed ramp.")
    return {
        "plan": plan,
        "mp4": str(mp4), "json": names["json_path"], "edl": names["edl_path"],
        "url": "/api/ramps/media/" + names["mp4"],
        "latest": str(d / "latest.json"),
    }


# --------------------------------------------------------------------------
# Beat / cut anchors + keyframe snapping (Edit Machine extras)
# --------------------------------------------------------------------------
_ANCHOR_CACHE: Dict[str, Dict[str, Any]] = {}


def _anchor_short(exc: Exception) -> str:
    lines = str(exc).splitlines() or [""]
    return lines[0][:140]


def anchors_for(video: Any, cfg: Optional[Dict[str, Any]] = None, duration: float = 0.0,
                fps: float = 0.0, include_beats: bool = True,
                include_cuts: bool = True) -> Dict[str, Any]:
    """Detect beat (optional librosa) and cut (ffmpeg scene) anchors for a clip.

    Times are source seconds inside ``duration`` (clamped to the clip).  A
    silent clip skips beat detection with a note; detector failures never
    raise.  Results are cached per path/size/mtime/duration.
    """
    cfg = cfg or cfgmod.load_config()
    if not str(video or "").strip():
        raise ValueError("Choose a source clip first.")
    vp = Path(str(video))
    if not vp.is_file():
        raise FileNotFoundError("Video not found: %s" % vp)
    info = probe_media(vp)
    full_dur = float(info.get("duration") or 0.0)
    dur = float(duration) if duration and float(duration) > 0 else full_dur
    if full_dur and dur > full_dur:
        dur = full_dur
    dur = max(0.2, dur or 0.2)
    full = (not full_dur) or dur >= full_dur - 0.05
    try:
        st = vp.stat()
        ck = "%s|%s|%s" % (str(vp.resolve()), st.st_size, round(st.st_mtime, 3))
    except OSError:
        ck = str(vp)
    entry = _ANCHOR_CACHE.get(ck)
    if entry is None:
        entry = {"beats": None, "beats_note": "", "cuts": [], "cuts_to": 0.0,
                 "cuts_note": "", "has_audio": bool(info.get("has_audio")), "fps": info["fps"],
                 "source": {"path": str(vp), "name": vp.name}}
        _ANCHOR_CACHE[ck] = entry
    notes: List[str] = []
    has_audio = bool(info.get("has_audio"))
    if include_beats:
        if entry["beats"] is None:
            beats_raw: List[float] = []
            if not has_audio:
                entry["beats_note"] = "Source clip has no audio stream - beat anchors unavailable."
            else:
                try:
                    from . import audio_fx
                    raw_beats = audio_fx.beat_times(vp, cfg=cfg)
                    for b in raw_beats or []:
                        try:
                            t = round(float(b), 3)
                        except (TypeError, ValueError):
                            continue
                        if t > 0.0:
                            beats_raw.append(t)
                    beats_raw = sorted(set(beats_raw))
                    if not beats_raw:
                        entry["beats_note"] = "No beats detected (optional librosa may be missing - cut anchors still work)."
                except Exception as exc:
                    entry["beats_note"] = "Beat detection unavailable (%s)." % _anchor_short(exc)
            entry["beats"] = beats_raw
        if entry["beats_note"]:
            notes.append(entry["beats_note"])
    if include_cuts:
        if entry["cuts_to"] + 1e-6 < dur:
            try:
                from . import scenes
                raw_cuts = scenes.detect_scenes(vp, threshold=0.35, min_interval=0.8,
                                                limit=0.0 if full else dur)
                entry["cuts"] = sorted({round(float(t), 3) for t in raw_cuts or [] if float(t) > 0.05})
                entry["cuts_to"] = float("inf") if full else dur
                entry["cuts_note"] = ""
            except Exception as exc:
                entry["cuts_note"] = "Cut detection unavailable (%s)." % _anchor_short(exc)
                entry["cuts_to"] = dur
        if entry["cuts_note"]:
            notes.append(entry["cuts_note"])
    beats: List[float] = []
    if include_beats and entry["beats"]:
        beats = [t for t in entry["beats"] if 0.0 < t < dur - 1e-3]
    cuts: List[float] = []
    if include_cuts and entry["cuts"]:
        cuts = [t for t in entry["cuts"] if 0.05 < t < dur - 0.05]
    anchors: List[float] = []
    for t in sorted(beats + cuts):
        if anchors and t - anchors[-1] <= 0.04:
            continue
        anchors.append(t)
    return {
        "beats": beats, "cuts": cuts, "anchors": anchors, "count": len(anchors),
        "mode": "all", "duration": round(dur, 3), "fps": info["fps"],
        "has_audio": has_audio, "tol": SNAP_TOL,
        "source": dict(entry["source"]),
        "notes": notes,
    }


def output_fraction_for_source(keys: Sequence[Dict[str, float]], src_frac: float,
                               ease: str = "smooth") -> float:
    """Normalized output time (0..1) at which the ramp plays source fraction ``src_frac``."""
    ks = clean_keys(keys)
    tab = remap_table(ks, 1.0, ease)
    q, us = tab["q"], tab["u"]
    s = max(0.0, min(1.0, float(src_frac)))
    if s <= 0.0:
        return 0.0
    if s >= 1.0:
        return 1.0
    for i in range(len(us) - 1):
        if q[i] <= s <= q[i + 1]:
            span = q[i + 1] - q[i]
            f = (s - q[i]) / span if span > 1e-12 else 0.0
            return float(us[i] + (us[i + 1] - us[i]) * f)
    return 1.0


def _anchor_times(anchors: Any) -> List[float]:
    out: List[float] = []
    if isinstance(anchors, dict):
        anchors = anchors.get("anchors") or anchors.get("beats") or anchors.get("cuts") or []
    for a in anchors or []:
        try:
            if isinstance(a, dict):
                a = a.get("t", a.get("time", a.get("sec", 0.0)))
            t = float(a)
        except (TypeError, ValueError):
            continue
        if math.isfinite(t) and t >= 0:
            out.append(t)
    return sorted(set(out))


def snap_keys_to_anchors(keys: Any, anchors: Any, duration: float, ease: str = "smooth",
                         tol: Optional[float] = None, min_gap: float = 0.08) -> Dict[str, Any]:
    """Move interior ramp keyframes so they land on nearby beat/cut anchors.

    Anchors are source seconds.  The current curve maps every anchor into
    output seconds; ``beatsync.snap_keyframes`` then moves interior keyframes
    within ``tol`` output seconds (default 0.18 s).  First/last keyframes stay
    on the clip edges.  Returns ``{"keys", "snapped", "moved", "tol", "anchors_used"}``.
    """
    from . import beatsync
    ks = clean_keys(keys)
    dur = max(0.2, float(duration or 1.0))
    ease = "linear" if str(ease).lower() == "linear" else "smooth"
    tol_v = SNAP_TOL if tol is None else max(0.01, min(2.0, float(tol)))
    tab = remap_table(ks, dur, ease)
    out_d = float(tab["out_duration"])
    grid: List[float] = []
    for a in _anchor_times(anchors):
        if a <= 0.0 or a >= dur:
            continue
        grid.append(round(output_fraction_for_source(ks, a / dur, ease) * out_d, 4))
    grid = beatsync.clean_beats(sorted(grid))
    result: Dict[str, Any] = {"keys": ks, "snapped": 0, "moved": [], "tol": round(tol_v, 3),
                              "anchors_used": len(grid)}
    if not grid or len(ks) < 3:
        return result
    gap_sec = max(0.08, float(min_gap), 0.012 * out_d)
    kfs = [{"t": float(k["t"]) * out_d, "v": float(k["v"])} for k in ks]
    snapped_kfs = beatsync.snap_keyframes(kfs, grid, tol=tol_v, duration=out_d, min_gap=gap_sec)
    moved = []
    new_keys: List[Dict[str, float]] = []
    for i, sk in enumerate(snapped_kfs):
        if i == 0:
            nt = 0.0
        elif i == len(snapped_kfs) - 1:
            nt = 1.0
        else:
            nt = max(0.0, min(1.0, float(sk["t"]) / out_d))
        if abs(nt - ks[i]["t"]) > 1e-6:
            moved.append({"index": i, "from": round(ks[i]["t"], 3), "to": round(nt, 3),
                          "from_out_sec": round(ks[i]["t"] * out_d, 3),
                          "to_out_sec": round(nt * out_d, 3)})
        new_keys.append({"t": round(nt, 4), "v": float(ks[i]["v"])})
    try:
        clean = clean_keys(new_keys)
    except ValueError:
        clean = ks
    result["keys"] = clean
    result["snapped"] = len(moved)
    result["moved"] = moved
    return result


def anchors_payload(video: Any, cfg: Optional[Dict[str, Any]] = None, duration: float = 0.0,
                    fps: float = 0.0, keys: Any = None, preset_id: Optional[str] = None,
                    kf: int = 3, ease: Optional[str] = None, tol: Optional[float] = None,
                    mode: str = "all") -> Dict[str, Any]:
    """Anchors + a keyframe-snap proposal for the current curve (server endpoint helper)."""
    mode = str(mode or "all").lower()
    if mode not in ANCHOR_MODES:
        mode = "all"
    cfg = cfg or cfgmod.load_config()
    payload = anchors_for(video, cfg=cfg, duration=duration,
                          include_beats=(mode in ("all", "beats")),
                          include_cuts=(mode in ("all", "cuts")))
    payload["mode"] = mode
    if mode == "beats":
        payload["anchors"] = list(payload["beats"])
        payload["count"] = len(payload["anchors"])
    elif mode == "cuts":
        payload["anchors"] = list(payload["cuts"])
        payload["count"] = len(payload["anchors"])
    if tol is not None:
        try:
            payload["tol"] = round(max(0.01, min(2.0, float(tol))), 3)
        except (TypeError, ValueError):
            pass
    try:
        pid = str(preset_id or DEFAULT_PRESET)
        cur = clean_keys(keys) if keys else keys_for(pid, kf)
        p = PRESET_BY_ID.get(pid) or {"ease": "smooth"}
        ez = "linear" if str(ease or p.get("ease") or "smooth").lower() == "linear" else "smooth"
        payload["snap"] = snap_keys_to_anchors(cur, payload["anchors"], payload["duration"],
                                               ease=ez, tol=payload.get("tol"))
    except Exception as exc:
        payload["snap"] = {"keys": None, "snapped": 0, "moved": [], "error": _anchor_short(exc)}
    return payload


# --------------------------------------------------------------------------
# Latest plan + Resolve application (kit_13)
# --------------------------------------------------------------------------

def latest_plan(cfg: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    cfg = cfg or cfgmod.load_config()
    p = ramps_dir(cfg) / "latest.json"
    if not p.is_file():
        return None
    try:
        plan = json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception:
        return None
    if not isinstance(plan, dict) or not plan.get("markers"):
        return None
    plan.setdefault("ratio", DEFAULT_RATIO)
    files = plan.get("files") or {}
    if files.get("mp4"):
        files["mp4_exists"] = Path(str(files.get("mp4_path") or "")).is_file()
        files["url"] = "/api/ramps/media/" + str(files["mp4"])
    plan["latest_path"] = str(p)
    return plan


def _pick_clip(timeline) -> Any:
    """Selected clip first, otherwise the first clip on V1."""
    try:
        sel = timeline.GetSelectedClips()
        if sel:
            return sel[0]
    except Exception:
        pass
    try:
        clips = timeline.GetItemListInTrack("video", 1) or []
        if clips:
            return clips[0]
    except Exception:
        pass
    return None


def apply_plan_to_timeline(timeline, project, plan: Dict[str, Any], resolve=None) -> Dict[str, Any]:
    """Best-effort Resolve retime + Orange ramp markers.  Never raises.

    The free build may not expose a speed setter on TimelineItem; in that case
    we still drop keyframe markers and point at the baked clip + EDL.
    """
    out: Dict[str, Any] = {"ok": False, "retimed": False, "method": None, "markers": 0,
                           "notes": [], "clip": None}
    avg = float(plan.get("avg_speed") or 1.0)
    item = _pick_clip(timeline)
    if item is not None:
        try:
            out["clip"] = str(item.GetName())
        except Exception:
            out["clip"] = "clip"
        # Probe the optional native retime hooks; all are optional on free Resolve.
        attempts = (
            ("SetSpeed", lambda fn: fn(avg)),
            ("SetProperty", lambda fn: fn("Speed", avg)),
            ("SetTimeRemapSpeed", lambda fn: fn(avg)),
        )
        for name, call in attempts:
            fn = getattr(item, name, None)
            if not callable(fn):
                continue
            try:
                res = call(fn)
                if res is False:
                    out["notes"].append("%s returned False" % name)
                    continue
                out["retimed"] = True
                out["method"] = name
                break
            except Exception as exc:
                out["notes"].append("%s unavailable: %s" % (name, exc))
        if not out["retimed"]:
            out["notes"].append("No native speed setter on this Resolve build — use the baked clip or set Time Remap manually.")
    else:
        out["notes"].append("No video clip found on V1 / nothing selected.")
    # Markers are always safe and useful: drop them at each keyframe time.
    try:
        fps = float(plan.get("fps") or 30.0)
        tl_start = int(timeline.GetStartFrame() or 0)
    except Exception:
        fps, tl_start = 30.0, 0
    added = 0
    for mk in plan.get("markers") or []:
        frame = tl_start + int(round(float(mk.get("out_sec") or 0.0) * fps))
        try:
            if timeline.AddMarker(frame, "Orange", str(mk.get("name") or "RAMP"),
                                  str(mk.get("note") or ""), 1):
                added += 1
        except Exception as exc:
            out["notes"].append("AddMarker failed: %s" % exc)
            break
    out["markers"] = added
    out["ok"] = bool(added or out["retimed"])
    return out
