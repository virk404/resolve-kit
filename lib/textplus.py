"""Native, editable Text+ captions for DaVinci Resolve (free edition).

Two layers:
  * planning (pure Python, no Resolve needed) turns caption cues + a Caption
    Style Studio preset into a Text+ style spec and a frame-accurate clip list;
  * placement drives the Resolve scripting API (inside Resolve, Workspace >
    Scripts) to insert real Fusion "Text+" titles on an empty video track above
    V1 and style them, so every caption stays selectable, retimable and
    editable in Resolve (Inspector on the Edit page, or the Fusion page).

Text+ is NOT a subtitle track: it renders through Fusion and is heavier than
SRT on ST1. ``kit_06`` (SRT on ST1) stays the lightweight editable path; this
module is the "styled but still native" option.

API limitations this module works around (Resolve 21):
  * ``InsertFusionTitleIntoTimeline`` takes no track/duration arguments and
    inserts at the playhead; the clip length comes from timeline mark in/out,
    and the target track is chosen by locking every other track (plus a
    timeline refresh when Resolve still routes the insert to the destination
    toggle track).
  * The inserted title's Text+ tool is named "Template" with reg-id "TextPlus",
    inputs are set by ID (StyledText, Font, Style, Size, Center, Red1/...).
"""

from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from . import caption_styles as cs
from . import config as cfgmod
from . import formats

TEXT_PLUS_NAME = "Text+"
DEFAULT_MAX_CLIPS = 120
CLIP_COLOR = "Teal"

# Style Studio families that are NOT regular Windows fonts map to a face that
# ships with Windows so Resolve can always render the Text+ node.
FALLBACK_FONTS: Dict[str, str] = {
    "Alfa Slab One": "Rockwell",
    "Anton": "Impact",
    "Archivo Black": "Arial Black",
    "Bangers": "Impact",
    "Barlow": "Segoe UI",
    "Barlow Condensed": "Impact",
    "Black Ops One": "Stencil",
    "Bungee": "Arial Black",
    "DM Serif Display": "Georgia",
    "Fjalla One": "Impact",
    "Great Vibes": "Segoe Script",
    "Impact": "Impact",
    "Kaushan Script": "Segoe Script",
    "Lobster": "Broadway",
    "Marcellus": "Georgia",
    "Oleo Script": "Segoe Script",
    "Passion One": "Impact",
    "Permanent Marker": "Comic Sans MS",
    "Poppins": "Segoe UI",
    "Righteous": "Segoe UI",
    "Rowdies": "Arial Black",
    "Russo One": "Arial Black",
    "Space Mono": "Consolas",
    "Special Elite": "Consolas",
    "Titan One": "Arial Black",
    "Yeseva One": "Georgia",
}
DEFAULT_FALLBACK = "Arial Black"

# Faces that only come in one weight, so never ask Resolve for "Bold".
_SINGLE_STYLE_FONTS = {"Impact", "Arial Black", "Stencil", "Broadway", "Rockwell"}

WINDOWS_FONT_FAMILIES = {fam for fam, _ in cs.WINDOWS_FONT_FILES} | {
    "Segoe Script", "Courier New", "Arial", "Times New Roman", "Tahoma", "Calibri",
}


# --------------------------------------------------------------------------
# Fonts
# --------------------------------------------------------------------------

def _font_dirs() -> List[Path]:
    dirs: List[Path] = []
    windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot")
    if windir:
        dirs.append(Path(windir) / "Fonts")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    return [d for d in dirs if d.is_dir()]


def installed_font_families() -> set:
    """Bundled families + Windows list families whose font file is installed."""
    names = set()
    for d in _font_dirs():
        try:
            for p in d.iterdir():
                if p.is_file():
                    names.add(p.name.lower())
        except Exception:
            continue
    fams = set()
    for fam, files in cs.FONT_FILES.items():
        if any(f.lower() in names for f in files):
            fams.add(fam)
    for fam, fname in cs.WINDOWS_FONT_FILES:
        if fname.lower() in names:
            fams.add(fam)
    return fams


def resolve_font(family: str, installed: Optional[Iterable[str]] = None) -> str:
    """Return a face Resolve can render: the family itself, or its Windows fallback."""
    fam = str(family or "").strip() or "Anton"
    have = installed_font_families() if installed is None else set(installed)
    if fam in WINDOWS_FONT_FAMILIES:
        return fam
    if fam in cs.FONT_FILES:
        return fam if fam in have else FALLBACK_FONTS.get(fam, DEFAULT_FALLBACK)
    # Unknown family (user override): trust that it is installed.
    return fam


