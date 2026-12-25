"""Color helpers: per-clip brightness stats, batch LUT bake, built-in Looks LUTs,
and the before/after split-preview stills used by the Color tool page.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Dict, List, Optional

from . import audio as audio_mod, config as cfgmod, previews, proc

# --------------------------------------------------------------------------
# Built-in Looks (procedural .cube files bundled in <suite>\\luts, no download)
# --------------------------------------------------------------------------

LUT_SIZE = 17
LUT_VERSION = "looks-v1"
LOOKS_DIR_NAME = "luts"

LOOKS = [
    {"id": "clean_contrast", "name": "Clean Contrast", "tag": "Neutral",
     "desc": "Gentle S-curve and a touch of saturation — a safe everyday grade."},
    {"id": "teal_orange", "name": "Teal & Orange", "tag": "Cinematic",
     "desc": "Cool teal shadows with warm orange skin tones."},
    {"id": "warm_film", "name": "Warm Film", "tag": "Warm",
     "desc": "Golden highlights, soft filmic contrast and a warm cast."},
    {"id": "cool_matinee", "name": "Cool Matinee", "tag": "Cool",
     "desc": "Muted saturation, lifted blacks and a cool blue-grey tint."},
    {"id": "golden_hour", "name": "Golden Hour", "tag": "Warm",
     "desc": "Sunlit amber midtones with glowing, golden highlights."},
    {"id": "faded_film", "name": "Faded Film", "tag": "Vintage",
     "desc": "Milky blacks, lower contrast and soft colour for a vintage feel."},
    {"id": "mono_contrast", "name": "Mono Contrast", "tag": "Mono",
     "desc": "Punchy black-and-white conversion with a strong S-curve."},
    {"id": "vivid_pop", "name": "Vivid Pop", "tag": "Bold",
     "desc": "Extra saturation and contrast for social-first footage."},
]
LOOK_BY_ID = {l["id"]: l for l in LOOKS}


def looks_dir() -> Path:
    """Bundled LUT folder: <suite>\\luts (generated locally on first use)."""
    return Path(__file__).resolve().parent.parent / LOOKS_DIR_NAME


def _clamp(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def _mix(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _s_curve(x: float, strength: float) -> float:
    """Blend linear x toward a smoothstep curve (keeps 0 and 1 pinned)."""
    if strength <= 0:
        return x
    smooth = x * x * (3.0 - 2.0 * x)
    return _clamp(_mix(x, smooth, strength))


def _sat(r: float, g: float, b: float, amount: float):
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return (luma + (r - luma) * amount, luma + (g - luma) * amount, luma + (b - luma) * amount)


def _lift_gain(x: float, lift: float, gain: float) -> float:
    return _clamp(lift + x * (gain - lift))


def _grade_look(look_id: str, r: float, g: float, b: float):
    """Deterministic per-pixel grade for each built-in look (r, g, b in 0..1)."""
    if look_id == "clean_contrast":
        r, g, b = (_s_curve(c, 0.55) for c in (r, g, b))
        r, g, b = _sat(r, g, b, 1.10)
        return (_clamp(r * 1.01), _clamp(g * 1.01), _clamp(b * 1.01))

    if look_id == "teal_orange":
        r, g, b = (_s_curve(c, 0.45) for c in (r, g, b))
        luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
        # warm highlights, cool shadows, slight rolloff on blue in highs
        r = r + 0.060 * (luma - 0.5)
        g = g + 0.022 * (luma - 0.5)
        b = b - 0.075 * (luma - 0.5)
        r, g, b = _sat(r, g, b, 1.16)
        return (_clamp(r), _clamp(g), _clamp(b))

    if look_id == "warm_film":
        r, g, b = (_lift_gain(_s_curve(c, 0.35), 0.022, 1.0) for c in (r, g, b))
        r, g, b = _sat(r, g, b, 1.03)
        return (_clamp(r * 1.055), _clamp(g * 1.0), _clamp(b * 0.905))

    if look_id == "cool_matinee":
        r, g, b = (_lift_gain(_s_curve(c, 0.28), 0.045, 0.985) for c in (r, g, b))
        r, g, b = _sat(r, g, b, 0.88)
        return (_clamp(r * 0.935), _clamp(g * 0.995), _clamp(b * 1.070))

    if look_id == "golden_hour":
        r, g, b = (_s_curve(c, 0.38) for c in (r, g, b))
        r, g, b = _sat(r, g, b, 1.14)
        luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
        r = _lift_gain(r, 0.015, 1.085)
        g = _lift_gain(g, 0.015, 1.005)
        b = _lift_gain(b, 0.015, 0.865)
        r += 0.035 * luma
        g += 0.015 * luma
        b -= 0.020 * luma
        return (_clamp(r), _clamp(g), _clamp(b))

    if look_id == "faded_film":
        r, g, b = (_lift_gain(_s_curve(c, 0.14), 0.078, 0.915) for c in (r, g, b))
        r, g, b = _sat(r, g, b, 0.82)
        luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
        # slightly warm highlights, gentle cyan lean in shadows
        r = r + 0.028 * (luma - 0.45)
        b = b - 0.018 * (luma - 0.45) + 0.012 * (0.5 - luma)
        return (_clamp(r), _clamp(g), _clamp(b))

    if look_id == "mono_contrast":
        luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
        y = _clamp(0.5 + (_s_curve(luma, 0.85) - 0.5) * 1.10)
        return (y, y, y)

    if look_id == "vivid_pop":
        r, g, b = (_s_curve(c, 0.72) for c in (r, g, b))
        r, g, b = _sat(r, g, b, 1.32)
        return (_clamp(r * 1.015), _clamp(g * 1.015), _clamp(b * 1.015))

    raise ValueError("Unknown built-in look: %s" % look_id)


def _cube_text(look: Dict) -> str:
    n = LUT_SIZE
    lines = [
        'TITLE "ResolveKit - %s"' % look["name"],
        "# Generated locally by ResolveKit Studio - built-in look, no download.",
        "LUT_3D_SIZE %d" % n,
        "DOMAIN_MIN 0.0 0.0 0.0",
        "DOMAIN_MAX 1.0 1.0 1.0",
    ]
    look_id = look["id"]
    denom = float(n - 1)
    for bi in range(n):
        b = bi / denom
        for gi in range(n):
            g = gi / denom
            for ri in range(n):
                r = ri / denom
                rr, gg, bb = _grade_look(look_id, r, g, b)
                lines.append("%.5f %.5f %.5f" % (rr, gg, bb))
    return "\n".join(lines) + "\n"


def ensure_looks(force: bool = False) -> List[Path]:
    """Write any missing built-in .cube LUTs into <suite>\\luts and return their paths."""
    d = looks_dir()
    d.mkdir(parents=True, exist_ok=True)
    outs: List[Path] = []
    for look in LOOKS:
        p = d / ("%s.cube" % look["id"])
        if force or not p.exists() or p.stat().st_size < 2000:
            p.write_text(_cube_text(look), encoding="ascii")
        outs.append(p)
    return outs


def list_looks() -> List[Dict]:
    """Metadata for the bundled Looks (paths included) — creates the files if missing."""
    ensure_looks()
    out = []
    for look in LOOKS:
        p = looks_dir() / ("%s.cube" % look["id"])
        out.append({
            "id": look["id"],
            "name": look["name"],
            "tag": look["tag"],
            "desc": look["desc"],
            "path": str(p),
        })
    return out


def look_lut_path(look_id: str) -> Path:
    look = LOOK_BY_ID.get(str(look_id or "").strip())
    if not look:
        raise ValueError("Unknown built-in look: %s" % look_id)
    ensure_looks()
    p = looks_dir() / ("%s.cube" % look["id"])
    if not p.exists():
        raise FileNotFoundError("Built-in LUT missing: %s" % p)
    return p


# --------------------------------------------------------------------------
# Stats + LUT bake (existing tools)
# --------------------------------------------------------------------------

def clip_stats(media, sample_fps: float = 1.0) -> Dict:
    """Average luma over time via ffmpeg signalstats (sampled)."""
    text = proc.run_text([
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(media),
        "-vf", "fps=%.2f,signalstats,metadata=print:key=lavfi.signalstats.YAVG" % max(0.1, sample_fps),
        "-f", "null", "-",
    ])
    values = [float(v) for v in re.findall(r"YAVG=([0-9.]+)", text)]
    if not values:
        raise RuntimeError("signalstats returned no luma samples for %s" % media)
    return {
        "media": str(media),
        "sample_count": len(values),
        "mean_yavg": round(sum(values) / len(values), 2),
        "min_yavg": min(values),
        "max_yavg": max(values),
        "samples": [round(v, 1) for v in values[:600]],
    }


def suggest_exposure(stats: Dict, target: float = 128.0) -> Optional[float]:
    """Suggest a brightness offset (gamma correction) toward the target luma."""
    mean = stats.get("mean_yavg")
    if mean is None or mean <= 0:
        return None
    delta = target - mean
    if abs(delta) < 6.0:
        return 0.0
    return round(delta / 128.0 * 0.35, 3)  # rough gamma-adjust starting point


def apply_lut(media, lut_path, out) -> Path:
    """Bake a .cube LUT into a copy of the media (video re-encoded, audio copied)."""
    lut = Path(lut_path)
    if not lut.exists():
        raise FileNotFoundError("LUT file not found: %s" % lut)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    escaped = previews.esc_lut_path(lut)
    proc.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(media),
        "-vf", "lut3d=file='%s'" % escaped,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "copy",
        str(out),
    ])
    return out


def batch_apply_lut(files, lut_path, outdir, suffix: str = "_graded") -> List[Path]:
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    outs = []
    for f in files:
        src = Path(f)
        outs.append(apply_lut(src, lut_path, outdir / ("%s%s%s" % (src.stem, suffix, src.suffix))))
    return outs


# --------------------------------------------------------------------------
# Before / after split-preview stills
# --------------------------------------------------------------------------

def preview_before_after(media, lut_path=None, pos: float = 0.35, width: int = 960,
                         cfg: Optional[Dict] = None, out_root=None) -> Dict:
    """Render matching before/after JPEG stills for the split preview (cached by key)."""
    src = Path(media)
    if not src.is_file():
        raise FileNotFoundError("Source clip not found: %s" % src)
    lut = Path(lut_path) if lut_path else None
    if lut is not None and not lut.is_file():
        raise FileNotFoundError("LUT file not found: %s" % lut)
    cfg = cfg or cfgmod.load_config()
    duration = audio_mod.probe_duration(src)
    if duration <= 0:
        raise ValueError("Could not read the clip duration: %s" % src)
    try:
        pos = float(pos)
    except (TypeError, ValueError):
        pos = 0.35
    pos = max(0.0, min(1.0, pos))
    t = round(max(0.0, min(duration - 0.05, pos * duration)), 2)
    width = max(160, min(1920, int(round((int(width or 960)) / 2.0) * 2)))
    key = previews.sha1_key(
        LUT_VERSION, previews.file_sig(src),
        previews.file_sig(lut) if lut is not None else "no-lut",
        "%.2f" % t, width,
    )
    base = Path(out_root) if out_root else (cfgmod.state_subdir(cfg, "color") / "preview")
    outdir = base / key
    outdir.mkdir(parents=True, exist_ok=True)
    before = outdir / "before.jpg"
    after = outdir / "after.jpg"
    scale = "scale=%d:-2:flags=lanczos" % width
    if not before.exists():
        previews.grab_still(src, t, before, vf=scale)
    if not after.exists():
        if lut is None:
            shutil.copyfile(before, after)
        else:
            vf = "lut3d=file='%s',%s" % (previews.esc_lut_path(lut), scale)
            previews.grab_still(src, t, after, vf=vf)
    return {
        "key": key,
        "before_path": str(before),
        "after_path": str(after),
        "t": t,
        "duration": round(duration, 3),
        "pos": round(pos, 4),
        "lut": str(lut) if lut is not None else None,
        "label": lut.stem if lut is not None else "No look",
        "width": width,
    }
