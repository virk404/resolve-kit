"""Auto-reframe: face tracking -> smoothed crop path -> 9:16 / 1:1 renders.

Magic Mask / Smart Reframe are Studio-only; this is the free local substitute:
OpenCV detects the dominant face per sampled frame, the path is smoothed with
an EMA and rendered as a single ffmpeg crop expression (linear interpolation
between keyframes). No faces found -> stable center crop.
"""

from __future__ import annotations

import json
import math
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import config as cfgmod, previews, proc
from . import audio as audio_mod


def _require_cv2():
    try:
        import cv2  # type: ignore
    except ImportError:
        raise RuntimeError("opencv-python is not installed: run  python -m pip install opencv-python")
    if not hasattr(cv2, "CascadeClassifier") or not hasattr(cv2, "data"):
        raise RuntimeError(
            "OpenCV %s has no Haar CascadeClassifier - install opencv-python 4.x "
            "(pip install \"opencv-python<5\") for face tracking"
            % getattr(cv2, "__version__", "?")
        )
    return cv2


def detect_face_centers_ex(media, sample_fps: float = 2.0, min_size: int = 60,
                           max_seconds: Optional[float] = None,
                           max_samples: Optional[int] = None,
                           downscale: Optional[int] = None) -> Tuple[List[Tuple[float, float]], bool]:
    """Like detect_face_centers, but also reports whether any face was ever found.

    Optional limits keep the crop-preview strip fast on long clips.
    """
    cv2 = _require_cv2()
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    cap = cv2.VideoCapture(str(media))
    if not cap.isOpened():
        raise RuntimeError("OpenCV could not open video: %s" % media)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    step = max(1, int(round(fps / max(0.5, sample_fps))))
    centers: List[Tuple[float, float]] = []
    last_cx = 0.5
    found_any = False
    idx = 0
    while True:
        if max_seconds is not None and (idx / fps) > float(max_seconds):
            break
        if max_samples is not None and len(centers) >= int(max_samples):
            break
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if not ok or (total_frames and idx >= total_frames):
            break
        min_px = min_size
        if downscale and frame.shape[1] > int(downscale):
            scale = float(downscale) / float(frame.shape[1])
            frame = cv2.resize(frame, (int(downscale), max(2, int(round(frame.shape[0] * scale)))))
            min_px = max(24, int(round(min_size * scale)))
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = cascade.detectMultiScale(gray, 1.15, 4, minSize=(min_px, min_px))
        if isinstance(faces, tuple) or faces is None or len(faces) == 0:
            cx = last_cx  # hold position through gaps
        else:
            # dominant = largest area
            x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
            cx = (x + w / 2.0) / float(frame.shape[1])
            last_cx = cx
            found_any = True
        centers.append((idx / fps, round(cx, 4)))
        idx += step
    cap.release()
    return centers, found_any


def detect_face_centers(media, sample_fps: float = 2.0, min_size: int = 60) -> List[Tuple[float, float]]:
    """Sample frames and return [(t, center_x_normalized_0_1), ...] of the dominant face."""
    return detect_face_centers_ex(media, sample_fps=sample_fps, min_size=min_size)[0]


def smooth_centers(centers: List[Tuple[float, float]], smoothing: float = 0.85,
                   max_keys: int = 240) -> List[Tuple[float, float]]:
    """EMA-smooth the normalized path and simplify to <= max_keys keyframes."""
    if not centers:
        return []
    smoothed = []
    state = centers[0][1]
    for t, x in centers:
        state = smoothing * state + (1 - smoothing) * x
        smoothed.append((t, round(state, 4)))
    # simplify: drop points collinear within tolerance (Douglas-Peucker lite)
    tol = 0.004
    simple = [smoothed[0]]
    for i in range(1, len(smoothed) - 1):
        t0, x0 = simple[-1]
        t1, x1 = smoothed[i]
        t2, x2 = smoothed[i + 1]
        span = max(1e-6, t2 - t0)
        expected = x0 + (x2 - x0) * (t1 - t0) / span
        if abs(x1 - expected) > tol:
            simple.append(smoothed[i])
    simple.append(smoothed[-1])
    # thin if still too many
    if len(simple) > max_keys:
        keep_every = math.ceil(len(simple) / max_keys)
        simple = simple[::keep_every]
        if simple[-1] != smoothed[-1]:
            simple.append(smoothed[-1])
    return simple