def _font_style(bold: bool, italic: bool, family: str) -> str:
    if family in _SINGLE_STYLE_FONTS:
        return "Regular"
    if bold and italic:
        return "Bold Italic"
    if bold:
        return "Bold"
    if italic:
        return "Italic"
    return "Regular"


# --------------------------------------------------------------------------
# Style -> Text+ spec (pure)
# --------------------------------------------------------------------------

# Fusion-side equivalents of the Style Studio motion presets. Text+ position
# cannot be driven reliably from an expression, so "slide"/"drop" become a
# fade + scale rise, and per-word effects (sweep, build, typewriter, scramble)
# stay in the rendered ASS/MP4 path.
TEXTPLUS_ANIM_LABELS = {
    "pop": "Pop-in (Size)",
    "bounce": "Bounce (Size)",
    "pulse": "Pulse (Size)",
    "glowpulse": "Glow pulse (Size)",
    "zoom": "Zoom punch (Size)",
    "jelly": "Jelly bounce (Size)",
    "flicker": "Neon flicker (Alpha1)",
    "fade": "Fade-in (Alpha1)",
    "slide": "Fade + rise (Size, Alpha1)",
    "drop": "Fade + settle (Size, Alpha1)",
}
_ANIM_ALIAS = {"sweep": "fade", "build": "fade", "shake": "pop", "weight": "fade",
               "punch": "pop", "kinetic": "pop", "swap": "pop"}


def _fusion_anim(st: Dict[str, Any]) -> str:
    if st.get("layout") in ("type", "scramble"):
        return ""
    kind = cs.motion_kind(st)
    if not kind:
        return ""
    kind = _ANIM_ALIAS.get(kind, kind)
    return kind if kind in TEXTPLUS_ANIM_LABELS else ""


def animation_exprs(kind: str, size: float) -> Dict[str, str]:
    """Fusion expressions (evaluated per frame as ``time``) for a motion preset."""
    if not kind:
        return {}
    b = ("%.5f" % float(size or 0.08)).rstrip("0").rstrip(".")
    if kind == "pop":
        return {"Size": "%s*iif(time<3,0.58+0.14*time,iif(time<9,1.12-0.02*(time-3),1))" % b}
    if kind == "bounce":
        return {"Size": "%s*iif(time<2,0.6+0.27*time,iif(time<5,1.14-0.06*(time-2),iif(time<8,0.96+0.0134*(time-5),1)))" % b}
    if kind == "pulse":
        return {"Size": "%s*(1+0.06*sin(time*0.35))" % b}
    if kind == "glowpulse":
        return {"Size": "%s*(1+0.07*sin(time*0.3))" % b}
    if kind == "zoom":
        return {"Size": "%s*iif(time<4,1.28-0.07*time,1)" % b}
    if kind == "jelly":
        return {"Size": "%s*iif(time<3,0.72+0.13*time,iif(time<6,1.11-0.05*(time-3),iif(time<9,0.96+0.0133*(time-6),1)))" % b}
    if kind == "flicker":
        return {"Alpha1": "iif(time<2,0.3,iif(time<5,0.85,iif(time<7,0.5,1)))"}
    if kind == "fade":
        return {"Alpha1": "min(1,(time+1)/6)"}
    if kind == "slide":
        return {"Size": "%s*iif(time<6,0.9+0.1*time/6,1)" % b, "Alpha1": "min(1,(time+1)/5)"}
    if kind == "drop":
        return {"Size": "%s*iif(time<6,1.08-0.08*time/6,1)" % b, "Alpha1": "min(1,(time+1)/5)"}
    return {}

def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _rgb01(hex_value: Any) -> List[float]:
    r, g, b = cs._rgb(hex_value)
    return [round(r / 255.0, 4), round(g / 255.0, 4), round(b / 255.0, 4)]


