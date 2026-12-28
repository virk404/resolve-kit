"""Reel Recipe - on-screen text reader (optional RapidOCR) + caption style guess.

Everything runs locally with the optional ``rapidocr-onnxruntime`` package.
When it is not installed every function degrades to a plain "unavailable"
status; the rest of Reel Recipe keeps working.
"""

from __future__ import annotations

import importlib.util
import math
import re
import statistics
from typing import Any, Dict, List, Optional, Tuple

from . import caption_styles as cs
from . import formats

OCR_PACKAGE = "rapidocr_onnxruntime"

_ENGINE = None
_ENGINE_ERROR = ""


# --------------------------------------------------------------------------
# Optional dependency helpers
# --------------------------------------------------------------------------

def ocr_available() -> bool:
    try:
        return importlib.util.find_spec(OCR_PACKAGE) is not None
    except (ImportError, ValueError):
        return False


def ocr_engine():
    """Return a cached RapidOCR engine, or None when the package is missing."""
    global _ENGINE, _ENGINE_ERROR
    if _ENGINE is not None:
        return _ENGINE
    if not ocr_available():
        _ENGINE_ERROR = "RapidOCR is not installed"
        return None
    try:
        from rapidocr_onnxruntime import RapidOCR  # deferred: heavy import
        try:
            # Cap detection at 640 px on the long edge and keep the thread count modest:
            # the default "min side 736" upscales vertical reels and is several times slower.
            _ENGINE = RapidOCR(det_limit_side_len=640, det_limit_type="max", use_cls=False,
                               intra_op_num_threads=4, inter_op_num_threads=1)
        except Exception:
            _ENGINE = RapidOCR()
        _ENGINE_ERROR = ""
        return _ENGINE
    except Exception as exc:  # pragma: no cover - depends on local install
        _ENGINE_ERROR = str(exc)
        return None


def ocr_status() -> Dict[str, Any]:
    ok = ocr_available()
    return {
        "available": ok,
        "package": OCR_PACKAGE,
        "engine": "RapidOCR (local)" if ok else "",
        "error": _ENGINE_ERROR if ok and _ENGINE is None else ("" if ok else "not installed"),
    }


# --------------------------------------------------------------------------
# Small text / color helpers
# --------------------------------------------------------------------------

def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else hi if v > hi else v


def clean_ocr_text(text: Any) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    # OCR sometimes surrounds words with stray decoration pipes.
    s = s.strip("|~`^_ ")
    return s


def _is_useful_text(text: str, score: float) -> bool:
    if not text or len(text) < 2 or score < 0.55:
        return False
    alnum = sum(1 for c in text if c.isalnum())
    return alnum >= 2


def _band(y_center: float) -> str:
    if y_center < 0.30:
        return "top"
    if y_center < 0.64:
        return "middle"
    return "bottom"


def _color_profile(crop) -> Dict[str, Any]:
    """Estimate ink colours inside an OCR text box crop (BGR)."""
    import cv2  # noqa: F401  (numpy arrays are all we need, cv2 for cvtColor)
    import numpy as np
    if crop is None or crop.size == 0:
        return {"colors": [], "white": 0.0, "dark": 0.0, "hues": {}}
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    h = hsv[..., 0].astype(np.int16)
    s = hsv[..., 1].astype(np.float32) / 255.0
    v = hsv[..., 2].astype(np.float32) / 255.0
    total = float(h.size) or 1.0
    white = (v > 0.80) & (s < 0.24)
    colored = (v > 0.52) & (s > 0.42)
    dark = (v < 0.22)
    groups = {
        "yellow": colored & (h >= 19) & (h <= 35),
        "orange": colored & (h > 7) & (h < 19),
        "red": colored & ((h <= 7) | (h >= 170)),
        "green": colored & (h > 35) & (h <= 85),
        "cyan": colored & (h > 85) & (h <= 100),
        "blue": colored & (h > 100) & (h <= 130),
        "magenta": colored & (h > 130) & (h < 170),
    }
    shares = {k: float(m.sum()) / total for k, m in groups.items()}
    colors: List[Tuple[str, float]] = []
    w = float(white.sum()) / total
    if w >= 0.015:
        colors.append(("white", w))
    for name, share in sorted(shares.items(), key=lambda kv: -kv[1]):
        if share >= 0.015:
            colors.append((name, share))
    colors.sort(key=lambda kv: -kv[1])
    return {
        "colors": [c for c, _ in colors[:4]],
        "shares": {c: round(v, 4) for c, v in colors[:4]},
        "white": round(w, 4),
        "dark": round(float(dark.sum()) / total, 4),
        "hues": {k: round(v, 4) for k, v in shares.items() if v >= 0.015},
    }


