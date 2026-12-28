"""Reel Recipe - colour breakdown: per-shot stats, palette, closest built-in Look.

Colour analysis works on the frames already grabbed by ``recipe_video`` (no
extra decode). The closest-Look guess compares what each bundled Look does to
the reel's own pixels against the look the reel already has, so the suggestion
is grounded in the actual grade instead of a fixed table.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import color as color_mod
from . import recipe_media as rm


def _stats_from_pixels(rgb: "Any") -> Dict[str, float]:
    """rgb: float32 (N, 3) in 0..1. Same signature fields as frame_color_stats."""
    import numpy as np
    if rgb is None or len(rgb) == 0:
        return {}
    r, g, b = rgb[:, 0], rgb[:, 1], rgb[:, 2]
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    sat = np.where(mx > 1e-5, (mx - mn) / np.maximum(mx, 1e-5), 0.0)
    p5, p95 = np.percentile(luma, [5, 95])
    lo = luma < 0.33
    hi = luma > 0.67
    lo_warm = float(np.mean(r[lo] - b[lo])) if lo.any() else 0.0
    hi_warm = float(np.mean(r[hi] - b[hi])) if hi.any() else 0.0
    return {
        "brightness": round(float(luma.mean()), 4),
        "saturation": round(float(sat.mean()), 4),
        "contrast": round(float(luma.std()), 4),
        "warmth": round(float(np.mean(r - b)), 4),
        "black_lift": round(float(p5), 4),
        "white_point": round(float(p95), 4),
        "shadow_tint": round(lo_warm, 4),
        "highlight_tint": round(hi_warm, 4),
        "split_tone": round(hi_warm - lo_warm, 4),
    }


def _sample_rgb(frame_bgr, max_px: int = 4000) -> "Any":
    """Return a float32 (N,3) RGB sample from a BGR frame."""
    import cv2
    import numpy as np
    if frame_bgr is None or getattr(frame_bgr, "size", 0) == 0:
        return None
    small = cv2.resize(frame_bgr, (80, 80), interpolation=cv2.INTER_AREA)
    rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB).reshape(-1, 3).astype(np.float32) / 255.0
    if len(rgb) > max_px:
        idx = np.linspace(0, len(rgb) - 1, max_px).astype(np.int32)
        rgb = rgb[idx]
    return rgb


# How each Look is described in plain words for the guide.
_LOOK_NOTES = {
    "clean_contrast": "a gentle contrast S-curve and a touch more saturation",
    "teal_orange": "cool teal shadows against warm orange highlights",
    "warm_film": "golden highlights, soft contrast and a warm cast",
    "cool_matinee": "muted colour, lifted blacks and a cool blue-grey tint",
    "golden_hour": "sunlit amber midtones with glowing golden highlights",
    "faded_film": "milky lifted blacks, lower contrast and slightly muted colour",
    "mono_contrast": "black-and-white with a punchy S-curve",
    "vivid_pop": "extra saturation and contrast for social-first footage",
}

# Relative importance of each stat when comparing signatures.
_WEIGHTS = {
    "brightness": 1.0, "saturation": 1.3, "contrast": 1.6, "warmth": 1.4,
    "black_lift": 1.2, "white_point": 0.9, "shadow_tint": 1.1, "highlight_tint": 1.3,
    "split_tone": 0.7,
}


def _distance(a: Dict[str, float], b: Dict[str, float]) -> float:
    total = 0.0
    for k, w in _WEIGHTS.items():
        total += w * abs(float(a.get(k, 0.0)) - float(b.get(k, 0.0)))
    return total


def _grade_pixels(px_rgb: "Any", look_id: str) -> "Any":
    """Apply a built-in Look to an (N,3) 0..1 pixel array (quantised for speed)."""
    import numpy as np
    q = np.round(px_rgb * 31.0).astype(np.int32)  # 5 bits per channel -> <=32768 unique colours
    keys = q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2]
    uniq, inv = np.unique(keys, return_inverse=True)
    graded = np.empty((len(uniq), 3), dtype=np.float32)
    for i, key in enumerate(uniq):
        r = (int(key) // 1024) / 31.0
        g = ((int(key) // 32) % 32) / 31.0
        b = (int(key) % 32) / 31.0
        rr, gg, bb = color_mod._grade_look(look_id, r, g, b)
        graded[i] = (rr, gg, bb)
    return graded[inv]


def _plain_summary(stats: Dict[str, float]) -> str:
    parts: List[str] = []
    bright = float(stats.get("brightness", 0.5))
    if bright < 0.30:
        parts.append("low-key and fairly dark")
    elif bright > 0.60:
        parts.append("bright and airy")
    else:
        parts.append("medium-bright")
    sat = float(stats.get("saturation", 0.3))
    if sat < 0.10:
        parts.append("nearly monochrome")
    elif sat < 0.26:
        parts.append("muted colour")
    elif sat > 0.46:
        parts.append("vivid, saturated colour")
    else:
        parts.append("natural colour")
    con = float(stats.get("contrast", 0.2))
    if con < 0.15:
        parts.append("soft contrast")
    elif con > 0.24:
        parts.append("punchy contrast")
    warm = float(stats.get("warmth", 0.0))
    if warm > 0.06:
        parts.append("a warm, golden cast")
    elif warm < -0.06:
        parts.append("a cool, blue cast")
    else:
        parts.append("a neutral white balance")
    lift = float(stats.get("black_lift", 0.0))
    if lift > 0.085:
        parts.append("lifted (milky) blacks")
    elif lift < 0.02:
        parts.append("deep blacks")
    split = float(stats.get("split_tone", 0.0))
    if split > 0.07:
        parts.append("warm highlights over cooler shadows")
    elif split < -0.07:
        parts.append("cooler highlights over warmer shadows")
    return ", ".join(parts)


def analyze(frames_by_shot: Sequence[Tuple[int, Any]], duration: float) -> Dict[str, Any]:
    """frames_by_shot: [(shot_index, bgr_frame_at_mid_shot), ...] (1-3 frames per shot)."""
    import numpy as np
    out: Dict[str, Any] = {
        "summary": "", "stats": {}, "palette": [], "look_id": None, "look_name": "",
        "look_note": "", "match_pct": 0, "confidence": "low", "alternatives": [],
        "adjustments": [], "shots": [], "ok": False, "note": "",
    }
    per_shot: Dict[int, List[Tuple[Any, Any]]] = {}
    all_px: List[Any] = []
    all_bgr: List[Any] = []
    for idx, frame in frames_by_shot or []:
        if frame is None:
            continue
        px = _sample_rgb(frame)
        if px is None:
            continue
        per_shot.setdefault(int(idx), []).append((frame, px))
        all_px.append(px)
        all_bgr.append(frame)
    if not all_px:
        out["note"] = "No frames could be sampled for colour analysis."
        return out
    px_all = np.concatenate(all_px, axis=0)
    stats = _stats_from_pixels(px_all)
    out["stats"] = stats
    out["ok"] = True
    out["summary"] = _plain_summary(stats)
    # Palette: K-means over sampled pixels from a few frames.
    picks = all_bgr[:: max(1, len(all_bgr) // 4)][:4]
    if picks:
        stacked = []
        for f in picks:
            import cv2
            sm = cv2.resize(f, (120, 120), interpolation=cv2.INTER_AREA).reshape(-1, 3)
            stacked.append(sm)
        pal = rm.kmeans_palette(np.concatenate(stacked, axis=0), k=6)
        out["palette"] = pal[:5]
    # Per-shot colour signature.
    for idx in sorted(per_shot):
        spx = np.concatenate([p for _f, p in per_shot[idx]], axis=0)
        st = _stats_from_pixels(spx)
        out["shots"].append({
            "shot": idx, "brightness": st["brightness"], "saturation": st["saturation"],
            "contrast": st["contrast"], "warmth": st["warmth"], "black_lift": st["black_lift"],
        })
    # Closest Look.
    observed = stats
    sub = px_all
    if len(sub) > 9000:
        idx = np.linspace(0, len(sub) - 1, 9000).astype(np.int32)
        sub = sub[idx]
    scored: List[Tuple[float, Dict[str, Any], Dict[str, float]]] = []
    for look in color_mod.LOOKS:
        try:
            graded = _grade_pixels(sub, look["id"])
            gst = _stats_from_pixels(graded)
            scored.append((_distance(observed, gst), look, gst))
        except Exception:
            continue
    if not scored:
        return out
    scored.sort(key=lambda x: x[0])
    best_d, best_look, best_stats = scored[0]
    second_d = scored[1][0] if len(scored) > 1 else best_d + 0.05
    # Distance scale: ~0.05 is very close, ~0.20 is a fair guess, >0.35 weak.
    match_pct = int(max(34, min(96, round(96 - best_d * 290.0))))
    margin = second_d - best_d
    conf = "high" if (match_pct >= 74 and margin >= 0.025) else ("medium" if match_pct >= 58 else "low")
    out.update({
        "look_id": best_look["id"], "look_name": best_look["name"], "look_tag": best_look.get("tag", ""),
        "look_note": _LOOK_NOTES.get(best_look["id"], best_look.get("desc", "")),
        "match_pct": match_pct, "confidence": conf, "distance": round(best_d, 4),
    })
    alts = []
    for d, look, _st in scored[1:4]:
        alts.append({
            "id": look["id"], "name": look["name"],
            "match_pct": int(max(20, min(90, round(90 - d * 250.0)))),
            "note": _LOOK_NOTES.get(look["id"], look.get("desc", "")),
        })
    out["alternatives"] = alts

    # Plain-language adjustments versus the look the reel already had.
    adj: List[str] = []
    diff = {k: float(observed.get(k, 0.0)) - float(best_stats.get(k, 0.0)) for k in _WEIGHTS}
    if diff["brightness"] > 0.035:
        adj.append("The reel is brighter than this Look gives on its own - raise exposure or add +0.2 lift in Colour.")
    elif diff["brightness"] < -0.035:
        adj.append("The reel is darker than this Look gives on its own - lower exposure slightly or add a soft lift.")
    if diff["white_point"] > 0.045:
        adj.append("Highlights are hotter than the Look expects - the Look will pull them down, so set highlight gain +0.05 to keep the glow.")
    elif diff["white_point"] < -0.045:
        adj.append("Highlights sit lower than the Look expects - nudge highlight gain up a little to avoid a flat top end.")
    if diff["saturation"] > 0.05 and best_look["id"] != "mono_contrast":
        adj.append("Colour is more saturated than the Look produces - drop Colour Saturation by about %.1f in the grade to avoid over-saturation." % (diff["saturation"] * 100.0))
    elif diff["saturation"] < -0.05 and best_look["id"] != "mono_contrast":
        adj.append("Colour is a little flatter than the Look produces - the Look will boost saturation for you.")
    if diff["warmth"] > 0.05:
        adj.append("The reel is warmer than the Look's neutral point - dial Temp slightly cool (-150K) if skin looks too orange.")
    elif diff["warmth"] < -0.05:
        adj.append("The reel is cooler than the Look's neutral point - dial Temp slightly warm (+150K).")
    if diff["contrast"] < -0.03:
        adj.append("Contrast is softer than the Look expects - the Look adds punch, so review shadows after applying.")
    if diff["contrast"] > 0.035:
        adj.append("Contrast is stronger than the Look produces - the Look will slightly soften it.")
    if abs(diff["black_lift"]) > 0.035:
        adj.append("Black level differs from the Look's default - check the shadow detail after applying.")
    out["adjustments"] = adj[:5]
    return out