def make_spec(style_id: Optional[str] = None, opts: Optional[Dict[str, Any]] = None,
              width: float = 1920, height: float = 1080,
              installed: Optional[Iterable[str]] = None,
              animate: bool = True) -> Dict[str, Any]:
    """Translate a Style Studio preset into Fusion Text+ parameters."""
    st = cs.resolve_style(style_id, opts)
    sid = cs.get_style(style_id)["id"]
    PW, PH = cs._canvas_for(width, height)
    geo = cs._geometry(st, PW, PH)

    size = _clamp(float(geo["size"]) / float(PH), 0.02, 0.42)
    anchor = st.get("anchor", "bottom")
    if anchor == "bottom":
        # ASS bottom-anchored text sits margin_v px above the frame bottom;
        # Text+ Center is the middle of the block in bottom-left-origin units.
        center_y = float(st.get("margin_v", 140)) / 1080.0 + 0.5 * size
    else:
        yf = st.get("y_frac")
        if yf is None:
            yf = 0.52 if anchor == "center" else 0.22
        center_y = 1.0 - float(yf)
    center_y = _clamp(center_y, 0.06, 0.94)

    want_font = str(st.get("font") or "Anton")
    font = resolve_font(want_font, installed=installed)
    bold = bool(st.get("bold"))
    italic = bool(st.get("italic"))

    base = cs.norm_hex(st.get("base")) or "#FFFFFF"
    highlight = cs.norm_hex(st.get("highlight")) or "#FFD400"

    shadow_on = int(geo["shadow_px"]) > 0 and not st.get("box_bg")
    shadow = {
        "on": bool(shadow_on),
        "color": cs.norm_hex(st.get("back")) or "#000000",
        "rgb": _rgb01(st.get("back") or "#000000"),
        "opacity": round(_clamp(1.0 - float(st.get("back_alpha", 0x80)) / 255.0, 0.2, 0.95), 3),
        "softness": 1.0,
    }
    box = None
    outline = {"on": False, "color": "#000000", "rgb": [0.0, 0.0, 0.0], "thickness": 0.0, "px": 0}
    if st.get("box_bg"):
        box_col = cs.norm_hex(st.get("box_color")) or "#0E1116"
        box = {
            "on": True,
            "color": box_col,
            "rgb": _rgb01(box_col),
            "thickness": round(_clamp(float(geo["box_pad"]) / 300.0, 0.02, 0.12), 4),
            "alpha": int(st.get("box_alpha", 0x20)),
            "opacity": round(_clamp(1.0 - float(st.get("box_alpha", 0x20)) / 255.0, 0.3, 1.0), 3),
        }
    elif int(geo["outline_px"]) > 0:
        out_col = cs.norm_hex(geo["outline_col"]) or "#000000"
        outline = {
            "on": True, "color": out_col, "rgb": _rgb01(out_col),
            "thickness": round(_clamp(float(geo["outline_px"]) / 150.0, 0.006, 0.2), 4),
            "px": int(geo["outline_px"]),
        }

    aspect = float(PW) / float(PH)
    max_chars = max(8, int(round(0.86 * aspect / (0.56 * size))))
    layout = st.get("layout", "line")
    if layout == "stack":
        specs = cs._stack_specs(st)
        head_font = str((specs[0] if specs else {}).get("font") or want_font)
        font = resolve_font(head_font, installed=installed)
        want_font = head_font
        max_chars = max(8, int(round(max_chars * 1.15)))

    fk = _fusion_anim(st) if animate else ""
    return {
        "style_id": sid,
        "style_name": st.get("name", sid),
        "layout": layout,
        "anchor": anchor,
        "motion": cs.motion_label(st),
        "motion_kind": cs.motion_kind(st),
        "animation": {"kind": fk, "label": TEXTPLUS_ANIM_LABELS.get(fk, "")},
        "font": font,
        "want_font": want_font,
        "fallback_font": font != want_font,
        "font_style": _font_style(bold, italic, font),
        "bold": bold,
        "italic": italic,
        "upper": bool(st.get("upper", True)),
        "size": round(size, 4),
        "center_x": 0.5,
        "center_y": round(center_y, 4),
        "base": base,
        "highlight": highlight,
        "rgb": _rgb01(base),
        "highlight_rgb": _rgb01(highlight),
        "outline": outline,
        "box": box,
        "shadow": shadow,
        "character_spacing": round(1.0 + float(st.get("spacing", 0)) / 100.0, 3),
        "line_spacing": 1.0,
        "max_chars": max_chars,
        "aspect": round(aspect, 4),
    }


# --------------------------------------------------------------------------
# Cues -> clip plan (pure)
# --------------------------------------------------------------------------

