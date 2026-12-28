"""Reel Recipe - picture breakdown: shots, transitions, motion, speed-ramp guesses, faces.

One sequential OpenCV pass samples the reel at up to 12 fps (fewer for very long
reels), finding hard cuts / dissolves / fades from frame-difference + colour
histogram spikes, measuring camera + subject motion with dense optical flow
(Farneback), guessing speed ramps from the per-shot motion profile, and spotting
faces (Haar cascade bundled with OpenCV) to tell talking-head shots from b-roll.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from . import recipe_media as rm

SAMPLE_RATE = 12.0
MAX_SAMPLES = 2600


def _haar_face():
    try:
        import cv2
        path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        if not path.is_file():
            return None
        clf = cv2.CascadeClassifier(str(path))
        return None if clf.empty() else clf
    except Exception:
        return None


def _rolling_median(values: Sequence[float], i: int, half: int = 14) -> float:
    lo, hi = max(0, i - half), min(len(values), i + half + 1)
    win = sorted(values[lo:hi])
    if not win:
        return 0.0
    return float(win[len(win) // 2])


def _flow_metrics(prev_gray, gray) -> Optional[Dict[str, float]]:
    import cv2
    import numpy as np
    if prev_gray is None or gray is None or prev_gray.shape != gray.shape:
        return None
    try:
        # OpenCV's Farneback flow needs 8-bit single-channel frames.
        a = np.clip(prev_gray * 255.0, 0, 255).astype(np.uint8)
        b = np.clip(gray * 255.0, 0, 255).astype(np.uint8)
        flow = cv2.calcOpticalFlowFarneback(a, b, None, 0.5, 2, 11, 2, 5, 1.1, 0)
    except Exception:
        return None
    h, w = gray.shape[:2]
    fx = flow[..., 0]
    fy = flow[..., 1]
    mag = np.sqrt(fx * fx + fy * fy)
    scale = 100.0 / float(max(1, w))  # normalise: % of frame width per sample interval
    mean_mag = float(mag.mean()) * scale
    dx = float(np.median(fx)) * scale
    dy = float(np.median(fy)) * scale
    # Zoom: radial component of the flow around the frame centre.
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rx = (xx - (w - 1) / 2.0) / max(1.0, w / 2.0)
    ry = (yy - (h - 1) / 2.0) / max(1.0, w / 2.0)
    rn = np.sqrt(rx * rx + ry * ry) + 1e-3
    radial = float(np.mean((fx * rx + fy * ry) / rn)) * scale
    # Handheld shakiness: how much the flow varies across the frame.
    res = float(np.mean(np.sqrt((fx - dx / scale) ** 2 + (fy - dy / scale) ** 2))) * scale
    return {
        "mag": round(mean_mag, 4), "dx": round(dx, 4), "dy": round(dy, 4),
        "radial": round(radial, 4), "residual": round(res, 4),
    }


def _motion_label(avg: float, dx: float, dy: float, radial: float, residual: float, n: int) -> str:
    if n < 2 or avg < 0.28:
        return "Still / locked-off"
    size = math.hypot(dx, dy)
    zoom = "in" if radial > 0.22 and abs(radial) > size * 0.7 else ("out" if radial < -0.22 and abs(radial) > size * 0.7 else "")
    shaky = residual > max(0.55, avg * 0.95)
    speed = "Slow" if avg < 0.9 else ("Moderate" if avg < 2.4 else ("Fast" if avg < 5.5 else "Whip"))
    if zoom:
        word = "push-in" if zoom == "in" else "pull-out"
        return "%s %s%s" % (speed, word, " (shaky)" if shaky else "")
    if shaky:
        if avg < 2.4:
            return ("Handheld sway / walking" if size < avg * 0.35 else "Handheld drift")
        return "Handheld, fast and shaky"
    if size < avg * 0.35:
        return "%s, mixed-direction motion" % speed
    ang = math.degrees(math.atan2(dy, dx))
    if -22.5 <= ang < 22.5:
        d = "right"
    elif 22.5 <= ang < 67.5:
        d = "down-right"
    elif 67.5 <= ang < 112.5:
        d = "down"
    elif 112.5 <= ang < 157.5:
        d = "down-left"
    elif ang >= 157.5 or ang < -157.5:
        d = "left"
    elif -157.5 <= ang < -112.5:
        d = "up-left"
    elif -112.5 <= ang < -67.5:
        d = "up"
    else:
        d = "up-right"
    if speed == "Whip":
        return "Whip pan (%s)" % d
    return "%s pan (%s)" % (speed, d)


def _ramp_guess(motion: Sequence[float], shot_start: float, shot_dur: float, step_sec: float) -> Optional[Dict[str, Any]]:
    """Look for a clear speed change inside a shot's motion profile."""
    n = len(motion)
    if n < 8 or shot_dur < 1.2:
        return None
    vals = [float(v) for v in motion]
    # Smooth with a 3-sample window.
    sm = []
    for i in range(n):
        lo, hi = max(0, i - 1), min(n, i + 2)
        sm.append(sum(vals[lo:hi]) / float(hi - lo))
    w = 3
    win = [sum(sm[i:i + w]) / float(w) for i in range(0, max(0, n - w + 1))]
    if len(win) < 4:
        return None
    mx, mn = max(win), min(win)
    mx_i, mn_i = win.index(mx), win.index(mn)
    peak_all = max(vals)
    if peak_all < 0.85:
        return None
    ratio = mx / max(mn, 0.10)
    if mx < 1.5:
        return None
    if ratio < 2.8 or (mx - mn) < 0.9:
        return None
    # Where is the peak relative to the minimum?
    mid = len(win) / 2.0
    if mn_i < mx_i:
        if mx_i >= mid * 1.1 and mn_i <= mid * 0.9:
            # Low -> high -> (possibly falling at the end)
            kind, label = "speed_up", "Speeds up"
        else:
            kind, label = "speed_up", "Speeds up"
    else:
        kind, label = "slow_down", "Slows down (slow-motion feel)"
    # Rising then falling around the middle reads as a classic ramp.
    if 0 < mx_i < len(win) - 1:
        left_min = min(win[:mx_i]) if mx_i > 0 else mx
        right_min = min(win[mx_i + 1:]) if mx_i < len(win) - 1 else mx
        if left_min < mx * 0.55 and right_min < mx * 0.55 and mx >= 2.2:
            kind, label = "speed_ramp", "Speed ramp (fast in the middle, slow at both ends)"
    if kind != "speed_ramp":
        # Make sure it is not just a tiny blip: the low and high parts must hold.
        low_run = sum(1 for v in win if v <= mn + (mx - mn) * 0.3)
        high_run = sum(1 for v in win if v >= mx - (mx - mn) * 0.3)
        if low_run < 2 or high_run < 3:
            return None
    def _t(i: int) -> float:
        return round(shot_start + (i + w / 2.0) * step_sec, 2)
    t_fast, t_slow = _t(mx_i), _t(mn_i)
    note = {
        "speed_up": "Movement builds from about 0.3x to full speed here - try a Speed Ramp that starts slow and accelerates, or speed the clip up in the second half.",
        "slow_down": "Movement starts fast and eases off - try a Speed Ramp that starts at full speed and drops to 0.3-0.5x slow motion.",
        "speed_ramp": "Movement peaks in the middle of the shot - try a Speed Ramp that ramps up to fast, then back down to slow.",
    }[kind]
    if mx < 1.6:
        conf = "low"
    elif ratio >= 4.0:
        conf = "high"
    else:
        conf = "medium"
    return {
        "kind": kind, "label": label, "t_fast": t_fast, "t_slow": t_slow,
        "fast_level": round(mx, 2), "slow_level": round(mn, 2), "ratio": round(ratio, 2),
        "confidence": conf, "note": note,
        "window": [round(shot_start, 2), round(shot_start + shot_dur, 2)],
    }