def _crop_x_expr(keys: List[Tuple[float, float]]) -> float:
    """Constant x when the path is basically static."""
    if len(keys) < 2:
        return keys[0][1] if keys else 0.5
    return (max(x for _, x in keys) - min(x for _, x in keys))


def build_crop_expr(keys: List[Tuple[float, float]], iw: int, crop_w: int) -> str:
    """ffmpeg crop x= expression with linear interpolation between keyframes.

    keys: [(t_sec, x_normalized_0_1)] sorted by time.
    """
    if not keys:
        keys = [(0.0, 0.5)]
    px = [max(0, min(int(round(xn * iw - crop_w / 2.0)), iw - crop_w)) for _, xn in keys]
    if len(keys) == 1 or max(px) - min(px) <= 1:
        return "%d" % px[0]
    parts = ["%d" % px[0]]
    for (t0, _), (t1, _), x0, x1 in zip(keys, keys[1:], px, px[1:]):
        dur = max(0.05, t1 - t0)
        delta = x1 - x0
        if abs(delta) < 0.5:
            continue
        parts.append(
            "+(%.2f)*min(max((t-%.3f)/%.3f,0),1)" % (delta, t0, dur)
        )
    expr = "".join(parts)
    return "min(max(%s,0),%d)" % (expr, iw - crop_w)


def even(n: float) -> int:
    return int(n // 2 * 2)


def render_vertical(media, out, aspect: Tuple[int, int] = (9, 16),
                    keys: Optional[List[Tuple[float, float]]] = None,
                    out_w: int = 1080, extra_vf: str = "", cfg: Optional[Dict] = None) -> Path:
    """Crop horizontally (face-tracked or center) and scale to the target aspect."""
    cfg = cfg or cfgmod.load_config()
    rc = cfg.get("reframe", {})
    media = Path(media)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    iw, ih = audio_mod.probe_size(media)
    ar_w, ar_h = aspect
    crop_w = even(ih * ar_w / ar_h)
    crop_w = min(crop_w, iw)
    if keys is None:
        detect = rc.get("detect", True)
        if detect:
            try:
                centers = detect_face_centers(
                    media, sample_fps=float(rc.get("sample_fps", 2.0)),
                    min_size=int(rc.get("face_min_size", 60)),
                )
                keys = smooth_centers(centers, float(rc.get("smoothing", 0.85)))
            except RuntimeError as exc:
                print("[kit] %s (falling back to center crop)" % exc)
                keys = []
        else:
            keys = []
    if not keys:
        keys = [(0.0, 0.5)]
    x_expr = build_crop_expr(keys, iw, crop_w)
    out_h = even(out_w * ar_h / ar_w)
    vf = (
        "crop=%d:ih:x='%s':y=0,scale=%d:%d:flags=lanczos,setsar=1%s"
        % (crop_w, x_expr, out_w, out_h, ("," + extra_vf) if extra_vf else "")
    )
    proc.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(media), "-vf", vf,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k",
        str(out),
    ])
    return out


def render_pip(gameplay, facecam, out, pip_width: int = 400,
               aspect: Tuple[int, int] = (9, 16), out_w: int = 1080,
               cfg: Optional[Dict] = None) -> Path:
    """Vertical gameplay with a facecam PiP in the lower-right corner."""
    cfg = cfg or cfgmod.load_config()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    iw, ih = audio_mod.probe_size(gameplay)
    crop_w = min(even(ih * aspect[0] / aspect[1]), iw)
    out_h = even(out_w * aspect[1] / aspect[0])
    fc_h = even(pip_width * 3 / 4)  # 4:3 facecam
    fc = (
        "[1:v]scale=%d:%d:flags=lanczos,setsar=1[fg];"
        "[0:v]crop=%d:ih:x=0:y=0,scale=%d:%d:flags=lanczos,setsar=1[bg];"
        "[bg][fg]overlay=x=W-w-70:y=H-h-70"
        % (pip_width, fc_h, crop_w, out_w, out_h)
    )
    proc.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(gameplay), "-i", str(facecam),
        "-filter_complex", fc,
        "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k",
        "-shortest", str(out),
    ])
    return out


