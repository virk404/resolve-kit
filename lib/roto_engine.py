"""SAM 2.1 video-object tracking engine for the resolve-kit Rotoscope tool.

Heavy module: imports torch / sam2 / cv2 lazily and only runs inside the
``cli/roto.py`` job process (never imported by the app server).  The light,
stdlib-only helpers (folders, prompts, project records) live in ``lib/roto.py``.

Pipeline
--------
1. Extract frames (JPEG) for the chosen range with ffmpeg.
2. Run Meta's SAM 2.1 video predictor (CUDA, bf16 autocast, CPU-offloaded state)
   with the user's click / box prompts; forward + reverse from the prompt frame.
3. Optional edge refinement: connected-component clean-up + colour guided
   filter against the source frame (hair/edge-aware soft alpha), per frame.
4. Encode deliverables into the project's ``output/`` folder:
      <name>_roto_alpha.mov    RGBA cutout (QuickTime Animation, lossless alpha)
      <name>_roto_matte.mp4    black/white luma matte
      <name>_roto_preview.mp4  cutout over a neutral background + source audio
      alpha_png/...            optional RGBA PNG sequence
5. Write project.json + latest.json for ``scripts/kit_14_rotoscope.py``.

Everything stays on this machine; models are the open SAM 2.1 checkpoints
stored under ``<roto.dir>/models``.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import shutil
import subprocess
import sys
import time
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from . import config as cfgmod
from . import roto as R

ROOT = Path(__file__).resolve().parent.parent
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MODEL_FALLBACK = ("large", "base_plus", "tiny")


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _ffmpeg() -> str:
    return shutil.which("ffmpeg") or "ffmpeg"


def _ffprobe() -> str:
    return shutil.which("ffprobe") or "ffprobe"


# --------------------------------------------------------------------------
# Probing / frame extraction
# --------------------------------------------------------------------------

def probe_video(path: Any) -> Dict[str, Any]:
    return R.probe_video(path)


def extract_frames(video: Any, frames_dir: Path, start: float = 0.0, end: float = 0.0,
                   fps_str: str = "30", progress: Optional[Callable[[str], None]] = None) -> int:
    """Extract frames (JPEG q2) into frames_dir/000000.jpg ... ; returns frame count."""
    if frames_dir.exists():
        shutil.rmtree(frames_dir, ignore_errors=True)
    frames_dir.mkdir(parents=True, exist_ok=True)
    cmd = [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y"]
    if start and start > 0:
        cmd += ["-ss", "%.3f" % float(start)]
    cmd += ["-i", str(video)]
    if end and end > 0 and end > start:
        cmd += ["-t", "%.3f" % (float(end) - float(start))]
    cmd += ["-an", "-vf", "fps=%s" % fps_str, "-q:v", "2", "-start_number", "0",
            str(frames_dir / "%06d.jpg")]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800, creationflags=CREATE_NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg frame extraction failed: %s" % (r.stderr or "").strip()[-400:])
    count = len(list(frames_dir.glob("*.jpg")))
    if count <= 0:
        raise RuntimeError("No frames extracted - check the clip and time range.")
    return count


# --------------------------------------------------------------------------
# Guided filter edge refinement
# --------------------------------------------------------------------------

def _box(x: np.ndarray, r: int) -> np.ndarray:
    import cv2
    return cv2.boxFilter(x, -1, (2 * r + 1, 2 * r + 1), normalize=True, borderType=cv2.BORDER_REFLECT)


def _inv3_sym(m00, m01, m02, m11, m12, m22):
    """Inverse of a per-pixel symmetric 3x3 matrix given as 6 components."""
    c00 = m11 * m22 - m12 * m12
    c01 = m02 * m12 - m01 * m22
    c02 = m01 * m12 - m02 * m11
    c11 = m00 * m22 - m02 * m02
    c12 = m01 * m02 - m00 * m12
    c22 = m00 * m11 - m01 * m01
    det = m00 * c00 + m01 * c01 + m02 * c02
    det = np.where(np.abs(det) < 1e-12, 1e-12, det)
    return c00 / det, c01 / det, c02 / det, c11 / det, c12 / det, c22 / det


def guided_filter_color(guide_bgr: np.ndarray, src: np.ndarray, radius: int = 5, eps: float = 1e-4) -> np.ndarray:
    """Colour guided filter (He et al.): snaps a soft mask to the guide's RGB edges."""
    I = guide_bgr.astype(np.float32) / 255.0
    p = src.astype(np.float32)
    r = max(1, int(radius))
    Ir, Ig, Ib = I[..., 2], I[..., 1], I[..., 0]
    mIr, mIg, mIb = _box(Ir, r), _box(Ig, r), _box(Ib, r)
    mp = _box(p, r)
    cIrp = _box(Ir * p, r) - mIr * mp
    cIgp = _box(Ig * p, r) - mIg * mp
    cIbp = _box(Ib * p, r) - mIb * mp
    vrr = _box(Ir * Ir, r) - mIr * mIr + eps
    vrg = _box(Ir * Ig, r) - mIr * mIg
    vrb = _box(Ir * Ib, r) - mIr * mIb
    vgg = _box(Ig * Ig, r) - mIg * mIg + eps
    vgb = _box(Ig * Ib, r) - mIg * mIb
    vbb = _box(Ib * Ib, r) - mIb * mIb + eps
    i00, i01, i02, i11, i12, i22 = _inv3_sym(vrr, vrg, vrb, vgg, vgb, vbb)
    ar = i00 * cIrp + i01 * cIgp + i02 * cIbp
    ag = i01 * cIrp + i11 * cIgp + i12 * cIbp
    ab = i02 * cIrp + i12 * cIgp + i22 * cIbp
    b = mp - (ar * mIr + ag * mIg + ab * mIb)
    q = _box(ar * Ir + ag * Ig + ab * Ib, r) + _box(b, r)
    return np.clip(q, 0.0, 1.0)


