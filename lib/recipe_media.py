"""Reel Recipe - media probing, frame grabs, colour stats, palettes, contact sheets."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import proc

VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mts", ".m2ts"}
AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}
MEDIA_EXTS = VIDEO_EXTS | AUDIO_EXTS


def _parse_rate(raw: Any) -> Optional[float]:
    s = str(raw or "").strip()
    if not s:
        return None
    if "/" in s:
        a, b = s.split("/", 1)
        try:
            if float(b) > 0 and float(a) > 0:
                return float(a) / float(b)
        except ValueError:
            return None
        return None
    try:
        v = float(s)
        return v if v > 0 else None
    except ValueError:
        return None


def aspect_label(width: int, height: int) -> Tuple[str, str]:
    """Return (ratio text like '9:16', orientation)."""
    if width <= 0 or height <= 0:
        return ("", "")
    g = math.gcd(int(width), int(height))
    a, b = int(width) // g, int(height) // g
    # Snap common ratios to friendly names.
    r = width / float(height)
    common = [(16 / 9, "16:9"), (9 / 16, "9:16"), (4 / 5, "4:5"), (5 / 4, "5:4"), (1, "1:1"),
              (4 / 3, "4:3"), (3 / 4, "3:4"), (2.39, "2.39:1"), (2 / 1, "2:1"), (3 / 2, "3:2"),
              (9 / 4, "9:4"), (4 / 9, "4:9")]
    label = "%d:%d" % (a, b) if a <= 32 and b <= 32 else "%.2f:1" % r
    for val, name in common:
        if abs(r - val) <= 0.02:
            label = name
            break
    orient = "vertical" if r < 0.92 else ("square" if r <= 1.08 else "landscape")
    return label, orient


def probe(path: Any) -> Dict[str, Any]:
    """ffprobe a media file into a compact info dict."""
    p = Path(str(path))
    if not p.is_file():
        raise FileNotFoundError("File not found: %s" % p)
    data: Dict[str, Any] = {}
    try:
        raw = proc.run_text([
            "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(p),
        ], timeout=60)
        data = json.loads(raw[raw.find("{"):]) if "{" in raw else {}
    except Exception:
        data = {}
    streams = data.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"
              and not (s.get("disposition") or {}).get("attached_pic")), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if v is None:
        raise ValueError("No video stream found in %s" % p.name)
    fmt = data.get("format") or {}
    fps = _parse_rate(v.get("avg_frame_rate")) or _parse_rate(v.get("r_frame_rate")) or 30.0
    rate_raw = str(v.get("avg_frame_rate") or "")
    if _parse_rate(rate_raw) is None or rate_raw in ("0/0", ""):
        rate_raw = str(v.get("r_frame_rate") or "30/1")
    dur = 0.0
    for cand in (v.get("duration"), fmt.get("duration")):
        try:
            if cand is not None and float(cand) > 0:
                dur = float(cand)
                break
        except (TypeError, ValueError):
            continue
    width, height = int(v.get("width") or 0), int(v.get("height") or 0)
    # Respect rotation metadata (phone reels): swap reported size when rotated 90/270.
    rot = 0
    try:
        for sd in v.get("side_data_list") or []:
            if "rotation" in sd:
                rot = int(float(sd.get("rotation") or 0))
        if not rot and (v.get("tags") or {}).get("rotate"):
            rot = int(float(v["tags"]["rotate"]))
    except Exception:
        rot = 0
    if abs(rot) % 180 == 90:
        width, height = height, width
    aspect, orient = aspect_label(width, height)
    try:
        size = int(fmt.get("size") or p.stat().st_size)
    except (TypeError, ValueError, OSError):
        size = 0
    try:
        bit_rate = int(fmt.get("bit_rate") or 0)
    except (TypeError, ValueError):
        bit_rate = 0
    return {
        "path": str(p), "name": p.name, "bytes": size,
        "width": width, "height": height, "fps": round(fps, 3), "fps_rational": rate_raw if _parse_rate(rate_raw) else "30/1",
        "duration": round(dur, 3), "aspect": aspect, "orientation": orient, "rotation": rot,
        "video_codec": str(v.get("codec_name") or ""), "pix_fmt": str(v.get("pix_fmt") or ""),
        "has_audio": a is not None, "audio_codec": str((a or {}).get("codec_name") or ""),
        "audio_channels": int((a or {}).get("channels") or 0), "audio_rate": int((a or {}).get("sample_rate") or 0),
        "bit_rate": bit_rate, "bitrate_kbps": int(round(bit_rate / 1000.0)) if bit_rate else 0,
        "format": str(fmt.get("format_name") or ""), "n_frames": int(round(dur * fps)) if dur else 0,
    }


def frame_at(path: Any, t: float, max_width: int = 480) -> Optional["Any"]:
    """Grab a BGR frame at time t (seconds) with OpenCV."""
    try:
        import cv2
        cap = cv2.VideoCapture(str(path))
        if not cap.isOpened():
            return None
        try:
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(round(float(t) * fps))))
            ok, frame = cap.read()
            if not ok or frame is None:
                cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, float(t) * 1000.0))
                ok, frame = cap.read()
            if not ok or frame is None:
                return None
            h, w = frame.shape[:2]
            if max_width and w > max_width:
                scale = max_width / float(w)
                frame = cv2.resize(frame, (max_width, max(1, int(round(h * scale)))), interpolation=cv2.INTER_AREA)
            return frame
        finally:
            cap.release()
    except Exception:
        return None


def rgb_to_hex(rgb: Sequence[float]) -> str:
    r, g, b = [max(0, min(255, int(round(float(c))))) for c in rgb[:3]]
    return "#%02x%02x%02x" % (r, g, b)


def color_name(rgb: Sequence[float]) -> str:
    """Plain-language name for an RGB colour (for palette swatches)."""
    import colorsys
    r, g, b = [max(0.0, min(255.0, float(c))) / 255.0 for c in rgb[:3]]
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    h *= 360.0
    if v < 0.14:
        return "Black"
    if s < 0.12:
        if v > 0.85:
            return "White"
        if v > 0.6:
            return "Light grey"
        if v > 0.3:
            return "Grey"
        return "Charcoal"
    if s < 0.28 and v > 0.72:
        return "Cream" if h < 70 or h > 330 else "Pale grey"
    if h < 15 or h >= 345:
        return "Red" if v > 0.45 else "Deep red"
    if h < 38:
        return "Orange" if (s > 0.55 and v > 0.75) else ("Warm brown" if v < 0.6 else "Warm sand")
    if h < 52:
        return "Gold" if (v > 0.7 and s > 0.5) else ("Olive" if v < 0.55 else "Yellow")
    if h < 70:
        return "Lime" if v > 0.7 else "Olive green"
    if h < 160:
        return "Green" if v > 0.4 else "Forest green"
    if h < 190:
        return "Teal"
    if h < 205:
        return "Sky blue" if v > 0.65 else "Cyan"
    if h < 250:
        return "Blue" if v > 0.5 else "Deep blue"
    if h < 290:
        return "Purple"
    if h < 330:
        return "Magenta"
    return "Pink"


def frame_color_stats(bgr) -> Dict[str, float]:
    """Colour signature of a BGR frame (values are pixels/255 based)."""
    import numpy as np
    if bgr is None or getattr(bgr, "size", 0) == 0:
        return {}
    b = bgr[..., 0].astype(np.float32) / 255.0
    g = bgr[..., 1].astype(np.float32) / 255.0
    r = bgr[..., 2].astype(np.float32) / 255.0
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


def kmeans_palette(pixels_bgr, k: int = 6) -> List[Dict[str, Any]]:
    """K-means palette from an (N, 3) BGR pixel array; returns hex swatches sorted by weight."""
    try:
        import cv2
        import numpy as np
        px = np.asarray(pixels_bgr, dtype=np.float32)
        if px.ndim != 2 or px.shape[0] < 8:
            return []
        if px.shape[0] > 12000:
            idx = np.linspace(0, px.shape[0] - 1, 12000).astype(np.int32)
            px = px[idx]
        kk = int(max(2, min(k, max(2, len(np.unique(px.round(0), axis=0))))))
        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 24, 1.0)
        _compact, labels, centers = cv2.kmeans(px, kk, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
        counts = np.bincount(labels.flatten(), minlength=kk).astype(np.float64)
        total = counts.sum() or 1.0
        out = []
        for i in np.argsort(-counts):
            b, g, r = [float(c) for c in centers[i]]
            out.append({
                "hex": rgb_to_hex((r, g, b)), "name": color_name((r, g, b)),
                "weight": round(float(counts[i]) / total, 3),
                "rgb": [int(round(r)), int(round(g)), int(round(b))],
            })
        return out
    except Exception:
        return []


def hex_to_rgb(hx: str) -> Tuple[int, int, int]:
    s = str(hx or "").strip().lstrip("#")
    if len(s) != 6:
        return (128, 128, 128)
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return (128, 128, 128)


def save_thumb(frame_bgr, path: Path, max_width: int = 480, quality: int = 82) -> Optional[str]:
    try:
        import cv2
        if frame_bgr is None:
            return None
        img = frame_bgr
        h, w = img.shape[:2]
        if max_width and w > max_width:
            img = cv2.resize(img, (max_width, max(1, int(round(h * max_width / float(w))))), interpolation=cv2.INTER_AREA)
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not cv2.imwrite(str(path), img, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)]):
            return None
        return str(path)
    except Exception:
        return None


def contact_sheet(thumbs: List[Dict[str, Any]], out_path: Path, cols: int = 4, cell_w: int = 250,
                  aspect: float = 9 / 16.0, pad: int = 12) -> Optional[str]:
    """Compose shot thumbnails into one JPEG storyboard with number + timestamp footers."""
    try:
        from PIL import Image, ImageDraw, ImageFont
        items = [t for t in thumbs if t.get("frame") is not None]
        if not items:
            return None
        cols = max(1, min(cols, len(items)))
        rows = int(math.ceil(len(items) / float(cols)))
        cell_h = int(round(cell_w / max(0.2, min(3.0, aspect))))
        label_h = 30
        W = pad + cols * (cell_w + pad)
        H = pad + rows * (cell_h + label_h + pad)
        sheet = Image.new("RGB", (W, H), (14, 16, 19))
        draw = ImageDraw.Draw(sheet)
        try:
            font = ImageFont.load_default(size=15)
        except Exception:
            font = ImageFont.load_default()
        for i, it in enumerate(items):
            r, c = divmod(i, cols)
            x = pad + c * (cell_w + pad)
            y = pad + r * (cell_h + label_h + pad)
            frame = it.get("frame")
            try:
                import cv2
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                im = Image.fromarray(rgb)
                # centre-crop to the cell aspect, then resize
                iw, ih = im.size
                want = cell_w / float(cell_h)
                if iw / float(ih) > want:
                    nw = int(ih * want)
                    im = im.crop(((iw - nw) // 2, 0, (iw + nw) // 2, ih))
                else:
                    nh = int(iw / want)
                    im = im.crop((0, (ih - nh) // 2, iw, (ih + nh) // 2))
                im = im.resize((cell_w, cell_h), Image.LANCZOS)
                sheet.paste(im, (x, y))
            except Exception:
                draw.rectangle([x, y, x + cell_w, y + cell_h], fill=(32, 35, 40))
            label = "%02d  %s" % (int(it.get("index") or i + 1), _tc(it.get("start") or 0.0))
            draw.text((x + 4, y + cell_h + 6), label, fill=(226, 230, 236), font=font)
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(str(out_path), "JPEG", quality=86, optimize=True)
        return str(out_path)
    except Exception:
        return None


def _tc(sec: float) -> str:
    try:
        s = max(0.0, float(sec))
    except (TypeError, ValueError):
        s = 0.0
    m, sec2 = divmod(s, 60.0)
    return "%d:%04.1f" % (int(m), sec2)