def _box_has_background(bgr, box_px: Tuple[int, int, int, int]) -> bool:
    """Guess whether the OCR line sits on a solid pill / box."""
    import numpy as np
    H, W = bgr.shape[:2]
    x0, y0, x1, y1 = box_px
    bw, bh = max(1, x1 - x0), max(1, y1 - y0)
    pad = max(3, int(bh * 0.45))
    # Ring just outside the text box, same rows, and a far control strip.
    lx0, rx1 = max(0, x0 - pad), min(W, x1 + pad)
    ty0, by1 = max(0, y0 - pad), min(H, y1 + pad)
    ring = []
    if ty0 < y0:
        ring.append(bgr[ty0:y0, lx0:rx1])
    if y1 < by1:
        ring.append(bgr[y1:by1, lx0:rx1])
    if lx0 < x0:
        ring.append(bgr[y0:y1, lx0:x0])
    if x1 < rx1:
        ring.append(bgr[y0:y1, x1:rx1])
    if not ring:
        return False
    ring_px = np.concatenate([r.reshape(-1, 3) for r in ring if r.size], axis=0)
    if ring_px.size == 0:
        return False
    far_pad = max(pad * 4, int(bh * 2.0))
    fx0, fx1 = max(0, x0 - far_pad), min(W, x1 + far_pad)
    fy0, fy1 = max(0, y0 - far_pad), min(H, y1 + far_pad)
    strips = []
    if fy0 < ty0:
        strips.append(bgr[fy0:ty0, fx0:fx1])
    if by1 < fy1:
        strips.append(bgr[by1:fy1, fx0:fx1])
    if fx0 < lx0:
        strips.append(bgr[fy0:fy1, fx0:lx0])
    if rx1 < fx1:
        strips.append(bgr[fy0:fy1, rx1:fx1])
    if not strips:
        return False
    far_px = np.concatenate([s.reshape(-1, 3) for s in strips if s.size], axis=0)
    if far_px.size == 0:
        return False
    ring_luma = ring_px.mean(axis=1)
    far_luma = far_px.mean(axis=1)
    delta = abs(float(ring_luma.mean()) - float(far_luma.mean()))
    low_var = float(ring_luma.std()) < 26.0
    # A solid background box: ring differs clearly from surroundings and is flat.
    return bool(delta > 42.0 and low_var)


def _pixel_box(box: Any, W: int, H: int) -> Tuple[int, int, int, int]:
    """RapidOCR returns 4 corner points; return clipped pixel bbox (x0, y0, x1, y1)."""
    try:
        xs = [float(p[0]) for p in box]
        ys = [float(p[1]) for p in box]
    except Exception:
        return (0, 0, 0, 0)
    x0, x1 = max(0, int(math.floor(min(xs)))), min(W, int(math.ceil(max(xs))))
    y0, y1 = max(0, int(math.floor(min(ys)))), min(H, int(math.ceil(max(ys))))
    return (x0, y0, x1, y1)


# --------------------------------------------------------------------------
# OCR on sampled frames
# --------------------------------------------------------------------------