def clean_components(prob: np.ndarray, threshold: float = 0.5, keep_ratio: float = 0.02) -> np.ndarray:
    """Drop tiny stray blobs: keep connected components >= keep_ratio of the largest."""
    import cv2
    hard = (prob >= threshold).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(hard, connectivity=8)
    if n <= 2:
        return prob
    areas = stats[1:, cv2.CC_STAT_AREA]
    largest = int(areas.max()) if areas.size else 0
    if largest <= 0:
        return prob
    keep = np.zeros(n, dtype=np.uint8)
    for i, a in enumerate(areas, start=1):
        if a >= max(16, int(largest * keep_ratio)):
            keep[i] = 1
    keep_mask = keep[labels]
    if not keep_mask.any():
        return prob
    return prob * keep_mask.astype(np.float32)


def refine_alpha(prob: np.ndarray, frame_bgr: np.ndarray, refine: bool = True) -> np.ndarray:
    """Turn raw SAM 2.1 probability map into the final soft alpha (0..1 float32)."""
    h, w = prob.shape[:2]
    alpha = clean_components(np.clip(prob, 0.0, 1.0))
    if refine:
        radius = max(2, int(round(min(h, w) / 180.0)))
        alpha = guided_filter_color(frame_bgr, alpha, radius=radius, eps=1e-4)
        # keep the core solid and the far background clean after filtering
        alpha = np.clip((alpha - 0.015) / 0.97, 0.0, 1.0)
    return alpha.astype(np.float32)


# --------------------------------------------------------------------------
# Brush refinement (paint add / erase strokes stored on prompt groups)
# --------------------------------------------------------------------------