def clean_name(text: str, limit: int = 32) -> str:
    """Clip name Resolve accepts (':' and '/' fail silently in SetName)."""
    t = str(text or "").replace("\n", " ")
    t = t.replace(": ", " - ").replace(":", " -").replace("/", " + ")
    t = " ".join(t.split()).strip()
    if len(t) > limit:
        t = t[: limit - 1].rstrip() + "…"
    return t or "Caption"


def wrap_text(text: str, max_chars: int, max_lines: int = 3) -> str:
    """Greedy word wrap to at most max_lines lines; overflow ends with an ellipsis."""
    words = [w for w in str(text or "").split() if w]
    if not words:
        return ""
    limit = max(4, int(max_chars))
    lines: List[str] = []
    cur = ""
    for w in words:
        cand = (cur + " " + w).strip()
        if len(cand) <= limit or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        kept = lines[:max_lines]
        kept[-1] = kept[-1].rstrip(" ,.;:") + "…"
        lines = kept
    return "\n".join(lines)


def _cue_words(cue: Dict[str, Any]) -> str:
    words = cue.get("words") or []
    if words:
        return " ".join(str(w.get("text", "")).strip() for w in words if str(w.get("text", "")).strip())
    return str(cue.get("text", "")).strip()


def plan_clips(cues: Sequence[Dict[str, Any]], spec: Dict[str, Any], fps: float,
               timeline_start_frame: int = 0, offset_sec: float = 0.0,
               max_clips: int = DEFAULT_MAX_CLIPS) -> Dict[str, Any]:
    """Frame-accurate, non-overlapping Text+ clip list for the cues."""
    rate = float(fps or 30.0)
    if rate <= 0:
        rate = 30.0
    base = int(timeline_start_frame or 0)
    limit = max(1, int(max_clips or DEFAULT_MAX_CLIPS))
    cues = list(cues or [])
    warnings: List[str] = []
    clips: List[Dict[str, Any]] = []

    selected = cues[:limit]
    if len(cues) > limit:
        warnings.append(
            "Only the first %d of %d cues were placed (max_clips=%d). Raise captions.textplus_max_clips in config.json to place more."
            % (limit, len(cues), limit)
        )
    for idx, cue in enumerate(selected):
        try:
            start_s = float(cue.get("start", 0.0)) + float(offset_sec or 0.0)
            end_s = float(cue.get("end", 0.0)) + float(offset_sec or 0.0)
        except (TypeError, ValueError):
            continue
        if end_s <= start_s:
            continue
        raw = _cue_words(cue)
        if not raw:
            continue
        text = cs._apply_case(raw, spec.get("upper", True))
        if spec.get("layout") == "word":
            body = text
            nlines = 1
        else:
            body = wrap_text(text, int(spec.get("max_chars", 20)), max_lines=3)
            nlines = body.count("\n") + 1
        if not body:
            continue
        rel_start = max(0, int(round(start_s * rate)))
        rel_end = int(round(end_s * rate))
        if rel_end - rel_start < 2:
            rel_end = rel_start + 2
        size = float(spec.get("size", 0.08))
        if spec.get("layout") == "word":
            letters = len(body.replace(" ", ""))
            if letters > 11:
                size = max(size * 0.42, size * 11.0 / letters)
        center_y = float(spec.get("center_y", 0.2))
        if spec.get("anchor") == "bottom" and nlines > 1:
            center_y = min(0.94, center_y + (nlines - 1) * 0.6 * size)
        clips.append({
            "index": idx,
            "text": body,
            "plain": raw,
            "name": clean_name(raw),
            "start_rel": rel_start,
            "start": base + rel_start,
            "duration": rel_end - rel_start,
            "end": base + rel_end,
            "lines": nlines,
            "size": round(size, 4),
            "center_y": round(center_y, 4),
        })

    # One video track holds clips that must not overlap: sort and trim/drop.
    clips.sort(key=lambda c: (c["start"], c["index"]))
    fixed: List[Dict[str, Any]] = []
    for clip in clips:
        # A single track cannot hold overlapping clips: trim the previous clip
        # to this start, or drop it when less than 2 frames would remain.
        while fixed and clip["start"] < fixed[-1]["end"]:
            prev = fixed[-1]
            new_dur = clip["start"] - prev["start"]
            if new_dur >= 2:
                prev["end"] = clip["start"]
                prev["duration"] = new_dur
                break
            fixed.pop()
        if fixed and clip["start"] < fixed[-1]["end"]:
            continue
        fixed.append(clip)
    clips = [c for c in fixed if c["duration"] >= 2]
    return {
        "clips": clips,
        "warnings": warnings,
        "total_cues": len(cues),
        "skipped": len(cues) - len(clips),
        "style_id": spec.get("style_id"),
        "style_name": spec.get("style_name"),
        "spec": spec,
    }