def _parse_ocr_result(result: Any, bgr, W: int, H: int) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not result:
        return out
    for row in result:
        try:
            box, text, score = row[0], row[1], float(row[2])
        except Exception:
            continue
        text = clean_ocr_text(text)
        if not _is_useful_text(text, score):
            continue
        x0, y0, x1, y1 = _pixel_box(box, W, H)
        if x1 - x0 < 4 or y1 - y0 < 4:
            continue
        pad_x = max(1, int((x1 - x0) * 0.04))
        pad_y = max(1, int((y1 - y0) * 0.12))
        crop = bgr[max(0, y0 - pad_y):min(H, y1 + pad_y), max(0, x0 - pad_x):min(W, x1 + pad_x)]
        prof = _color_profile(crop)
        out.append({
            "text": text,
            "score": round(score, 3),
            "x0": x0 / W, "x1": x1 / W, "y0": y0 / H, "y1": y1 / H,
            "xc": (x0 + x1) / (2.0 * W), "yc": (y0 + y1) / (2.0 * H),
            "h": (y1 - y0) / H,
            "colors": prof["colors"], "shares": prof["shares"],
            "box_bg": _box_has_background(bgr, (x0, y0, x1, y1)),
        })
    return out


def ocr_frame(engine, bgr) -> List[Dict[str, Any]]:
    """Run OCR on one BGR frame; never raises (returns [] on trouble)."""
    if engine is None or bgr is None:
        return []
    try:
        H, W = bgr.shape[:2]
        res = engine(bgr)
        result = res[0] if isinstance(res, tuple) else res
        return _parse_ocr_result(result, bgr, W, H)
    except Exception:
        return []