def analyze(media: Any, info: Dict[str, Any], progress: Optional[Callable[[str], None]] = None,
            work_dir: Optional[Path] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Break the reel's picture into shots. Returns (video_block, extras)."""
    import cv2
    import numpy as np
    fps = float(info.get("fps") or 30.0)
    W, H = int(info.get("width") or 0), int(info.get("height") or 0)
    block: Dict[str, Any] = {
        "sample_fps": 0.0, "samples": 0, "cuts": [], "fade_in": 0.0, "fade_out": 0.0,
        "dissolves": [], "shots": [], "ramp_candidates": [], "storyboard": "", "note": "",
        "average_shot": 0.0, "shot_count": 0,
    }
    extras: Dict[str, Any] = {"storyboard_frames": [], "color_frames": []}
    cap = cv2.VideoCapture(str(media))
    if not cap.isOpened():
        block["note"] = "Could not open the video for shot detection."
        return block, extras
    # Sample plan.
    step = max(1, int(round(fps / SAMPLE_RATE)))
    n_frames_guess = int(info.get("n_frames") or 0) or int(float(info.get("duration") or 0) * fps)
    if n_frames_guess > 0:
        step = max(step, int(math.ceil(n_frames_guess / float(MAX_SAMPLES))))
    sample_fps = fps / float(step)
    block["sample_fps"] = round(sample_fps, 2)
    duration_guess = float(info.get("duration") or 0.0)
    if duration_guess <= 0 and n_frames_guess > 0:
        duration_guess = n_frames_guess / fps
    small_w = 112
    small_h = max(16, int(round(small_w * H / float(max(1, W)))))
    face_clf = _haar_face()
    face_every = max(1, int(round(sample_fps * 0.45)))  # ~2 face checks per second
    face_w = 320
    pool_interval = max(0.4, duration_guess / 260.0) if duration_guess > 0 else 0.5
    next_pool_t = 0.0

    times: List[float] = []
    grays: List[Any] = []
    hists: List[Any] = []
    lumas: List[float] = []
    ads: List[float] = []      # per sample index i (i>=1): diff vs previous sample
    hcs: List[float] = []
    scores: List[float] = []
    flows: List[Optional[Dict[str, float]]] = []  # per sample index i: flow from i-1 to i
    faces: List[Dict[str, Any]] = []  # {t, count, size, cx}
    pool: List[Dict[str, Any]] = []   # {t, frame}
    idx = 0
    last_progress = -1
    while True:
        ok, frame = cap.read()
        if not ok or frame is None:
            break
        if idx % step == 0:
            t = idx / fps
            sm = cv2.resize(frame, (small_w, small_h), interpolation=cv2.INTER_AREA)
            g = cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
            hsv = cv2.cvtColor(sm, cv2.COLOR_BGR2HSV)
            hist = cv2.calcHist([hsv], [0, 1], None, [24, 16], [0, 180, 0, 256]).flatten()
            hist = hist / (float(hist.sum()) + 1e-6)
            luma = float(g.mean())
            if grays:
                ad = float(np.mean(np.abs(g - grays[-1])))
                hc = float(1.0 - np.sum(np.sqrt(hist * hists[-1])))
                fl = _flow_metrics(grays[-1], g)
            else:
                ad, hc, fl = 0.0, 0.0, None
            times.append(t)
            grays.append(g)
            hists.append(hist)
            lumas.append(luma)
            ads.append(ad)
            hcs.append(hc)
            scores.append(ad * 0.7 + hc * 0.6)
            flows.append(fl)
            # Face check (cheap enough at ~3 checks per second).
            if face_clf is not None and (len(times) - 1) % face_every == 0:
                try:
                    fw = face_w
                    fscale = fw / float(max(1, W))
                    fsmall = cv2.resize(frame, (fw, max(1, int(round(H * fscale)))), interpolation=cv2.INTER_AREA)
                    fgray = cv2.cvtColor(fsmall, cv2.COLOR_BGR2GRAY)
                    fgray = cv2.equalizeHist(fgray)
                    found = face_clf.detectMultiScale(fgray, scaleFactor=1.15, minNeighbors=4,
                                                     minSize=(max(16, int(fw * 0.055)), max(16, int(fw * 0.055))))
                    if len(found):
                        best = max(found, key=lambda r: int(r[2]) * int(r[3]))
                        faces.append({
                            "t": round(t, 3), "count": int(len(found)),
                            "size": round(float(best[3]) / float(fsmall.shape[0]), 3),
                            "cx": round((float(best[0]) + float(best[2]) / 2.0) / float(fw), 3),
                        })
                    else:
                        faces.append({"t": round(t, 3), "count": 0, "size": 0.0, "cx": 0.0})
                except Exception:
                    pass
            # Storyboard pool frame.
            if t + 1e-6 >= next_pool_t:
                th = cv2.resize(frame, (300, max(1, int(round(300 * H / float(max(1, W)))))), interpolation=cv2.INTER_AREA)
                pool.append({"t": round(t, 3), "frame": th})
                next_pool_t = t + pool_interval
        # Light progress reporting.
        if progress and n_frames_guess > 0:
            pct = int(10 * idx / float(n_frames_guess))
            if pct != last_progress and pct % 3 == 0:
                last_progress = pct
                progress("[reel recipe] Scanning picture: %d%%..." % (pct * 10))
        idx += 1
    cap.release()
    n = len(times)
    block["samples"] = n
    if n < 2:
        block["note"] = "The video was too short to analyse."
        return block, extras
    step_sec = step / fps
    real_dur = float(times[-1]) + step_sec

    # ---------------- Cuts ----------------
    cuts: List[Dict[str, Any]] = []
    last_cut_t = -10.0
    for i in range(1, n):
        s = scores[i]
        if s < 0.17 or ads[i] <= 0.0:
            continue
        base = _rolling_median(scores, i)
        t = times[i]
        if t - last_cut_t < 0.36:
            continue
        near_black = lumas[i] < 0.045 and lumas[i - 1] < 0.06
        if near_black:
            continue
        hard = (hcs[i] >= 0.16 and s >= max(0.17, 2.0 * base)) or (ads[i] >= 0.28 and s >= max(0.30, 2.4 * base))
        if not hard:
            continue
        kind = "cut" if hcs[i] >= 0.12 else "jump_cut"
        slowly = False
        # Was the change spread over several samples? Then it is a dissolve.
        if i >= 3:
            prev_ads = [ads[j] for j in range(max(1, i - 4), i)]
            if all(a > 0.035 for a in prev_ads) and min(prev_ads) > 0.4 * ads[i] and scores[i] < 0.55:
                slowly = True
        if slowly and kind == "cut":
            cuts.append({"t": round(t, 3), "kind": "dissolve", "score": round(s, 3)})
            _ = _rolling_median(scores, i)  # keep helper warm; no state
        else:
            cuts.append({"t": round(t, 3), "kind": kind, "score": round(s, 3)})
        last_cut_t = t
    # Gentle dissolves missed by the cut detector: sustained moderate change whose
    # endpoints differ strongly.
    for i in range(4, n - 4):
        t = times[i]
        if any(abs(c["t"] - t) < 0.9 for c in cuts):
            continue
        base = _rolling_median(scores, i)
        win = scores[i - 3:i + 3]
        if min(win) > max(0.045, 2.2 * base) and max(win) < 0.45:
            a, b = grays[i - 4], grays[min(n - 1, i + 4)]
            end_ad = float(np.mean(np.abs(a - b)))
            if end_ad >= 0.16 and not (lumas[i] < 0.05):
                if not any(abs(c["t"] - t) < 1.2 for c in cuts):
                    cuts.append({"t": round(t, 3), "kind": "dissolve", "score": round(max(win), 3)})
                    last_cut_t = t
    cuts.sort(key=lambda c: c["t"])
    # Merge cuts closer than 0.36 s (keep the strongest).
    merged: List[Dict[str, Any]] = []
    for c in cuts:
        if merged and c["t"] - merged[-1]["t"] < 0.36:
            if c["score"] > merged[-1]["score"]:
                merged[-1] = c
        else:
            merged.append(c)
    cuts = merged
    block["cuts"] = [c["t"] for c in cuts]

    # ---------------- Fades / fades through black ----------------
    def _first_bright(limit: float = 0.06) -> float:
        for i, l in enumerate(lumas):
            if l > limit:
                return times[i]
        return 0.0

    def _last_bright(limit: float = 0.06) -> float:
        for i in range(n - 1, -1, -1):
            if lumas[i] > limit:
                return times[i]
        return 0.0
    first_b = _first_bright()
    last_b = _last_bright()
    fade_in = round(first_b, 2) if 0.2 <= first_b <= 1.5 else 0.0
    fade_out = round(real_dur - last_b, 2) if 0.2 <= (real_dur - last_b) <= 1.5 else 0.0
    block["fade_in"] = fade_in
    block["fade_out"] = fade_out
    # Fade through black in the middle: dark run bounded by bright frames.
    dips: List[Dict[str, Any]] = []
    i = 0
    while i < n:
        if lumas[i] < 0.05:
            j = i
            while j < n and lumas[j] < 0.05:
                j += 1
            if i > 2 and j < n - 2 and times[i] > 1.0 and (n - j) > 2:
                dips.append({"t": round((times[i] + times[j - 1]) / 2.0, 2),
                             "start": round(times[i], 2), "end": round(times[j - 1], 2)})
            i = j
        else:
            i += 1
    # Drop dips that sit right on a cut.
    dips = [d for d in dips if not any(abs(c["t"] - d["t"]) < 0.5 for c in cuts)]
    block["fade_throughs"] = dips
    dissolves = [c for c in cuts if c["kind"] == "dissolve"]
    block["dissolves"] = [{"t": c["t"]} for c in dissolves]

    # ---------------- Build shots ----------------
    bounds = [0.0] + [c["t"] for c in cuts] + [real_dur]
    kinds_in = ["start"] + [("dissolve" if c["kind"] == "dissolve" else "cut") for c in cuts]
    shots: List[Dict[str, Any]] = []
    ramps: List[Dict[str, Any]] = []
    for k in range(len(bounds) - 1):
        a, b = float(bounds[k]), float(bounds[k + 1])
        if b - a < 0.08:
            continue
        # Sample indices belonging to this shot.
        idxs = [i for i in range(n) if a - 1e-6 <= times[i] < b - 1e-6]
        if not idxs:
            idxs = [min(n - 1, max(0, int(round(a / step_sec))))]
        i0, i1 = idxs[0], idxs[-1]
        # Motion: flow at sample i describes i-1 -> i; skip the boundary sample.
        motion_series = [flows[i]["mag"] for i in range(i0 + 1, i1 + 1) if flows[i] is not None]
        if not motion_series and flows[i0] is not None and k > 0:
            # A very short shot: borrow the first in-shot flow if there is one.
            motion_series = []
        mvals = [f for f in (flows[i] for i in range(i0 + 1, i1 + 1)) if f is not None]
        if mvals:
            avg_m = float(sum(m["mag"] for m in mvals) / len(mvals))
            peak_m = float(max(m["mag"] for m in mvals))
            dx = float(sum(m["dx"] for m in mvals) / len(mvals))
            dy = float(sum(m["dy"] for m in mvals) / len(mvals))
            radial = float(sum(m["radial"] for m in mvals) / len(mvals))
            residual = float(sum(m["residual"] for m in mvals) / len(mvals))
        else:
            avg_m = peak_m = dx = dy = radial = residual = 0.0
        label = _motion_label(avg_m, dx, dy, radial, residual, len(mvals))
        # Faces inside the shot.
        f_in = [f for f in faces if a - 1e-6 <= f["t"] < b - 1e-6]
        f_hits = [f for f in f_in if f["count"] > 0]
        face_pct = round(len(f_hits) / float(len(f_in)), 2) if f_in else 0.0
        face_size = round(sorted(f["size"] for f in f_hits)[len(f_hits) // 2], 3) if f_hits else 0.0
        face_cx = round(sorted(f["cx"] for f in f_hits)[len(f_hits) // 2], 3) if f_hits else 0.0
        # Ramp guess.
        ramp = _ramp_guess(motion_series, a, b - a, step_sec) if len(motion_series) >= 8 else None
        if ramp:
            ramp["shot"] = len(shots) + 1
            ramps.append(ramp)
        # Representative pool frame for the thumbnail (about 35% in).
        want_t = a + (b - a) * 0.35
        pool_ok = [p for p in pool if a - 0.05 <= p["t"] < b + 0.05]
        pick = min(pool_ok, key=lambda p: abs(p["t"] - want_t)) if pool_ok else None
        shot = {
            "index": len(shots) + 1,
            "start": round(a, 2), "end": round(min(b, real_dur), 2), "duration": round(b - a, 2),
            "transition_in": kinds_in[min(k, len(kinds_in) - 1)],
            "motion": {
                "label": label, "avg": round(avg_m, 2), "peak": round(peak_m, 2),
                "dx": round(dx, 2), "dy": round(dy, 2), "radial": round(radial, 2),
                "residual": round(residual, 2), "samples": len(mvals),
                "series": [round(v, 2) for v in motion_series[:160]],
            },
            "face": {"pct": face_pct, "size": face_size, "cx": face_cx},
            "framing": {"bars": "none", "note": ""},
            "ramp": ramp,
            "thumb": "", "_pick_t": pick["t"] if pick else want_t,
        }
        shots.append(shot)
        extras["_pick"] = extras.get("_pick") or {}
        extras["_pick"][shot["index"]] = pick
        # Colour sample frame (one per shot for now; second later if useful).
        cf = pick["frame"] if pick else None
        if cf is None:
            cf = rm.frame_at(media, want_t, max_width=480)
        if cf is not None:
            extras["color_frames"].append((shot["index"], cf.copy()))
            # Framing: black bars via row/column means on this frame.
            try:
                hh, ww = cf.shape[:2]
                gray = cf.mean(axis=2)
                row_means = gray.mean(axis=1)
                col_means = gray.mean(axis=0)
                top = 0
                while top < hh // 3 and row_means[top] < 9.0:
                    top += 1
                bot = 0
                while bot < hh // 3 and row_means[hh - 1 - bot] < 9.0:
                    bot += 1
                left = 0
                while left < ww // 3 and col_means[left] < 9.0:
                    left += 1
                right = 0
                while right < ww // 3 and col_means[ww - 1 - right] < 9.0:
                    right += 1
                bars = []
                if (top + bot) / float(hh) > 0.045:
                    bars.append("letterbox bars (top/bottom)")
                if (left + right) / float(ww) > 0.045:
                    bars.append("pillarbox bars (left/right)")
                if bars:
                    shot["framing"] = {
                        "bars": "letterbox" if "letterbox" in bars[0] else "pillarbox",
                        "note": "Black %s detected - the picture is inset inside the frame; crop or reframe before posting." % bars[0],
                        "top_pct": round(100.0 * top / hh, 1), "bottom_pct": round(100.0 * bot / hh, 1),
                        "left_pct": round(100.0 * left / ww, 1), "right_pct": round(100.0 * right / ww, 1),
                    }
            except Exception:
                pass
    block["shots"] = shots
    block["ramp_candidates"] = ramps
    block["shot_count"] = len(shots)
    block["average_shot"] = round(real_dur / max(1, len(shots)), 2)

    # ---------------- Thumbnails + storyboard ----------------
    if work_dir is not None and shots:
        thumbs_dir = Path(work_dir) / "thumbs"
        thumbs_dir.mkdir(parents=True, exist_ok=True)
        story_frames: List[Dict[str, Any]] = []
        for shot in shots:
            pick = (extras.get("_pick") or {}).get(shot["index"])
            frame = pick["frame"] if pick else None
            if frame is None:
                frame = rm.frame_at(media, shot["_pick_t"], max_width=420)
            if frame is not None:
                p = rm.save_thumb(frame, thumbs_dir / ("shot_%02d.jpg" % shot["index"]), max_width=420, quality=82)
                if p:
                    shot["thumb"] = "thumbs/shot_%02d.jpg" % shot["index"]
                story_frames.append({"index": shot["index"], "start": shot["start"], "frame": frame})
                # Make sure there is a colour frame even when the pool frame was tiny.
                if not any(si == shot["index"] for si, _ in extras["color_frames"]):
                    extras["color_frames"].append((shot["index"], frame))
        aspect = (W / float(H)) if H else (9 / 16.0)
        sheet = rm.contact_sheet(story_frames, Path(work_dir) / "storyboard.jpg",
                                 cols=min(4, max(1, len(story_frames))), cell_w=250, aspect=aspect)
        if sheet:
            block["storyboard"] = "storyboard.jpg"
        extras["storyboard_frames"] = story_frames
    extras.pop("_pick", None)
    return block, extras


def speech_cover(shot: Dict[str, Any], segments: Sequence[Dict[str, Any]]) -> float:
    a, b = float(shot.get("start") or 0.0), float(shot.get("end") or 0.0)
    if b <= a:
        return 0.0
    covered = 0.0
    for seg in segments or []:
        s, e = float(seg.get("start") or 0.0), float(seg.get("end") or 0.0)
        ov = max(0.0, min(b, e) - max(a, s))
        covered += ov
    return max(0.0, min(1.0, covered / (b - a)))


def classify(shots: List[Dict[str, Any]], segments: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Assign shot kinds (talking head / b-roll / voice-over b-roll / still) using speech."""
    for shot in shots or []:
        cov = speech_cover(shot, segments)
        shot["speech_cover"] = round(cov, 2)
        face = shot.get("face") or {}
        fp = float(face.get("pct") or 0.0)
        fsize = float(face.get("size") or 0.0)
        avg = float((shot.get("motion") or {}).get("avg") or 0.0)
        dur = float(shot.get("duration") or 0.0)
        if fp >= 0.55 and (fsize >= 0.15 or cov >= 0.45):
            kind, label = "talking_head", "Talking head"
        elif fp >= 0.5:
            kind, label = "presenter", "Presenter on camera"
        elif fp >= 0.22 and cov >= 0.45:
            kind, label = "talking_head", "Talking head (partly framed)"
        elif fp >= 0.22:
            kind, label = "presenter", "Person on camera"
        elif cov >= 0.45:
            kind, label = "broll_vo", "B-roll (voice-over continues)"
        elif avg < 0.3 and dur >= 1.5:
            kind, label = "still_card", "Still / graphic"
        else:
            kind, label = "broll", "B-roll"
        shot["kind"] = kind
        shot["kind_label"] = label
        shot["is_broll"] = kind in ("broll", "broll_vo", "still_card")
        shot["is_talking"] = kind in ("talking_head", "presenter")
        if fp <= 0.02:
            face["label"] = "No face"
        elif fsize >= 0.33:
            face["label"] = "Close-up face"
        elif fsize >= 0.18:
            face["label"] = "Medium face"
        else:
            face["label"] = "Small / distant face"
    return shots