# --------------------------------------------------------------------------
# Latest captions run -> cues + style (pure/offline)
# --------------------------------------------------------------------------

def latest_run(cfg: Dict[str, Any], style: Optional[str] = None, opts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Style, overrides and full-length cues for the latest captions run."""
    from . import caption_preview as preview  # local import keeps module load light

    latest = cfgmod.state_dir(cfg) / "latest_captions.json"
    meta: Dict[str, Any] = {}
    if latest.is_file():
        try:
            meta = json.loads(latest.read_text(encoding="utf-8-sig")) or {}
        except Exception:
            meta = {}
    warnings: List[str] = []
    want = str(style or meta.get("style") or (cfg.get("captions") or {}).get("style") or "").strip()
    if want and want not in cs.STYLE_BY_ID:
        warnings.append("Unknown caption style '%s' - using %s." % (want, cs.DEFAULT_STYLE))
        want = ""
    style_id = want or cs.DEFAULT_STYLE
    if opts is None:
        opts = meta.get("style_opts") or None
    st = cs.resolve_style(style_id, opts)
    tr = preview.find_transcript(cfg)
    wpc = cs.preferred_wpc(st, int((cfg.get("captions") or {}).get("words_per_cue", 4)))
    cues: List[Dict[str, Any]] = []
    if tr.get("words") or tr.get("srt"):
        cues = preview.cues_from_transcript(tr, st.get("layout", "line"), wpc)
    return {
        "style": style_id, "opts": opts, "cues": cues, "wpc": wpc,
        "transcript": tr, "meta": meta, "warnings": warnings,
    }


# --------------------------------------------------------------------------
# Resolve side: Fusion Text+ handling
# --------------------------------------------------------------------------

def _set(tool: Any, key: str, value: Any) -> bool:
    try:
        tool.SetInput(key, value)
        return True
    except Exception:
        return False


def _set_expr(tool: Any, key: str, expr: str) -> bool:
    """Attach a Fusion expression to an input (falls back to SetInput)."""
    try:
        setattr(tool, key, expr)
        return True
    except Exception:
        pass
    try:
        tool.SetInput(key, expr)
        return True
    except Exception:
        return False


def find_textplus(comp: Any) -> Any:
    """Locate the TextPlus tool in a Fusion comp (usually named 'Template')."""
    if comp is None:
        return None
    try:
        tools = comp.GetToolList(False, "TextPlus") or {}
        for tool in tools.values():
            return tool
    except Exception:
        pass
    try:
        tools = comp.GetToolList() or {}
    except Exception:
        tools = {}
    for tool in tools.values():
        try:
            if str(getattr(tool, "ID", "")) == "TextPlus":
                return tool
        except Exception:
            continue
    try:
        fn = getattr(comp, "FindTool", None)
        if callable(fn):
            tool = fn("Template")
            if tool is not None:
                return tool
    except Exception:
        pass
    return None


def apply_to_textplus(tool: Any, spec: Dict[str, Any], text: str,
                      size: Optional[float] = None, center_y: Optional[float] = None,
                      duration_frames: Optional[int] = None) -> Dict[str, Any]:
    """Write text + style into a Fusion TextPlus tool. Returns applied inputs."""
    applied: Dict[str, Any] = {}
    size_v = float(size if size is not None else spec.get("size", 0.08))
    y_v = float(center_y if center_y is not None else spec.get("center_y", 0.2))

    def put(key: str, value: Any) -> None:
        if _set(tool, key, value):
            applied[key] = value

    put("StyledText", str(text))
    put("Font", spec.get("font", "Impact"))
    put("Style", spec.get("font_style", "Regular"))
    put("Size", size_v)
    put("Center", {1: float(spec.get("center_x", 0.5)), 2: y_v})
    rgb = spec.get("rgb") or [1.0, 1.0, 1.0]
    put("Enabled1", 1)
    put("Red1", float(rgb[0]))
    put("Green1", float(rgb[1]))
    put("Blue1", float(rgb[2]))
    put("Alpha1", 1.0)
    put("HorizontalJustificationNew", 3)
    put("VerticalJustificationNew", 3)
    put("LineSpacing", float(spec.get("line_spacing", 1.0)))
    put("CharacterSpacing", float(spec.get("character_spacing", 1.0)))
    if duration_frames:
        put("GlobalIn", 0)
        put("GlobalOut", max(1, int(duration_frames) - 1))

    box = spec.get("box")
    outline = spec.get("outline") or {}
    if box:
        put("Enabled2", 1)
        put("ElementShape2", 2)
        put("Thickness2", float(box.get("thickness", 0.06)))
        brgb = box.get("rgb") or [0.05, 0.06, 0.08]
        put("Red2", float(brgb[0]))
        put("Green2", float(brgb[1]))
        put("Blue2", float(brgb[2]))
        put("Alpha2", float(box.get("opacity", 0.8)))
        put("Softness2", 1.0)
    elif outline.get("on"):
        put("Enabled2", 1)
        put("ElementShape2", 1)
        put("Thickness2", float(outline.get("thickness", 0.04)))
        orgb = outline.get("rgb") or [0.0, 0.0, 0.0]
        put("Red2", float(orgb[0]))
        put("Green2", float(orgb[1]))
        put("Blue2", float(orgb[2]))
        put("Alpha2", 1.0)
        put("Softness2", 1.0)
    else:
        put("Enabled2", 0)

    shadow = spec.get("shadow") or {}
    if shadow.get("on"):
        put("Enabled3", 1)
        srgb = shadow.get("rgb") or [0.0, 0.0, 0.0]
        put("Red3", float(srgb[0]))
        put("Green3", float(srgb[1]))
        put("Blue3", float(srgb[2]))
        put("Alpha3", float(shadow.get("opacity", 0.5)))
        put("Softness3", float(shadow.get("softness", 1.0)))
    else:
        put("Enabled3", 0)

    # Fusion animation: expressions on Size / Alpha1 driven by the frame counter.
    anim = spec.get("animation") or {}
    for key, expr in animation_exprs(anim.get("kind") or "", size_v).items():
        if _set_expr(tool, key, expr):
            applied[key + "Expr"] = expr
    return applied


def style_item(item: Any, spec: Dict[str, Any], clip: Dict[str, Any]) -> Dict[str, Any]:
    """Apply the spec + cue text to an inserted Text+ timeline item.

    Returns the dict of inputs applied (empty on failure).
    """
    try:
        comp = item.GetFusionCompByIndex(1)
    except Exception:
        comp = None
    if comp is None:
        return {}
    tool = find_textplus(comp)
    if tool is None:
        return {}
    locked = False
    applied: Dict[str, Any] = {}
    try:
        try:
            comp.Lock()
            locked = True
        except Exception:
            pass
        try:
            comp.StartUndo("resolve-kit styled captions")
        except Exception:
            pass
        applied = apply_to_textplus(tool, spec, clip.get("text", ""), size=clip.get("size"),
                                    center_y=clip.get("center_y"), duration_frames=clip.get("duration")) or {}
        try:
            comp.EndUndo(True)
        except Exception:
            pass
    except Exception:
        return {}
    finally:
        if locked:
            try:
                comp.Unlock()
            except Exception:
                pass
    return applied


# --------------------------------------------------------------------------
# Resolve side: timeline placement
# --------------------------------------------------------------------------

def timecode_for_frame(frame: int, fps: float) -> str:
    rate = formats.label_rate(fps)
    return formats.frames_to_tc(max(0, int(frame)), max(1, int(rate)))


def _video_count(timeline: Any) -> int:
    try:
        return int(timeline.GetTrackCount("video") or 0)
    except Exception:
        return 0


def _track_items(timeline: Any, index: int) -> List[Any]:
    try:
        return list(timeline.GetItemListInTrack("video", index) or [])
    except Exception:
        return []


def pick_target_track(timeline: Any) -> Optional[int]:
    """First empty video track above V1; otherwise append a new video track."""
    count = _video_count(timeline)
    for index in range(2, count + 1):
        if not _track_items(timeline, index):
            return index
    if count == 0:
        # Timeline with no video tracks at all: try adding V1 then V2.
        try:
            timeline.AddTrack("video")
        except Exception:
            pass
        count = _video_count(timeline)
    try:
        timeline.AddTrack("video")
    except Exception:
        pass
    new_count = _video_count(timeline)
    if new_count > count and new_count >= 2:
        return new_count
    return None


def _is_locked(timeline: Any, kind: str, index: int) -> bool:
    fn = getattr(timeline, "GetIsTrackLocked", None)
    if callable(fn):
        try:
            return bool(fn(kind, index))
        except Exception:
            return False
    return False


@contextmanager
def locked_except(timeline: Any, video_track: int):
    """Lock every other video track (and all audio) so an insert lands on video_track."""
    locked: List[Tuple[str, int]] = []
    nv = _video_count(timeline)
    try:
        na = int(timeline.GetTrackCount("audio") or 0)
    except Exception:
        na = 0
    for i in range(1, nv + 1):
        if i == video_track or _is_locked(timeline, "video", i):
            continue
        try:
            if timeline.SetTrackLock("video", i, True):
                locked.append(("video", i))
        except Exception:
            pass
    for i in range(1, na + 1):
        if _is_locked(timeline, "audio", i):
            continue
        try:
            if timeline.SetTrackLock("audio", i, True):
                locked.append(("audio", i))
        except Exception:
            pass
    try:
        yield
    finally:
        for kind, i in locked:
            try:
                timeline.SetTrackLock(kind, i, False)
            except Exception:
                pass


def refresh_timeline(project: Any, timeline: Any, pause: float = 0.7) -> bool:
    """Switch to another timeline and back (the validated unlock for track steering)."""
    if project is None or timeline is None:
        return False
    mp = None
    try:
        mp = project.GetMediaPool()
    except Exception:
        mp = None
    if mp is not None:
        try:
            mp.SetCurrentFolder(mp.GetRootFolder())
        except Exception:
            pass
    temp = None
    other = None
    try:
        uid = timeline.GetUniqueId()
        count = int(project.GetTimelineCount() or 0)
        for i in range(1, count + 1):
            try:
                t = project.GetTimelineByIndex(i)
            except Exception:
                t = None
            if t is not None and t.GetUniqueId() != uid:
                other = t
                break
        if other is None and mp is not None:
            try:
                temp = mp.CreateEmptyTimeline("resolve-kit refresh")
            except Exception:
                temp = None
            other = temp
        if other is None:
            return False
        ok1 = bool(project.SetCurrentTimeline(other))
        time.sleep(max(0.0, pause))
        ok2 = bool(project.SetCurrentTimeline(timeline))
        time.sleep(max(0.0, pause))
        return ok1 and ok2
    except Exception:
        return False
    finally:
        if temp is not None and mp is not None:
            try:
                mp.DeleteTimelines([temp])
            except Exception:
                pass


def _insert_marked(timeline: Any, clip: Dict[str, Any], fps: float, log: Callable[[str], None]) -> Any:
    """Insert a Text+ title of the exact clip length at the clip start (via marks)."""
    start_rel = int(clip["start_rel"])
    duration = int(clip["duration"])
    try:
        timeline.SetMarkInOut(start_rel, start_rel + duration - 1)
    except Exception as exc:
        log("[kit] SetMarkInOut failed: %s" % exc)
        return None
    try:
        try:
            timeline.SetCurrentTimecode(timecode_for_frame(clip["start"], fps))
        except Exception as exc:
            log("[kit] SetCurrentTimecode failed: %s" % exc)
            return None
        return timeline.InsertFusionTitleIntoTimeline(TEXT_PLUS_NAME)
    finally:
        try:
            timeline.ClearMarkInOut()
        except Exception:
            pass


def _landed_track(item: Any) -> Optional[int]:
    try:
        info = item.GetTrackTypeAndIndex()
        if info is not None and len(info) > 1:
            return int(info[1])
    except Exception:
        pass
    return None


def place_clips(resolve: Any, project: Any, timeline: Any, plan: Dict[str, Any], fps: float,
                log: Callable[[str], None] = print, pause: float = 0.7,
                max_failures: int = 3) -> Dict[str, Any]:
    """Insert and style one native Text+ title per clip. Never raises."""
    clips: List[Dict[str, Any]] = list(plan.get("clips") or [])
    spec: Dict[str, Any] = plan.get("spec") or {}
    result: Dict[str, Any] = {
        "placed": 0, "failed": 0, "styled": 0, "animated": 0, "track": None, "duration_mismatch": 0,
        "items": [], "warnings": list(plan.get("warnings") or []), "aborted": None,
        "refreshed": False,
    }
    if not clips:
        return result
    if resolve is not None:
        try:
            resolve.OpenPage("edit")
            time.sleep(0.3)
        except Exception:
            pass

    target = pick_target_track(timeline)
    if target is None:
        result["aborted"] = "Could not find or create an empty video track above V1."
        return result
    result["track"] = target

    prev_tc = None
    try:
        prev_tc = timeline.GetCurrentTimecode()
    except Exception:
        prev_tc = None

    def attempt(clip: Dict[str, Any]) -> Tuple[Any, Optional[str]]:
        item = _insert_marked(timeline, clip, fps, log)
        if item is None:
            return None, "insert returned nothing"
        landed = _landed_track(item)
        if landed is not None and landed != target:
            try:
                timeline.DeleteClips([item], False)
            except Exception:
                pass
            return None, "landed on V%s instead of V%s" % (landed, target)
        return item, None

    first_error: Optional[str] = None
    try:
        with locked_except(timeline, target):
            for clip in clips:
                if result["failed"] >= max_failures:
                    break
                item, err = attempt(clip)
                if item is None and not result["refreshed"]:
                    # Validated fallback: refresh the timeline (still under locks),
                    # then retry this clip.
                    result["refreshed"] = True
                    if refresh_timeline(project, timeline, pause=pause):
                        item, err = attempt(clip)
                if item is None:
                    result["failed"] += 1
                    if first_error is None:
                        first_error = err or "insert failed"
                    if result["placed"] == 0 and result["failed"] >= max_failures:
                        break
                    continue
                try:
                    item.SetName(clip["name"])
                except Exception:
                    pass
                try:
                    item.SetClipColor(CLIP_COLOR)
                except Exception:
                    pass
                try:
                    got = int(item.GetDuration())
                    if abs(got - int(clip["duration"])) > 1:
                        result["duration_mismatch"] += 1
                except Exception:
                    pass
                styled = style_item(item, spec, clip)
                if styled:
                    result["styled"] += 1
                    if any(str(k).endswith("Expr") for k in styled):
                        result["animated"] += 1
                result["placed"] += 1
                result["items"].append(item)
    except Exception as exc:
        result["aborted"] = "Placement stopped early: %s" % exc
    finally:
        if prev_tc:
            try:
                timeline.SetCurrentTimecode(prev_tc)
            except Exception:
                pass

    if result["placed"] == 0 and first_error:
        result["aborted"] = (
            "Resolve did not let the script place Text+ on V%s (%s). Try: open the Edit page, click once on an empty "
            "video track above V1 and run the script again." % (target, first_error)
        )
    return result


# --------------------------------------------------------------------------
# Public summary helper
# --------------------------------------------------------------------------

def describe_result(result: Dict[str, Any], plan: Dict[str, Any]) -> List[str]:
    """Single-line status messages for the Resolve console."""
    spec = plan.get("spec") or {}
    total = len(plan.get("clips") or [])
    lines: List[str] = []
    if result.get("aborted"):
        lines.append(result["aborted"])
    if result.get("placed"):
        lines.append(
            "Placed %d of %d caption clip(s) on V%s as native Text+ titles (style: %s)."
            % (result["placed"], total, result.get("track"), spec.get("style_name") or plan.get("style_name"))
        )
    elif not result.get("aborted"):
        lines.append("No Text+ titles were placed (0 of %d)." % total)
    if result.get("duration_mismatch"):
        lines.append(
            "%d title(s) came in with a different length than planned - trim them on the timeline if needed."
            % result["duration_mismatch"]
        )
    anim_label = (spec.get("animation") or {}).get("label") or ""
    if result.get("animated") and anim_label:
        lines.append(
            "Fusion animation on %d of %d title(s): %s. Open a title's Fusion page to tweak or remove the expressions."
            % (result["animated"], result["placed"], anim_label)
        )
    if spec.get("fallback_font"):
        lines.append(
            "Font '%s' is not installed in Windows, so '%s' was used. Install the bundled fonts "
            "(fonts\\*.ttf) or pick a Windows font in Style Studio for the exact face."
            % (spec.get("want_font"), spec.get("font"))
        )
    for warning in result.get("warnings") or []:
        lines.append(warning)
    if result.get("placed"):
        lines.append(
            "These are editable: double-click a title (Edit page Inspector) or open the Fusion page to change "
            "text, font, colour, size and position."
        )
    return lines