def scan_video(media: Any, ocr_fps: float = 2.0, max_frames: int = 80,
               progress=None) -> Dict[str, Any]:
    """Sample frames across the video with OpenCV and OCR each one.

    Nearly identical consecutive samples reuse the previous result, which keeps
    static or slowly moving reels fast. Returns {"status", "note", "samples":
    [{"t", "items"}], "frames": n}.
    """
    engine = ocr_engine()
    if engine is None:
        return {"status": "unavailable", "note": "Install RapidOCR (pip install rapidocr-onnxruntime) to read on-screen text.",
                "samples": [], "frames": 0}
    import cv2
    import numpy as np
    cap = cv2.VideoCapture(str(media))
    if not cap.isOpened():
        return {"status": "failed", "note": "Could not open the video for text detection.", "samples": [], "frames": 0}
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        dur = n_frames / fps if n_frames > 0 else 0.0
        if dur <= 0:
            dur = 0.0
        rate = float(ocr_fps) if ocr_fps and ocr_fps > 0 else 2.0
        step = max(1, int(round(fps / rate)))
        if dur > 0:
            max_step = max(1, int(math.ceil(n_frames / float(max_frames))))
            step = max(step, max_step)
        samples: List[Dict[str, Any]] = []
        idx = 0
        kept = 0
        prev_thumb = None
        prev_items: Optional[List[Dict[str, Any]]] = None
        reused = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if idx % step == 0:
                t = idx / fps
                H, W = frame.shape[:2]
                th = cv2.cvtColor(cv2.resize(frame, (48, 48), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
                if prev_thumb is not None and prev_items is not None and float(np.mean(np.abs(th - prev_thumb))) < 0.004:
                    items = prev_items
                    reused += 1
                else:
                    items = ocr_frame(engine, frame)
                    prev_items = items
                prev_thumb = th
                samples.append({"t": round(t, 3), "items": items})
                kept += 1
                if progress and kept % 10 == 0:
                    progress("[reel recipe] OCR: %d frames read (%d unchanged skipped)..." % (kept, reused))
            idx += 1
    finally:
        cap.release()
    return {
        "status": "done" if samples else "failed",
        "note": "" if samples else "No frames could be decoded for text detection.",
        "samples": samples, "frames": len(samples), "step_sec": round(step / (fps or 30.0), 3),
    }


# --------------------------------------------------------------------------
# Temporal grouping + roles
# --------------------------------------------------------------------------

def _norm_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


_CTA_WORDS = ("follow", "link", "bio", "save", "comment", "share", "shop", "order", "book", "dm", "subscribe", "click", "sign up", "download")


def _looks_like_cta(text: str) -> bool:
    low = " " + re.sub(r"[^a-z0-9]+", " ", text.lower()) + " "
    return any((" %s " % w.strip()) in low for w in _CTA_WORDS)


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def build_tracks(samples: List[Dict[str, Any]], duration: float, step_sec: float = 0.5) -> List[Dict[str, Any]]:
    """Group per-frame OCR boxes into on-screen text tracks."""
    tracks: List[Dict[str, Any]] = []
    for smp in samples or []:
        t = float(smp.get("t") or 0.0)
        for it in smp.get("items") or []:
            best = None
            best_d = 1e9
            for tr in tracks:
                if t - tr["_last_t"] > 1.1:
                    continue
                dy = abs(it["yc"] - tr["_yc"])
                if dy > 0.045:
                    continue
                x_ov = _overlap(it["x0"], it["x1"], tr["_x0"], tr["_x1"])
                cdx = abs(it["xc"] - tr["_xc"])
                if x_ov <= 0 and cdx > 0.10:
                    continue
                d = dy * 4.0 + cdx + (0.06 if x_ov <= 0 else 0.0)
                if d < best_d:
                    best_d = d
                    best = tr
            if best is None:
                best = {
                    "_first_t": t, "_last_t": t, "_yc": it["yc"], "_xc": it["xc"],
                    "_x0": it["x0"], "_x1": it["x1"], "_y0": it["y0"], "_y1": it["y1"],
                    "_h": it["h"], "_steps": [], "items": [],
                }
                tracks.append(best)
            best["_last_t"] = t
            best["_yc"] = best["_yc"] * 0.6 + it["yc"] * 0.4
            best["_xc"] = best["_xc"] * 0.6 + it["xc"] * 0.4
            best["_x0"] = min(best["_x0"], it["x0"])
            best["_x1"] = max(best["_x1"], it["x1"])
            best["_h"] = max(best["_h"] * 0.7 + it["h"] * 0.3, it["h"] * 0.85)
            # Closing gaps: if the track was quiet for more than 2 OCR steps, mark a gap.
            if best["_steps"] and t - best["_steps"][-1][0] > step_sec * 2.5:
                best["_steps"].append((t, ""))
            best["_steps"].append((t, it["text"]))
            best["items"].append(it)

    out: List[Dict[str, Any]] = []
    for tr in tracks:
        start = max(0.0, float(tr["_first_t"]))
        end = min(duration, float(tr["_last_t"]) + max(0.25, step_sec * 0.8))
        if end <= start:
            end = min(duration, start + max(0.25, step_sec))
        dur = max(0.05, end - start)
        # Consecutive unique texts (the empty marker splits on long gaps).
        texts: List[str] = []
        for _t, tx in tr["_steps"]:
            if tx == "":
                continue
            if not texts or _norm_key(tx) != _norm_key(texts[-1]):
                texts.append(tx)
        if not texts:
            continue
        changes = len(texts)
        if dur < 0.2 and changes == 1:
            continue
        items = tr["items"]
        # Text colour vote (share-weighted over all boxes).
        shares: Dict[str, float] = {}
        box_votes = 0
        for it in items:
            for c, v in (it.get("shares") or {}).items():
                shares[c] = shares.get(c, 0.0) + float(v)
            if it.get("box_bg"):
                box_votes += 1
        total_ink = sum(shares.values()) or 1.0
        color_mix = {c: round(v / total_ink, 3) for c, v in sorted(shares.items(), key=lambda kv: -kv[1]) if v / total_ink >= 0.06}
        colors = [c for c, _ in sorted(color_mix.items(), key=lambda kv: -kv[1])]
        all_text = " ".join(texts)
        letters = [c for c in all_text if c.isalpha()]
        upper = (sum(1 for c in letters if c.isupper()) / float(len(letters))) if letters else 0.0
        words_per = sum(len(t.split()) for t in texts) / float(len(texts))
        yc = float(tr["_yc"])
        band = _band(yc)
        rate = changes / dur
        is_static = changes == 1 and dur >= max(2.0, duration * 0.40)
        text_key = _norm_key(texts[0])
        cta = _looks_like_cta(all_text)
        role = "overlay"
        role_label = "Overlay text"
        if any(_looks_like_cta(t) for t in texts) and start >= duration * 0.55:
            role, role_label = "cta", "Call to action"
        elif is_static:
            role, role_label = "handle", ("Handle / label" if texts[0].lstrip().startswith("@") else "Persistent label")
        elif band == "top":
            if rate >= 1.1 and words_per <= 6:
                role, role_label = "top_captions", "Top captions"
            else:
                role, role_label = "headline", "Headline / hook text"
        elif band == "bottom":
            if rate >= 0.85 or (words_per <= 6 and changes >= 2 and dur < duration * 0.45):
                role = "caption_word" if (words_per <= 1.6 and rate >= 1.4) else "captions"
                role_label = "Word-by-word captions" if role == "caption_word" else "Captions"
            elif changes == 1 and dur < duration * 0.45:
                role, role_label = "subtitle", "Single subtitle line"
            else:
                role, role_label = "lower_text", "Lower text / tagline"
        else:  # middle
            if rate >= 1.4 and words_per <= 1.8:
                role, role_label = "caption_word", "Word-by-word captions"
            elif changes >= 2 and rate >= 0.7 and words_per <= 6:
                role, role_label = "captions", "Captions"
            else:
                role, role_label = "title", "Title / sticker text"
        if cta and role not in ("cta",):
            role_label = role_label + " (call to action)" if rate < 0.85 and changes == 1 else role_label
        out.append({
            "_t0": start, "_sort": (start, -dur),
            "start": round(start, 2), "end": round(end, 2),
            "role": role, "role_label": role_label,
            "text": max(set(texts), key=lambda x: sum(1 for y in texts if _norm_key(y) == _norm_key(x))),
            "texts": texts[:60], "changes": changes, "rate": round(rate, 2),
            "position": band, "y_center_pct": round(yc * 100.0, 1), "x_center_pct": round(float(tr["_xc"]) * 100.0, 1),
            "height_pct": round(float(tr["_h"]) * 100.0, 2),
            "words_per_text": round(words_per, 2), "upper": round(upper, 2),
            "colors": colors, "color_mix": color_mix,
            "box_bg": box_votes > len(items) * 0.5,
            "score": round(statistics.mean(float(it.get("score") or 0.0) for it in items), 3),
            "duration": round(dur, 2),
        })
    out.sort(key=lambda t: t["_sort"])
    for i, tr in enumerate(out, start=1):
        tr["index"] = i
        tr.pop("_sort", None)
        tr.pop("_t0", None)
    return out


# --------------------------------------------------------------------------
# Caption style matching
# --------------------------------------------------------------------------

_WHITE = {"white", "cream", "offwhite"}
_YELLOW = {"yellow", "gold"}
_WARM_HUES = {"yellow", "orange", "gold"}
_COOL_HUES = {"cyan", "blue", "green"}
_HUE_EQUIV = {"yellow": "yellow", "gold": "yellow", "white": "white", "cream": "white", "offwhite": "white"}


def _style_color_class(hex_value: Any) -> str:
    try:
        hx = str(hex_value or "").strip().lstrip("#")
        r, g, b = int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
    except Exception:
        return "white"
    mx, mn = max(r, g, b), min(r, g, b)
    if mx - mn < 26:
        return "white"
    if r >= g >= b and g > b + 18 and r - b > 60:
        return "orange" if (g - b) > (r - g) * 1.1 else "yellow"
    if r > g and r > b:
        return "red" if g < 120 else "orange"
    if g >= r and g >= b:
        return "green" if g - r > 35 else "yellow"
    if b >= g and b >= r:
        return "cyan" if g > r + 30 else "blue"
    return "white"


def _caption_tracks(tracks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    caps = [t for t in tracks if t["role"] in ("captions", "caption_word", "top_captions", "subtitle")]
    if not caps:
        return []
    # Prefer the dominant cluster: same role family + position band.
    word_votes = sum(t["changes"] for t in caps if t["role"] == "caption_word")
    line_votes = sum(t["changes"] for t in caps if t["role"] in ("captions", "subtitle", "top_captions"))
    want = "caption_word" if word_votes > line_votes else "line"
    if want == "caption_word":
        sel = [t for t in caps if t["role"] == "caption_word"]
    else:
        sel = [t for t in caps if t["role"] in ("captions", "subtitle", "top_captions")]
    return sel or caps


def caption_features(tracks: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    caps = _caption_tracks(tracks)
    if not caps:
        return None
    changes = sum(max(1, int(t.get("changes") or 1)) for t in caps)
    total_dur = sum(max(0.05, float(t.get("end") or 0) - float(t.get("start") or 0)) for t in caps)
    texts: List[str] = []
    for t in caps:
        texts.extend([x for x in (t.get("texts") or [t.get("text")]) if x])
    if not texts:
        return None
    words = sum(len(x.split()) for x in texts) / float(len(texts))
    word_votes = sum(max(1, int(t.get("changes") or 1)) for t in caps if t["role"] == "caption_word")
    word_mode = word_votes > changes * 0.5 and words <= 2.4
    # Weighted colours across the caption tracks.
    mix: Dict[str, float] = {}
    for t in caps:
        for c, v in (t.get("color_mix") or {}).items():
            mix[c] = mix.get(c, 0.0) + float(v) * max(1, int(t.get("changes") or 1))
    tot = sum(mix.values()) or 1.0
    mix = {c: v / tot for c, v in sorted(mix.items(), key=lambda kv: -kv[1]) if v / tot >= 0.07}
    colors = list(mix.keys())
    upper_ratio = statistics.mean(float(t.get("upper") or 0.0) for t in caps)
    heights = sorted(float(t.get("height_pct") or 0.0) for t in caps)
    params = {
        "layout": "word" if word_mode else "line",
        "anchor": statistics.mode([t["position"] for t in caps]) if hasattr(statistics, "mode") else ("bottom" if sum(1 for t in caps if t["position"] == "bottom") >= len(caps) / 2 else "middle"),
        "upper": upper_ratio >= 0.72,
        "colors": colors,
        "color_mix": {k: round(v, 3) for k, v in mix.items()},
        "box_bg": sum(1 for t in caps if t.get("box_bg")) > len(caps) * 0.5,
        "line_height_pct": round(heights[len(heights) // 2] if heights else 0.0, 2),
        "changes_per_sec": round(changes / max(0.1, total_dur), 2),
        "words_per_cue": round(words, 2),
        "tracks": len(caps), "changes": changes,
        "sample": [x for t in caps[:4] for x in (t.get("texts") or [])[:3]][:6],
    }
    if params["anchor"] == "middle":
        params["anchor"] = "center"
    return params


def _score_style(style: Dict[str, Any], feat: Dict[str, Any]) -> float:
    score = 0.0
    layout = style.get("layout")
    anchor = style.get("anchor")
    hue_mode = str(style.get("highlight_mode") or "color")
    box_bg = bool(style.get("box_bg"))
    base_cls = _style_color_class(style.get("base"))
    hi_cls = _style_color_class(style.get("highlight"))
    colors = feat.get("colors") or []
    color_set = set(_HUE_EQUIV.get(c, c) for c in colors)
    layout_d = feat.get("layout")

    # Layout
    if layout_d == "word":
        if layout == "word":
            score += 4.0
        elif layout == "line":
            score -= 1.5
        else:
            score -= 2.5
    else:
        if layout == "line":
            score += 4.0
        elif layout == "stack":
            score += 0.5
        else:
            score -= 2.5
    # Anchor
    if anchor == feat.get("anchor"):
        score += 3.0
    elif anchor == "center" and feat.get("anchor") == "middle":
        score += 3.0
    else:
        score -= 2.0
    # Box vs no box
    if box_bg == bool(feat.get("box_bg")):
        score += 2.0
    elif box_bg:
        score -= 2.5
    else:
        score += 0.5
    # Upper / lowercase
    if bool(style.get("upper")) == bool(feat.get("upper")):
        score += 1.6
    else:
        score -= 1.0
    # Colours: what the base and highlight look like in the OCR mix.
    if colors:
        dom = _HUE_EQUIV.get(colors[0], colors[0])
        sec = _HUE_EQUIV.get(colors[1], colors[1]) if len(colors) > 1 else ""
        base_eq = _HUE_EQUIV.get(base_cls, base_cls)
        hi_eq = _HUE_EQUIV.get(hi_cls, hi_cls)
        if dom == base_eq:
            score += 2.4
        elif dom in color_set:
            score += 1.2
        if hue_mode in ("none",):
            score += 1.0 if len(color_set) == 1 else -1.0
        if sec and sec == hi_eq and hi_eq != base_eq:
            score += 1.8
        elif len(color_set) > 1 and sec and sec == base_eq:
            score += 0.6
        if len(color_set) == 1 and hue_mode in ("pop", "box", "underline", "kinetic"):
            score -= 1.0
        # White base + yellow highlight is the most common combination.
        if base_eq == "white" and hi_eq == "yellow" and len(color_set) > 1:
            score += 0.5
    # Popularity / category priors (Reel trends are the default first pick).
    if style.get("category") == "Reel trends":
        score += 1.2
    if style.get("id") in ("viral-glow-word", "yellow-pop-caps", "bold-white-block", "one-word-smash", "highlight-box", "karaoke-pop"):
        score += 0.9
    if style.get("id") == "viral-glow-word" and layout_d == "word" and feat.get("anchor") == "center":
        score += 1.4
    if style.get("id") == "one-word-smash" and layout_d == "word" and feat.get("upper"):
        score += 0.6
    if style.get("id") == "yellow-pop-caps" and layout_d == "line" and dom == "yellow":
        score += 1.4
    if style.get("id") == "highlight-box" and feat.get("box_bg"):
        score += 1.5
    if style.get("id") in ("serif-word-whisper", "clean-white", "minimal-caps", "podcast-bold", "documentary-serif", "soft-shadow") and not feat.get("upper"):
        score += 0.5
    if hue_mode in ("kinetic", "underline") and not feat.get("box_bg"):
        score -= 0.6
    return score


def match_caption_style(features: Dict[str, Any]) -> Dict[str, Any]:
    scored = []
    for st in cs.STYLES:
        scored.append((_score_style(st, features), st))
    scored.sort(key=lambda x: -x[0])
    top = scored[0]
    top_s, top_st = top
    # Normalise roughly: 14-16 is a strong match, below 8 is weak.
    match_pct = int(max(38, min(94, round(38 + (top_s - 4.0) * 4.4))))
    margin = top_s - (scored[1][0] if len(scored) > 1 else 0.0)
    conf = "high" if (match_pct >= 76 and margin >= 2.5) else ("medium" if match_pct >= 60 else "low")
    alts = []
    for s, st in scored[1:5]:
        pct = int(max(30, min(90, round(30 + (s - 2.0) * 4.2))))
        alts.append({"id": st["id"], "name": st["name"], "category": st.get("category"), "match_pct": pct})
    return {
        "detected": True,
        "style_id": top_st["id"], "style_name": top_st["name"],
        "style_category": top_st.get("category"), "style_blurb": top_st.get("blurb"),
        "match_pct": match_pct, "confidence": conf, "score": round(top_s, 2),
        "alternatives": alts, "features": features,
        "note": "Best guess from the size, position, colours and pace of the on-screen text - check it against the Style Studio previews.",
    }


# --------------------------------------------------------------------------
# Report assembly
# --------------------------------------------------------------------------

def analyze(media: Any, duration: float, fps: float = 30.0, ocr_fps: float = 2.0,
            progress=None, skip: bool = False) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Run OCR + style guess. Returns (text_block, ocr_meta) for the recipe."""
    block: Dict[str, Any] = {
        "ocr_status": "skipped", "note": "", "engine": "RapidOCR (local)" if ocr_available() else "",
        "tracks": [], "captions": {"detected": False}, "all_text": [], "text_seconds": 0.0, "text_share_pct": 0.0,
    }
    if skip:
        block["note"] = "Text detection was turned off for this run."
        return block, {"samples": [], "step_sec": 0.5}
    if not ocr_available():
        block["ocr_status"] = "unavailable"
        block["note"] = "RapidOCR is not installed, so on-screen text was not read. Install it with: pip install rapidocr-onnxruntime"
        return block, {"samples": [], "step_sec": 0.5}
    res = scan_video(media, ocr_fps=ocr_fps, progress=progress)
    block["ocr_status"] = res["status"]
    block["note"] = res.get("note") or ""
    if res["status"] != "done":
        return block, {"samples": [], "step_sec": 0.5}
    step = float(res.get("step_sec") or (1.0 / max(0.1, ocr_fps)))
    tracks = build_tracks(res["samples"], duration, step_sec=step)
    block["tracks"] = tracks
    # Union of on-screen text time.
    intervals = sorted((t["start"], t["end"]) for t in tracks if t["role"] not in ("handle",))
    merged: List[List[float]] = []
    for s, e in intervals:
        if merged and s <= merged[-1][1] + 0.05:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    text_sec = sum(e - s for s, e in merged)
    block["text_seconds"] = round(text_sec, 2)
    block["text_share_pct"] = round(100.0 * text_sec / max(0.1, duration), 1)
    seen, all_text = set(), []
    for tr in tracks:
        for tx in tr.get("texts") or [tr.get("text")]:
            k = _norm_key(tx)
            if tx and k not in seen:
                seen.add(k)
                all_text.append(tx)
    block["all_text"] = all_text[:200]
    feat = caption_features(tracks)
    if feat:
        block["captions"] = match_caption_style(feat)
    else:
        block["captions"] = {"detected": False}
    meta = {"samples": [{"t": s["t"], "items": len(s.get("items") or [])} for s in res["samples"]], "step_sec": step}
    return block, meta


# --------------------------------------------------------------------------
# Caption file for the draft / Resolve subtitle track
# --------------------------------------------------------------------------

def cues_from_tracks(tracks: List[Dict[str, Any]], duration: float) -> List[Dict[str, Any]]:
    """Turn caption-like OCR tracks into SRT cues (one per text change)."""
    cues: List[Dict[str, Any]] = []
    caps = _caption_tracks(tracks or [])
    for tr in caps:
        texts = [t for t in (tr.get("texts") or []) if t]
        if not texts:
            continue
        start, end = float(tr.get("start") or 0.0), min(float(duration), float(tr.get("end") or 0.0))
        if end <= start:
            continue
        # Split the track's live window across its distinct text changes.
        span = (end - start) / float(len(texts))
        for i, tx in enumerate(texts):
            a, b = start + i * span, start + (i + 1) * span
            if b - a < 0.08:
                continue
            cues.append({"start": round(a, 3), "end": round(b, 3), "text": tx})
    cues.sort(key=lambda c: (c["start"], c["end"]))
    # Resolve overlaps: trim the earlier cue at the next cue's start.
    cleaned: List[Dict[str, Any]] = []
    for c in cues:
        if cleaned and c["start"] < cleaned[-1]["end"]:
            prev = cleaned[-1]
            if c["start"] - prev["start"] < 0.2:
                # Same instant duplicate line: merge the text.
                if c["text"] not in prev["text"]:
                    prev["text"] = (prev["text"] + " " + c["text"]).strip()
                prev["end"] = max(prev["end"], c["end"])
                continue
            prev["end"] = round(c["start"], 3)
        cleaned.append(dict(c))
    return [c for c in cleaned if c["end"] - c["start"] >= 0.08]


def cues_from_segments(segments: List[Dict[str, Any]], duration: float) -> List[Dict[str, Any]]:
    cues: List[Dict[str, Any]] = []
    for seg in segments or []:
        a, b = max(0.0, float(seg.get("start") or 0.0)), min(float(duration), float(seg.get("end") or 0.0))
        tx = clean_ocr_text(seg.get("text"))
        if tx and b - a >= 0.1:
            cues.append({"start": round(a, 3), "end": round(b, 3), "text": tx})
    return cues


def write_srt(cues: List[Dict[str, Any]], path) -> Any:
    from pathlib import Path
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines: List[str] = []
    for i, c in enumerate(cues, start=1):
        lines.append(str(i))
        lines.append("%s --> %s" % (formats.format_srt_time(c["start"]), formats.format_srt_time(c["end"])))
        lines.append(str(c.get("text") or "").strip())
        lines.append("")
    p.write_text("\n".join(lines), encoding="utf-8")
    return p