def rasterize_strokes(strokes: List[Dict[str, Any]], width: int, height: int,
                      label: Optional[int] = None) -> np.ndarray:
    """Rasterise brush strokes into a 0..1 float32 mask (anti-aliased, round caps).

    Coordinates are normalised 0..1; ``size`` is the brush diameter as a fraction of the
    frame width.  Only strokes with ``label`` are drawn when given (1 add / 0 erase).
    """
    import cv2

    w, h = max(1, int(width)), max(1, int(height))
    canvas = np.zeros((h, w), dtype=np.uint8)
    for s in (strokes or []):
        if not isinstance(s, dict):
            continue
        try:
            lab = 1 if int(s.get("label", 1)) == 1 else 0
        except (TypeError, ValueError):
            lab = 1
        if label is not None and lab != int(label):
            continue
        pts = s.get("points") or []
        if not pts:
            continue
        try:
            size = float(s.get("size", R.BRUSH_DEFAULT))
        except (TypeError, ValueError):
            size = R.BRUSH_DEFAULT
        thick = max(1, int(round(max(R.BRUSH_MIN, min(R.BRUSH_MAX, size)) * w)))
        pix = [(int(round(float(p[0]) * (w - 1))), int(round(float(p[1]) * (h - 1)))) for p in pts if len(p) >= 2]
        if not pix:
            continue
        rad = max(1, thick // 2)
        if len(pix) == 1:
            cv2.circle(canvas, pix[0], rad, 255, -1, lineType=cv2.LINE_AA)
        else:
            for a, b in zip(pix, pix[1:]):
                cv2.line(canvas, a, b, 255, thickness=thick, lineType=cv2.LINE_AA)
            for p in (pix[0], pix[-1]):
                cv2.circle(canvas, p, rad, 255, -1, lineType=cv2.LINE_AA)
    return (canvas.astype(np.float32) / 255.0)


def apply_strokes_alpha(alpha: np.ndarray, strokes: List[Dict[str, Any]]) -> np.ndarray:
    """Apply paint (add) / erase brush strokes to a frame's alpha (0..1 float32)."""
    if not strokes:
        return alpha
    h, w = alpha.shape[:2]
    add = rasterize_strokes(strokes, w, h, label=1)
    era = rasterize_strokes(strokes, w, h, label=0)
    out = alpha.astype(np.float32)
    if add.any():
        out = np.maximum(out, add)
    if era.any():
        out = out * (1.0 - era)
    return np.clip(out, 0.0, 1.0).astype(np.float32)


def strokes_binary_mask(strokes: List[Dict[str, Any]], width: int, height: int) -> np.ndarray:
    """Seed mask for SAM 2.1's ``add_new_mask`` (paint minus erase, 0/1 uint8)."""
    base = np.zeros((max(1, int(height)), max(1, int(width))), dtype=np.float32)
    out = apply_strokes_alpha(base, strokes)
    return (out >= 0.5).astype(np.uint8)


def strokes_for_frame(prompts: Dict[str, Any], frame: int, obj: Optional[int] = None) -> List[Dict[str, Any]]:
    """All brush strokes that apply to ``frame`` (frame-local strokes + ``hold`` strokes)."""
    out: List[Dict[str, Any]] = []
    fi = int(frame)
    for g in (prompts.get("groups") or []):
        g_obj = int(g.get("obj") or 0)
        if obj is not None and g_obj != obj:
            continue
        try:
            g_frame = int(g.get("frame") or 0)
        except (TypeError, ValueError):
            g_frame = 0
        for s in (g.get("strokes") or []):
            if s.get("hold") or g_frame == fi:
                out.append(s)
    return out


def _strokes_seed_points(strokes: List[Dict[str, Any]], vw: int, vh: int, limit: int = 12):
    """Fallback point prompts sampled along strokes (older SAM 2 builds without add_new_mask)."""
    pts: List[List[float]] = []
    labs: List[int] = []
    for s in strokes:
        sp = s.get("points") or []
        if not sp:
            continue
        lab = 1 if int(s.get("label", 1)) == 1 else 0
        picks = [sp[0]] if len(sp) == 1 else [sp[0], sp[len(sp) // 2], sp[-1]]
        for p in picks:
            if len(pts) >= limit:
                break
            pts.append([float(p[0]) * vw, float(p[1]) * vh])
            labs.append(lab)
    return pts, labs


# --------------------------------------------------------------------------
# SAM 2.1 tracking
# --------------------------------------------------------------------------

def _is_oom(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return "out of memory" in msg or exc.__class__.__name__ == "OutOfMemoryError"


def _quiet_tqdm() -> None:
    """SAM 2's video predictor writes tqdm bars to stderr; silence them for a clean job console."""
    class _Silent:
        def __init__(self, *a, **k): pass
        def __iter__(self): return iter(())
        def update(self, *a, **k): pass
        def close(self): pass
        def set_description(self, *a, **k): pass
        def set_postfix(self, *a, **k): pass

    def _tqdm(iterable=None, *a, **k):
        return iterable if iterable is not None else _Silent()

    try:
        import warnings
        # The optional SAM 2 CUDA extension (_C) is not built on Windows; the pure
        # PyTorch fallback is used and the warning is harmless noise in the job log.
        warnings.filterwarnings("ignore", message=r".*_C.*")
    except Exception:
        pass
    try:
        import sam2.sam2_video_predictor as _svp
        _svp.tqdm = _tqdm
    except Exception:
        pass
    try:
        import sam2.utils.misc as _smisc
        _smisc.tqdm = _tqdm
    except Exception:
        pass


def _load_predictor(cfg, model_id: str, device: str):
    import torch
    from sam2.build_sam import build_sam2_video_predictor  # type: ignore

    _quiet_tqdm()
    m = R.MODEL_BY_ID[model_id]
    ckpt = R.model_path(cfg, model_id)
    if not ckpt.is_file():
        raise FileNotFoundError(
            "SAM 2.1 checkpoint missing: %s - download it into %s" % (ckpt.name, ckpt.parent))
    kwargs: Dict[str, Any] = {"device": device}
    # Note: the optional `vos_optimized=True` mode turns on torch.compile, which needs
    # Triton (not available on Windows) - keep the standard eager video predictor.
    return build_sam2_video_predictor(m["config"], str(ckpt), **kwargs)


def _prop_kwargs(predictor, start: int, reverse: bool) -> Dict[str, Any]:
    """Build propagate_in_video kwargs across SAM 2 versions (start_frame_num vs start_frame_idx)."""
    import inspect
    try:
        params = inspect.signature(predictor.propagate_in_video).parameters
    except Exception:
        params = {}
    kw: Dict[str, Any] = {"reverse": bool(reverse)}
    if "start_frame_num" in params:
        kw["start_frame_num"] = int(start)
    elif "start_frame_idx" in params:
        kw["start_frame_idx"] = int(start)
    if "tqdm_enabled" in params:
        kw["tqdm_enabled"] = False
    return kw


def _init_state(predictor, frames_dir: Path):
    kwargs = {"video_path": str(frames_dir), "offload_video_to_cpu": True, "offload_state_to_cpu": True}
    try:
        return predictor.init_state(**kwargs)
    except TypeError:
        return predictor.init_state(video_path=str(frames_dir))


def _squeeze_mask(mask_logits) -> np.ndarray:
    """(1, 1, H, W) / (1, H, W) / (H, W) tensor -> 2D float32 numpy array."""
    t = mask_logits
    if hasattr(t, "detach"):
        t = t.detach().float().cpu().numpy()
    arr = np.asarray(t, dtype=np.float32)
    while arr.ndim > 2:
        arr = arr[0]
    return arr


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30.0, 30.0)))


def track_with_model(cfg, model_id: str, device: str, frames_dir: Path, frame_count: int,
                     prompts: Dict[str, Any], masks_dir: Path, refine: bool,
                     width: int, height: int, progress: Callable[[str], None]) -> Dict[str, Any]:
    """Run SAM 2.1 on the extracted frames for every prompted object; returns stats.

    Single-object projects keep the legacy layout (``masks/000000.png`` ...).  With
    several objects each one is tracked under its own ``obj_id`` and written to
    ``masks/obj_<n>/000000.png`` while ``masks/000000.png`` holds the union matte.
    Brush strokes refine the alpha on the frames they were painted on.
    """
    import cv2
    import torch

    masks_dir.mkdir(parents=True, exist_ok=True)
    for old in masks_dir.glob("*.png"):
        old.unlink()
    for old_dir in masks_dir.glob("obj_*"):
        if old_dir.is_dir():
            shutil.rmtree(old_dir, ignore_errors=True)
    predictor = _load_predictor(cfg, model_id, device)
    state = _init_state(predictor, frames_dir)
    n_frames = int(state.get("num_frames") or frame_count)
    vh = int(state.get("video_height") or height)
    vw = int(state.get("video_width") or width)

    groups = [g for g in (prompts.get("groups") or [])
              if g.get("points") or g.get("box") or g.get("strokes")]
    if not groups:
        raise ValueError("No prompts - click the subject (or draw a box) on the frame first.")
    for g in groups:
        g["frame"] = max(0, min(n_frames - 1, int(g.get("frame") or 0)))
    obj_ids = sorted({int(g.get("obj") or 0) for g in groups})
    n_obj = len(obj_ids)
    multi = n_obj > 1
    oid_to_sam = {oid: i + 1 for i, oid in enumerate(obj_ids)}
    sam_to_oid = {v: k for k, v in oid_to_sam.items()}
    first_frame = min(g["frame"] for g in groups)

    def add_prompt(g: Dict[str, Any]) -> None:
        oid = int(g.get("obj") or 0)
        sam_id = oid_to_sam[oid]
        frame_idx = g["frame"]
        pts = [[float(p["x"]) * vw, float(p["y"]) * vh] for p in g.get("points") or []]
        labs = [int(p.get("label", 1)) for p in g.get("points") or []]
        box = g.get("box")
        box_px = [float(box[0]) * vw, float(box[1]) * vh, float(box[2]) * vw, float(box[3]) * vh] if box else None
        strokes = g.get("strokes") or []
        if not pts and not box_px and strokes:
            seeded = False
            if hasattr(predictor, "add_new_mask"):
                try:
                    seed = strokes_binary_mask(strokes, vw, vh)
                    if seed.any():
                        predictor.add_new_mask(state, frame_idx, sam_id, seed.astype(bool))
                        seeded = True
                except Exception:
                    seeded = False
            if not seeded:
                pts, labs = _strokes_seed_points(strokes, vw, vh)
        if pts or box_px:
            kw: Dict[str, Any] = {"inference_state": state, "frame_idx": frame_idx, "obj_id": sam_id}
            if pts:
                kw["points"] = np.asarray(pts, dtype=np.float32)
                kw["labels"] = np.asarray(labs, dtype=np.int32)
            if box_px:
                kw["box"] = np.asarray(box_px, dtype=np.float32)
            predictor.add_new_points_or_box(**kw)

    for g in groups:
        add_prompt(g)
    progress("[kit] Prompts: %s · %d object%s · prompt frame %d" % (
        R.prompt_summary(prompts), n_obj, "" if n_obj == 1 else "s", first_frame))

    local_strokes: Dict[Tuple[int, int], List[Dict[str, Any]]] = {}
    hold_strokes: Dict[int, List[Dict[str, Any]]] = {}
    for g in groups:
        oid = int(g.get("obj") or 0)
        for s in (g.get("strokes") or []):
            if s.get("hold"):
                hold_strokes.setdefault(oid, []).append(s)
            else:
                local_strokes.setdefault((oid, int(g["frame"])), []).append(s)

    obj_mask_dirs: Dict[int, Path] = {}
    if multi:
        for i, oid in enumerate(obj_ids):
            d = masks_dir / ("obj_%d" % i)
            d.mkdir(parents=True, exist_ok=True)
            obj_mask_dirs[oid] = d

    seen: Dict[int, float] = {}
    t0 = time.time()
    last_report = 0.0

    def write_union(fi: int) -> None:
        union = None
        for oid in obj_ids:
            m = cv2.imread(str(obj_mask_dirs[oid] / ("%06d.png" % fi)), cv2.IMREAD_GRAYSCALE)
            if m is None:
                continue
            union = m if union is None else np.maximum(union, m)
        if union is None:
            union = np.zeros((vh, vw), dtype=np.uint8)
        cv2.imwrite(str(masks_dir / ("%06d.png" % fi)), union)

    def consume(frame_idx: int, ret_obj_ids, mask_logits) -> None:
        nonlocal last_report
        fi = int(frame_idx)
        t = mask_logits
        if hasattr(t, "detach"):
            t = t.detach().float().cpu().numpy()
        arr = np.asarray(t, dtype=np.float32)
        if arr.ndim >= 3:
            arr = arr.reshape((-1, arr.shape[-2], arr.shape[-1]))
        else:
            arr = arr.reshape((1, arr.shape[-2], arr.shape[-1]))
        try:
            ret_ids = [int(x) for x in ret_obj_ids]
        except TypeError:
            ret_ids = sorted(sam_to_oid)
        if not ret_ids:
            ret_ids = sorted(sam_to_oid)
        frame = None
        for k, sid in enumerate(ret_ids):
            oid = sam_to_oid.get(sid)
            if oid is None or k >= arr.shape[0]:
                continue
            logits = arr[k]
            if logits.ndim == 3 and logits.shape[0] == 1:
                logits = logits[0]
            prob = _sigmoid(logits)
            if frame is None:
                frame_path = frames_dir / ("%06d.jpg" % fi)
                frame = cv2.imread(str(frame_path), cv2.IMREAD_COLOR)
                if frame is None:
                    raise RuntimeError("Frame missing during refinement: %s" % frame_path.name)
            if prob.shape[1] != frame.shape[1] or prob.shape[0] != frame.shape[0]:
                prob = cv2.resize(prob, (frame.shape[1], frame.shape[0]), interpolation=cv2.INTER_LINEAR)
            alpha = refine_alpha(prob, frame, refine=refine)
            strokes = list(hold_strokes.get(oid, [])) + list(local_strokes.get((oid, fi), []))
            if strokes:
                alpha = apply_strokes_alpha(alpha, strokes)
            out8 = np.clip(alpha * 255.0 + 0.5, 0, 255).astype(np.uint8)
            if multi:
                cv2.imwrite(str(obj_mask_dirs[oid] / ("%06d.png" % fi)), out8)
            else:
                cv2.imwrite(str(masks_dir / ("%06d.png" % fi)), out8)
                seen[fi] = float((out8 >= 128).mean())
        if multi:
            write_union(fi)
            u = cv2.imread(str(masks_dir / ("%06d.png" % fi)), cv2.IMREAD_GRAYSCALE)
            seen[fi] = float((u >= 128).mean()) if u is not None else 0.0
        now = time.time()
        done = len(seen)
        if done == 1 or done == n_frames or (now - last_report) >= 1.5:
            last_report = now
            el = now - t0
            rate = done / el if el > 0 else 0.0
            eta = (n_frames - done) / rate if rate > 0 else 0.0
            progress("[kit] Tracking %d/%d (%d%%) · %.1f fps · ETA %s" % (
                done, n_frames, int(round(100.0 * done / max(1, n_frames))), rate,
                ("%d:%02d" % (int(eta) // 60, int(eta) % 60))))

    autocast_ctx = (torch.autocast(device_type="cuda", dtype=torch.bfloat16)
                    if device == "cuda" else contextlib.nullcontext())
    with torch.inference_mode(), autocast_ctx:
        for frame_idx, _obj_ids, mask_logits in predictor.propagate_in_video(
                state, **_prop_kwargs(predictor, first_frame, False)):
            consume(frame_idx, _obj_ids, mask_logits)
        if first_frame > 0:
            for frame_idx, _obj_ids, mask_logits in predictor.propagate_in_video(
                    state, **_prop_kwargs(predictor, first_frame, True)):
                if int(frame_idx) not in seen:
                    consume(frame_idx, _obj_ids, mask_logits)

    missing = [i for i in range(n_frames) if i not in seen]
    if missing:
        # copy the nearest tracked mask so every frame has a matte
        for i in missing:
            src_i = min(seen.keys(), key=lambda k: abs(k - i)) if seen else None
            if src_i is None:
                break
            shutil.copyfile(str(masks_dir / ("%06d.png" % src_i)), str(masks_dir / ("%06d.png" % i)))
            if multi:
                for oid in obj_ids:
                    od = obj_mask_dirs[oid]
                    shutil.copyfile(str(od / ("%06d.png" % src_i)), str(od / ("%06d.png" % i)))
        progress("[kit] Note: %d frame(s) had no fresh mask and reused the nearest frame." % len(missing))

    try:
        del predictor
    except Exception:
        pass
    if device == "cuda":
        try:
            torch.cuda.empty_cache()
        except Exception:
            pass
    cov = list(seen.values()) or [0.0]
    return {
        "frames": n_frames, "coverage_avg": round(sum(cov) / len(cov), 4),
        "coverage_min": round(min(cov), 4), "coverage_max": round(max(cov), 4),
        "objects": n_obj,
        "track_seconds": round(time.time() - t0, 2), "device": device, "model": model_id,
    }


# --------------------------------------------------------------------------
# Output encoding
# --------------------------------------------------------------------------

def _open_pipe_writer(out_path: Path, args: List[str]) -> subprocess.Popen:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    return subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, creationflags=CREATE_NO_WINDOW)


def _finish_pipe(proc: subprocess.Popen, name: str) -> None:
    try:
        proc.stdin.close()
    except Exception:
        pass
    err = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError("%s encode failed: %s" % (name, err.strip()[-400:]))


def _hex_to_bgr(hex_color: str) -> Tuple[int, int, int]:
    h = R.norm_hex(hex_color) or R.DEFAULT_PREVIEW_BG
    return int(h[5:7], 16), int(h[3:5], 16), int(h[1:3], 16)


def encode_outputs(project_dir: Path, out_dir: Path, stem: str, width: int, height: int,
                   fps_str: str, has_audio: bool, source_video: str, start: float, end: float,
                   crf: int, preview_bg: str, alpha_mov: bool, matte: bool, preview: bool,
                   png_seq: bool, progress: Callable[[str], None],
                   objects: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Encode alpha MOV / luma matte / preview MP4 / PNG sequence from frames + masks.

    With several objects the union matte (``masks/``) produces the main deliverables
    and every tracked object (``masks/obj_<n>/``) also gets its own
    ``<stem>_roto_obj<n>_*`` files, listed under ``outputs["objects"]``.
    """
    import cv2

    frames_dir = project_dir / "frames"
    masks_dir = project_dir / "masks"
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(frames_dir.glob("*.jpg"))
    n = len(files)
    w, h = int(width), int(height)
    if n <= 0:
        raise RuntimeError("No frames to encode.")
    bg = np.array(_hex_to_bgr(preview_bg), dtype=np.float32)  # BGR
    crf_n = int(crf)

    def _entry(p: Path, kind: str) -> Dict[str, Any]:
        ok = p.is_file() and p.stat().st_size > 0
        return {"kind": kind, "file": p.name, "path": str(p), "exists": ok,
                "bytes": p.stat().st_size if ok else 0}

    def _encode_set(src_masks: Path, suffix: str, tag: str) -> Dict[str, Any]:
        res: Dict[str, Any] = {}
        alpha_path = out_dir / ("%s_roto%s_alpha.mov" % (stem, suffix))
        preview_path = out_dir / ("%s_roto%s_preview.mp4" % (stem, suffix))
        matte_path = out_dir / ("%s_roto%s_matte.mp4" % (stem, suffix))

        alpha_proc = None
        preview_proc = None
        if alpha_mov:
            progress("[kit] Encoding %sRGBA alpha cutout (QuickTime Animation, lossless alpha) ..." % tag)
            alpha_proc = _open_pipe_writer(alpha_path, [
                _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
                "-f", "rawvideo", "-pix_fmt", "rgba", "-s", "%dx%d" % (w, h), "-r", fps_str, "-i", "-",
                "-an", "-c:v", "qtrle", "-pix_fmt", "argb", str(alpha_path),
            ])
        if preview:
            progress("[kit] Encoding %spreview MP4 (cutout over %s%s) ..." % (
                tag, R.norm_hex(preview_bg) or R.DEFAULT_PREVIEW_BG, " + audio" if has_audio else ""))
            cmd = [
                _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (w, h), "-r", fps_str, "-i", "-",
            ]
            if has_audio:
                if start and start > 0:
                    cmd += ["-ss", "%.3f" % float(start)]
                cmd += ["-i", str(source_video)]
                if end and end > 0 and end > start:
                    cmd += ["-t", "%.3f" % (float(end) - float(start))]
            cmd += ["-map", "0:v:0"]
            if has_audio:
                cmd += ["-map", "1:a:0?"]
            cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf_n), "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart"]
            if has_audio:
                cmd += ["-c:a", "aac", "-b:a", "160k", "-shortest"]
            cmd += [str(preview_path)]
            preview_proc = _open_pipe_writer(preview_path, cmd)

        png_dir = None
        if png_seq and not suffix:
            png_dir = out_dir / "alpha_png"
            if png_dir.exists():
                shutil.rmtree(png_dir, ignore_errors=True)
            png_dir.mkdir(parents=True, exist_ok=True)

        for i, fp in enumerate(files):
            frame = cv2.imread(str(fp), cv2.IMREAD_COLOR)
            mask_path = src_masks / ("%06d.png" % i)
            m = cv2.imread(str(mask_path), cv2.IMREAD_GRAYSCALE) if mask_path.is_file() else None
            if frame is None:
                frame = np.zeros((h, w, 3), dtype=np.uint8)
            if frame.shape[1] != w or frame.shape[0] != h:
                frame = cv2.resize(frame, (w, h), interpolation=cv2.INTER_AREA)
            if m is None:
                m = np.zeros((h, w), dtype=np.uint8)
            elif m.shape[1] != w or m.shape[0] != h:
                m = cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR)
            a = (m.astype(np.float32) / 255.0)[..., None]
            rgba = np.empty((h, w, 4), dtype=np.uint8)
            rgba[..., :3] = frame[..., ::-1]  # RGB
            rgba[..., 3] = m
            if alpha_proc is not None:
                alpha_proc.stdin.write(rgba.tobytes())
            if preview_proc is not None:
                comp = frame.astype(np.float32) * a + bg[None, None, :] * (1.0 - a)
                preview_proc.stdin.write(np.clip(comp + 0.5, 0, 255).astype(np.uint8)[..., ::-1].tobytes())
            if png_dir is not None:
                cv2.imwrite(str(png_dir / ("%06d.png" % i)), rgba[..., [2, 1, 0, 3]])  # BGRA for cv2
            if (i + 1) % 60 == 0 or (i + 1) == n:
                progress("[kit] Writing frames %d/%d%s" % (
                    i + 1, n, (" · " + tag.rstrip(" ·")) if tag else ""))

        if alpha_proc is not None:
            _finish_pipe(alpha_proc, "alpha MOV")
        if preview_proc is not None:
            _finish_pipe(preview_proc, "preview MP4")

        if matte:
            progress("[kit] Encoding %sluma matte MP4 ..." % tag)
            cmd = [
                _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
                "-framerate", fps_str, "-start_number", "0", "-i", str(src_masks / "%06d.png"),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p",
                "-movflags", "+faststart", str(matte_path),
            ]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800, creationflags=CREATE_NO_WINDOW)
            if r.returncode != 0:
                raise RuntimeError("matte encode failed: %s" % (r.stderr or "").strip()[-400:])

        if alpha_mov:
            res["alpha_mov"] = _entry(alpha_path, "alpha_mov")
        if matte:
            res["matte"] = _entry(matte_path, "matte")
        if preview:
            res["preview"] = _entry(preview_path, "preview")
        if png_dir is not None:
            cnt = len(list(png_dir.glob("*.png")))
            res["png_seq"] = {"kind": "png_seq", "file": "alpha_png", "path": str(png_dir),
                              "exists": cnt > 0, "frames": cnt}
        return res

    outputs = _encode_set(masks_dir, "", "")
    objects = [o for o in (objects or []) if isinstance(o, dict)]
    if len(objects) > 1:
        per: List[Dict[str, Any]] = []
        for i, o in enumerate(objects):
            odir = masks_dir / ("obj_%d" % i)
            if not odir.is_dir():
                continue
            name = str(o.get("name") or ("Subject %d" % (i + 1)))
            ents = _encode_set(odir, "_obj%d" % (i + 1), "%s · " % name)
            row: Dict[str, Any] = {"index": i, "id": o.get("id", i), "name": name, "color": o.get("color") or ""}
            row.update(ents)
            per.append(row)
        if per:
            outputs["objects"] = per
    return outputs


# --------------------------------------------------------------------------
# Main entry
# --------------------------------------------------------------------------

def run(video: Any, prompts: Any, model: Optional[str] = None, name: Optional[str] = None,
        start: float = 0.0, end: float = 0.0, refine: Optional[bool] = None,
        alpha_mov: bool = True, matte: bool = True, preview: bool = True, png_seq: bool = False,
        preview_bg: Optional[str] = None, crf: int = 18, cfg: Optional[Dict[str, Any]] = None,
        progress: Optional[Callable[[str], None]] = None, device: Optional[str] = None,
        allow_cpu: bool = True) -> Dict[str, Any]:
    """Track a subject through a clip and write the roto deliverables + project record."""
    cfg = cfg if cfg is not None else cfgmod.load_config()
    progress = progress or (lambda s: print(s, flush=True))
    vp = Path(str(video or ""))
    if not str(vp) or not vp.is_file():
        raise FileNotFoundError("Video not found: %s" % (video or "(empty)"))
    prompt_obj = R.norm_prompts(prompts)
    if R.prompts_empty(prompt_obj):
        raise ValueError("Add a click on the subject (or draw a box / paint a stroke) on the frame first.")
    model_id = R.norm_model(model if model is not None else R.default_model(cfg))
    refine_v = R.default_refine(cfg) if refine is None else bool(refine)
    bg_hex = R.norm_hex(preview_bg) or R.default_preview_bg(cfg)
    crf = max(10, min(30, int(crf or 18)))

    R.ensure_dirs(cfg)
    probe = probe_video(vp)
    width, height = probe["width"], probe["height"]
    fps_str = probe["fps_str"]
    fps = float(probe["fps"])
    dur = float(probe["duration"]) or 0.0
    start = max(0.0, float(start or 0.0))
    end = float(end or 0.0)
    if end <= 0 or (dur and end > dur):
        end = dur
    if dur and start >= dur:
        raise ValueError("Start time is past the end of the clip (%.2fs)." % dur)

    project_id = R.project_id_for(vp, name)
    pdir = R.project_dir(cfg, project_id)
    frames_dir = pdir / "frames"
    masks_dir = pdir / "masks"
    out_dir = pdir / "output"
    for d in (pdir, frames_dir, masks_dir, out_dir):
        d.mkdir(parents=True, exist_ok=True)
    stem = project_id.rsplit("_", 1)[0]
    # clear stale outputs from an earlier run of the same clip
    for old in out_dir.iterdir():
        if old.is_dir():
            shutil.rmtree(old, ignore_errors=True)
        else:
            old.unlink(missing_ok=True)

    existing = R.load_project(cfg, project_id) or {}
    now = _now()
    project: Dict[str, Any] = {
        "version": 1,
        "tool": "resolve-kit Rotoscope",
        "id": project_id,
        "name": (str(name).strip() if name else vp.stem),
        "status": "running",
        "created": existing.get("created") or now,
        "updated": now,
        "source": {
            "path": str(vp), "name": vp.name, "width": width, "height": height,
            "fps": fps, "fps_str": fps_str, "duration": dur, "has_audio": probe["has_audio"],
        },
        "range": {"start": start, "end": end, "frame_count": 0},
        "prompts": prompt_obj,
        "objects": prompt_obj.get("objects") or R.default_objects(),
        "model": model_id,
        "refine": refine_v,
        "preview_bg": bg_hex,
        "outputs": {},
        "files": {},
        "stats": {},
    }
    R.save_project(cfg, project)

    t_all = time.time()
    try:
        import torch  # noqa: F401
        import cv2  # noqa: F401
        from sam2.build_sam import build_sam2_video_predictor  # noqa: F401
    except Exception as exc:
        project["status"] = "failed"
        project["error"] = "Rotoscope engine is not installed: %s" % exc
        project["updated"] = _now()
        R.save_project(cfg, project)
        raise RuntimeError("Rotoscope engine is not installed (%s). Run: pip install torch torchvision "
                           "--index-url https://download.pytorch.org/whl/cu128 ; "
                           "pip install git+https://github.com/facebookresearch/sam2.git" % exc)

    progress("[kit] Rotoscope '%s' · %s · %dx%d · %s fps · %.2fs%s" % (
        project["name"], R.MODEL_BY_ID[model_id]["label"], width, height, fps, max(0.0, end - start),
        " · edges refine" if refine_v else ""))

    frame_count = extract_frames(vp, frames_dir, start=start, end=end, fps_str=fps_str, progress=progress)
    project["range"]["frame_count"] = frame_count
    project["updated"] = _now()
    R.save_project(cfg, project)
    progress("[kit] Extracted %d frames · %s" % (frame_count, R.prompt_summary(prompt_obj)))

    # device + model selection with graceful fallback (8 GB VRAM friendly)
    want_cuda = (str(device or "").strip().lower() != "cpu") and torch.cuda.is_available()
    use_device = "cuda" if want_cuda else "cpu"
    if not want_cuda:
        progress("[kit] Note: CUDA is not available - running on CPU (slow)." if device != "cpu"
                 else "[kit] Running on CPU as requested (slow).")
    candidates = [model_id]
    if model_id in MODEL_FALLBACK:
        for m in MODEL_FALLBACK[MODEL_FALLBACK.index(model_id) + 1:]:
            if R.model_downloaded(cfg, m):
                candidates.append(m)
    stats: Optional[Dict[str, Any]] = None
    last_err: Optional[BaseException] = None
    for cand in candidates:
        if not R.model_downloaded(cfg, cand):
            progress("[kit] Note: %s checkpoint missing - skipping." % R.MODEL_BY_ID[cand]["label"])
            continue
        try:
            if cand != model_id:
                progress("[kit] Retrying with %s (lower VRAM) ..." % R.MODEL_BY_ID[cand]["label"])
            else:
                progress("[kit] Loading %s on %s ..." % (R.MODEL_BY_ID[cand]["label"], use_device.upper()))
            stats = track_with_model(cfg, cand, use_device, frames_dir, frame_count, prompt_obj,
                                     masks_dir, refine_v, width, height, progress)
            project["model"] = cand
            break
        except BaseException as exc:  # noqa: BLE001
            last_err = exc
            if not _is_oom(exc):
                raise
            progress("[kit] CUDA out of memory with %s - freeing VRAM ..." % R.MODEL_BY_ID[cand]["label"])
            try:
                import torch as _t
                _t.cuda.empty_cache()
            except Exception:
                pass
    if stats is None and use_device == "cuda" and allow_cpu and last_err is not None:
        progress("[kit] Still out of memory - falling back to CPU (slow; close Resolve to use the GPU).")
        for cand in candidates:
            try:
                stats = track_with_model(cfg, cand, "cpu", frames_dir, frame_count, prompt_obj,
                                         masks_dir, refine_v, width, height, progress)
                project["model"] = cand
                break
            except BaseException as exc:  # noqa: BLE001
                last_err = exc
                if not _is_oom(exc):
                    raise
    if stats is None:
        raise RuntimeError(
            "GPU ran out of memory (%s). Close DaVinci Resolve to free VRAM, or pick the Fast model. "
            "You can also run a shorter range." % (last_err or "OOM"))
    project["device"] = stats.get("device")

    progress("[kit] Encoding deliverables into %s ..." % out_dir)
    outputs = encode_outputs(pdir, out_dir, stem, width, height, fps_str, probe["has_audio"], str(vp),
                             start, end, crf, bg_hex, alpha_mov, matte, preview, png_seq, progress,
                             objects=prompt_obj.get("objects") or [])
    if outputs.get("objects"):
        progress("[kit] Objects: %s" % ", ".join(o.get("name") or ("Subject %d" % (i + 1))
                                                 for i, o in enumerate(outputs["objects"])))

    project["outputs"] = outputs
    project["files"] = {
        "project": str(pdir / "project.json"),
        "frames_dir": str(frames_dir),
        "masks_dir": str(masks_dir),
        "output_dir": str(out_dir),
    }
    for k in ("alpha_mov", "matte", "preview", "png_seq"):
        if k in outputs:
            project["files"][k] = outputs[k].get("path")
    if outputs.get("objects"):
        project["files"]["object_previews"] = [
            o["preview"]["path"] for o in outputs["objects"]
            if isinstance(o.get("preview"), dict) and o["preview"].get("exists")]
        project["files"]["object_alphas"] = [
            o["alpha_mov"]["path"] for o in outputs["objects"]
            if isinstance(o.get("alpha_mov"), dict) and o["alpha_mov"].get("exists")]
    stats = dict(stats or {})
    stats["seconds"] = round(time.time() - t_all, 2)
    stats["frames"] = frame_count
    project["stats"] = stats
    project["status"] = "done"
    project["updated"] = _now()
    project.pop("error", None)
    R.save_project(cfg, project)
    R.save_latest(cfg, project)
    return project