def safe_area_preview(media, out) -> Path:
    """Burn in 9:16 + title-safe guides to check nothing important gets cropped."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    iw, ih = audio_mod.probe_size(media)
    v_crop_w = even(ih * 9 / 16)
    left = (iw - v_crop_w) / 2
    vf = (
        "drawbox=x=%.0f:y=0:w=%.0f:h=ih:color=red@0.4:t=4,"
        "drawbox=x=%.0f:y=%.0f:w=%.0f:h=%.0f:color=yellow@0.3:t=3"
        % (left, v_crop_w,
           iw * 0.05, ih * 0.08, iw * 0.9, ih * 0.84)
    )
    proc.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(media), "-vf", vf, "-t", "10",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-an",
        str(out),
    ])
    return out


# --------------------------------------------------------------------------
# Crop preview strips (Phase 3): 9:16 / 1:1 face-tracked crops + PiP layout
# --------------------------------------------------------------------------

PREVIEW_TILE_H = 240
PREVIEW_FRACTIONS = (0.12, 0.37, 0.62, 0.87)
PREVIEW_MAX_SECONDS = 90.0
PREVIEW_MAX_SAMPLES = 180


def _fmt_ts(t: float) -> str:
    t = max(0.0, float(t))
    m = int(t // 60)
    s = t - m * 60
    return "%d:%04.1f" % (m, s)


def _x_at(keys: List[Tuple[float, float]], t: float) -> float:
    """Linear interpolation of the smoothed crop path at time t."""
    if not keys:
        return 0.5
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, x0), (t1, x1) in zip(keys, keys[1:]):
        if t <= t1:
            if t1 - t0 <= 1e-6:
                return x1
            f = max(0.0, min(1.0, (t - t0) / (t1 - t0)))
            return x0 + (x1 - x0) * f
    return keys[-1][1]


def _preview_font(size: int = 12):
    from PIL import ImageFont
    for name in ("segoeui.ttf", "arial.ttf"):
        p = Path("C:/Windows/Fonts") / name
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except Exception:
                pass
    try:
        return ImageFont.load_default()
    except Exception:
        return None


def _compose_strip(tile_paths: List[Path], labels: List[str], out_path: Path) -> Tuple[int, int]:
    """Join tile JPEGs horizontally on a graphite strip with small timestamp badges."""
    from PIL import Image, ImageDraw
    imgs = [Image.open(p).convert("RGB") for p in tile_paths]
    if not imgs:
        raise ValueError("No preview tiles were rendered")
    w, h = imgs[0].size
    gap, pad, bg = 8, 8, (15, 16, 19)
    W = pad * 2 + len(imgs) * w + (len(imgs) - 1) * gap
    H = pad * 2 + h
    strip = Image.new("RGB", (W, H), bg)
    draw = ImageDraw.Draw(strip)
    font = _preview_font(12)
    for i, (img, label) in enumerate(zip(imgs, labels)):
        x = pad + i * (w + gap)
        y = pad
        strip.paste(img, (x, y))
        if label and font is not None:
            try:
                box = draw.textbbox((0, 0), label, font=font)
                tw, th = box[2] - box[0], box[3] - box[1]
            except Exception:
                tw, th = len(label) * 7, 12
            bx, by = x + 6, y + h - th - 13
            draw.rounded_rectangle([(bx, by), (bx + tw + 10, by + th + 8)], radius=4, fill=(10, 11, 13))
            draw.text((bx + 5, by + 3), label, font=font, fill=(236, 238, 241))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    strip.save(out_path, quality=88)
    return strip.size


def _render_aspect_strip(src: Path, aspect: Tuple[int, int], keys: List[Tuple[float, float]],
                         times: List[float], out_path: Path, tiles_dir: Path) -> Tuple[int, int]:
    iw, ih = audio_mod.probe_size(src)
    aw, ah = aspect
    crop_w = min(even(ih * aw / ah), iw)
    tile_h = PREVIEW_TILE_H
    tile_w = even(tile_h * aw / ah)
    tiles = []
    labels = []
    tag = "aspect_%dx%d" % (aw, ah)
    for i, t in enumerate(times):
        cx = int(round(_x_at(keys, t) * iw - crop_w / 2.0))
        cx = max(0, min(iw - crop_w, cx))
        tp = tiles_dir / ("%s_%02d.jpg" % (tag, i))
        vf = "crop=%d:%d:%d:0,scale=%d:%d:flags=lanczos" % (crop_w, ih, cx, tile_w, tile_h)
        previews.grab_still(src, t, tp, vf=vf)
        tiles.append(tp)
        labels.append(_fmt_ts(t))
    return _compose_strip(tiles, labels, out_path)


def _render_pip_strip(src: Path, cam: Optional[Path], times: List[float], out_path: Path,
                      tiles_dir: Path, pip_width: int = 400) -> Tuple[int, int]:
    """9:16 gameplay crop (left edge, like render_pip) with the facecam slot bottom-right."""
    from PIL import Image, ImageDraw
    iw, ih = audio_mod.probe_size(src)
    aw, ah = 9, 16
    crop_w = min(even(ih * aw / ah), iw)
    tile_h = PREVIEW_TILE_H
    tile_w = even(tile_h * aw / ah)
    fc_w = max(12, int(round(tile_w * float(pip_width) / 1080.0)))
    fc_h = max(9, int(round(fc_w * 3.0 / 4.0)))
    margin = max(3, int(round(70.0 * tile_w / 1080.0)))
    cam_dur = audio_mod.probe_duration(cam) if cam is not None else 0.0
    tiles = []
    labels = []
    for i, t in enumerate(times):
        gp = tiles_dir / ("pip_bg_%02d.jpg" % i)
        vf = "crop=%d:%d:0:0,scale=%d:%d:flags=lanczos" % (crop_w, ih, tile_w, tile_h)
        previews.grab_still(src, t, gp, vf=vf)
        img = Image.open(gp).convert("RGB")
        x0 = tile_w - fc_w - margin
        y0 = tile_h - fc_h - margin
        if cam is not None and cam.exists():
            ct = max(0.0, min(max(0.0, cam_dur - 0.05), t))
            cp = tiles_dir / ("pip_cam_%02d.jpg" % i)
            previews.grab_still(cam, ct, cp, vf="scale=%d:%d:flags=lanczos" % (fc_w, fc_h))
            cam_img = Image.open(cp).convert("RGB")
            img.paste(cam_img, (x0, y0))
            d = ImageDraw.Draw(img)
            d.rectangle([(x0, y0), (x0 + fc_w - 1, y0 + fc_h - 1)], outline=(15, 16, 19), width=1)
        else:
            d = ImageDraw.Draw(img)
            d.rounded_rectangle([(x0, y0), (x0 + fc_w - 1, y0 + fc_h - 1)], radius=3,
                                fill=(26, 28, 33), outline=(120, 126, 136), width=1)
            f = _preview_font(10)
            if f is not None:
                txt = "cam"
                try:
                    bb = d.textbbox((0, 0), txt, font=f)
                    tw, th = bb[2] - bb[0], bb[3] - bb[1]
                except Exception:
                    tw, th = 18, 10
                d.text((x0 + (fc_w - tw) / 2.0, y0 + (fc_h - th) / 2.0 - 1), txt, font=f, fill=(190, 195, 203))
        op = tiles_dir / ("pip_tile_%02d.jpg" % i)
        img.save(op, quality=90)
        tiles.append(op)
        labels.append(_fmt_ts(t))
    return _compose_strip(tiles, labels, out_path)


def preview_request(media, pip=None, detect: bool = True, cfg: Optional[Dict] = None,
                    tile_h: int = PREVIEW_TILE_H) -> Dict:
    """Build (or reuse) crop-preview strips for 9:16, 1:1 and the PiP layout.

    Returns metadata with local ``path`` entries; the server adds browser URLs.
    """
    src = Path(media)
    if not src.is_file():
        raise FileNotFoundError("Source clip not found: %s" % src)
    if src.suffix.lower() not in previews.VIDEO_EXTS:
        raise ValueError("Crop preview needs a video file: %s" % src.name)
    cam = Path(pip) if pip else None
    if cam is not None and not cam.is_file():
        raise FileNotFoundError("Facecam clip not found: %s" % cam)
    cfg = cfg or cfgmod.load_config()
    rc = cfg.get("reframe", {})
    sample_fps = float(rc.get("sample_fps", 2.0))
    smoothing = float(rc.get("smoothing", 0.85))
    min_size = int(rc.get("face_min_size", 60))
    pip_width = int(rc.get("pip_width", 400))
    detect = bool(detect)
    key = previews.sha1_key(
        "reframe-preview-v2", previews.file_sig(src),
        previews.file_sig(cam) if cam is not None else "no-cam",
        "1" if detect else "0", sample_fps, smoothing, min_size, pip_width, int(tile_h),
    )
    outdir = cfgmod.state_subdir(cfg, "variants") / "preview" / key
    outdir.mkdir(parents=True, exist_ok=True)
    meta_path = outdir / "meta.json"
    if meta_path.exists():
        try:
            cached = json.loads(meta_path.read_text(encoding="utf-8"))
            if all((outdir / s["filename"]).is_file() for s in cached.get("strips", [])):
                for s in cached["strips"]:
                    s["path"] = str(outdir / s["filename"])
                return cached
        except Exception:
            pass

    duration = audio_mod.probe_duration(src)
    if duration <= 0:
        raise ValueError("Could not read the clip duration: %s" % src)
    centers: List[Tuple[float, float]] = []
    found = False
    if detect:
        try:
            centers, found = detect_face_centers_ex(
                src, sample_fps=sample_fps, min_size=min_size,
                max_seconds=PREVIEW_MAX_SECONDS, max_samples=PREVIEW_MAX_SAMPLES,
                downscale=480,
            )
            keys = smooth_centers(centers, smoothing)
        except RuntimeError as exc:
            print("[kit] %s (preview falls back to center crop)" % exc)
            centers, found, keys = [], False, []
    else:
        keys = []
    if not keys:
        keys = [(0.0, 0.5)]
    tracked_sec = keys[-1][0] if len(keys) > 1 else duration
    span = max(0.5, min(duration, tracked_sec if tracked_sec > 0 else duration))
    times = []
    for frac in PREVIEW_FRACTIONS:
        t = round(max(0.0, min(duration - 0.05, span * frac)), 2)
        if t not in times:
            times.append(t)
    if not times:
        times = [0.0]

    tiles_dir = outdir / "tiles"
    tiles_dir.mkdir(parents=True, exist_ok=True)
    strips = []
    try:
        w, h = _render_aspect_strip(src, (9, 16), keys, times, outdir / "strip_9x16.jpg", tiles_dir)
        strips.append({"id": "9:16", "label": "9:16", "sublabel": "Reels · Shorts · TikTok",
                       "filename": "strip_9x16.jpg", "w": w, "h": h})
        w, h = _render_aspect_strip(src, (1, 1), keys, times, outdir / "strip_1x1.jpg", tiles_dir)
        strips.append({"id": "1:1", "label": "1:1", "sublabel": "Square feed post",
                       "filename": "strip_1x1.jpg", "w": w, "h": h})
        w, h = _render_pip_strip(src, cam, times, outdir / "strip_pip.jpg", tiles_dir, pip_width=pip_width)
        strips.append({"id": "pip", "label": "PiP", "sublabel": "Facecam over gameplay (9:16)",
                       "filename": "strip_pip.jpg", "w": w, "h": h, "with_cam": cam is not None})
    finally:
        shutil.rmtree(tiles_dir, ignore_errors=True)

    meta = {
        "key": key,
        "duration": round(duration, 3),
        "tracked_sec": round(span, 2),
        "limited": bool(detect and duration > PREVIEW_MAX_SECONDS),
        "face_found": bool(found),
        "detect": detect,
        "samples": len(centers),
        "times": times,
        "strips": strips,
        "source": str(src),
        "pip": str(cam) if cam is not None else None,
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    for s in meta["strips"]:
        s["path"] = str(outdir / s["filename"])
    return meta
