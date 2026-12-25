"""Caption Style Studio previews: real ffmpeg/libass burns, cached locally.

Nothing here calls the network. Previews, thumbnails and styled exports all live
under <state>/previews and <state>/captions, so Disk Cleaner can remove them.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import caption_styles as cs
from . import config as cfgmod, formats, proc

VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".m4v", ".webm", ".avi")
RATIOS = ("16:9", "9:16")


def norm_ratio(value: Any) -> str:
    """Normalise a canvas choice to '16:9' (long) or '9:16' (reels)."""
    s = str(value or "").strip().lower().replace("/", ":").replace(" ", "")
    if s in ("9:16", "vertical", "portrait", "reel", "reels", "short", "shorts"):
        return "9:16"
    return "16:9"


# --------------------------------------------------------------------------
# Paths & cache
# --------------------------------------------------------------------------

def previews_dir(cfg: Optional[Dict[str, Any]] = None) -> Path:
    cfg = cfg or cfgmod.load_config()
    d = cfgmod.state_subdir(cfg, "previews")
    (d / "thumbs").mkdir(parents=True, exist_ok=True)
    return d


def _filter_path(path: Path) -> str:
    """Quote a Windows/posix path for use inside an ffmpeg filter option."""
    s = str(Path(path).resolve()).replace("\\", "/")
    s = s.replace("'", "\\'").replace(":", "\\:").replace(",", "\\,").replace("[", "\\[").replace("]", "\\]")
    return "'" + s + "'"


def _sha(payload: Any, n: int = 20) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str, ensure_ascii=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:n]


def _mtime(path: Optional[str]) -> float:
    try:
        return Path(str(path)).stat().st_mtime if path else 0.0
    except OSError:
        return 0.0


def prune_cache(pdir: Path, keep_mp4: int = 60, keep_png: int = 120) -> None:
    """Best-effort cache trimming so previews never pile up forever."""
    try:
        mp4s = sorted(pdir.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in mp4s[keep_mp4:]:
            old.unlink(missing_ok=True)
            old.with_suffix(".ass").unlink(missing_ok=True)
        pngs = sorted((pdir / "thumbs").glob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in pngs[keep_png:]:
            old.unlink(missing_ok=True)
    except OSError:
        pass


# --------------------------------------------------------------------------
# Probing & burning
# --------------------------------------------------------------------------

def probe_video(path) -> Dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError("Video not found: %s" % p)
    out = proc.run_text([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height:stream_tags=rotate:format=duration",
        "-of", "json", str(p),
    ], timeout=40)
    try:
        data = json.loads(out[out.find("{"):]) if "{" in out else {}
    except ValueError:
        data = {}
    streams = data.get("streams") or []
    if not streams:
        raise ValueError("No video stream in %s" % p.name)
    st = streams[0]
    w, h = int(st.get("width") or 0), int(st.get("height") or 0)
    rot = 0
    try:
        rot = int(float((st.get("tags") or {}).get("rotate") or 0))
    except (TypeError, ValueError):
        rot = 0
    if abs(rot) in (90, 270):
        w, h = h, w
    try:
        dur = float((data.get("format") or {}).get("duration") or 0.0)
    except (TypeError, ValueError):
        dur = 0.0
    return {"width": w or 1920, "height": h or 1080, "duration": dur}


def _ratio_dims(ratio: str, height: int) -> Tuple[int, int]:
    """Output (width, height) for a burn. 16:9 keeps width auto (-2); 9:16 is fixed cover-crop."""
    if norm_ratio(ratio) == "9:16":
        h = 1280 if int(height) <= 720 else 1920
        return (720 if h == 1280 else 1080, h)
    return (0, int(height))


def burn_video(video, ass_path, out, start: float = 0.0, duration: Optional[float] = None,
               height: int = 720, crf: int = 23, audio: bool = True, timeout: int = 240,
               ratio: str = "16:9") -> Path:
    """Burn an ASS file into a clip with libass. Exactly the preview/export path.

    ratio='9:16' centre-crops the source to a vertical reel canvas (720x1280 or 1080x1920).
    """
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    r = norm_ratio(ratio)
    if r == "9:16":
        ow, oh = _ratio_dims(r, height)
        vf = ("scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,"
              "ass=filename=%s:fontsdir=%s" % (ow, oh, ow, oh, _filter_path(Path(ass_path)), _filter_path(cs.FONTS_DIR)))
    else:
        vf = ("scale=-2:%d:force_original_aspect_ratio=decrease,"
              "ass=filename=%s:fontsdir=%s" % (int(height), _filter_path(Path(ass_path)), _filter_path(cs.FONTS_DIR)))
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    if start and start > 0:
        cmd += ["-ss", "%.3f" % float(start)]
    if duration:
        cmd += ["-t", "%.3f" % float(duration)]
    cmd += ["-i", str(video), "-vf", vf,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", str(int(crf)), "-pix_fmt", "yuv420p"]
    if audio:
        cmd += ["-c:a", "aac", "-b:a", "96k"]
    else:
        cmd += ["-an"]
    cmd += ["-movflags", "+faststart", str(out)]
    try:
        proc.run(cmd, timeout=timeout)
    except Exception:
        if audio:
            # Some sources have odd/no audio streams; retry muted once.
            return burn_video(video, ass_path, out, start=start, duration=duration,
                              height=height, crf=crf, audio=False, timeout=timeout, ratio=ratio)
        raise
    if not out.is_file() or out.stat().st_size < 500:
        raise RuntimeError("ffmpeg did not produce a preview file")
    return out


# --------------------------------------------------------------------------
# Cues from transcripts
# --------------------------------------------------------------------------

def _load_words_file(path) -> List[Dict[str, Any]]:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        data = data.get("words") or data.get("segments") or []
    out = []
    for w in data or []:
        if not isinstance(w, dict):
            continue
        try:
            s, e = float(w.get("start")), float(w.get("end"))
        except (TypeError, ValueError):
            continue
        txt = str(w.get("text", "")).strip()
        if txt:
            out.append({"start": s, "end": e if e > s else s + 0.08, "text": txt})
    out.sort(key=lambda w: w["start"])
    return out


def _flatten_words(cues: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for c in cues:
        for w in c.get("words") or []:
            out.append({"start": float(w["start"]), "end": float(w["end"]), "text": w["text"]})
    return out


def _cues_from_srt(srt, layout: str, start: float, duration: float) -> List[Dict[str, Any]]:
    try:
        raw = formats.parse_srt(Path(srt))
    except Exception:
        return []
    sel = []
    for c in raw:
        s, e = float(c["start"]) - start, float(c["end"]) - start
        if e <= 0.02 or s >= duration - 0.02:
            continue
        sel.append({"start": max(0.0, s), "end": min(duration, e), "text": c["text"]})
    sel = [c for c in sel if c["end"] > c["start"] + 0.02 and c["text"].strip()]
    if not sel:
        return []
    sel = cs.add_word_timings(sel)
    if layout == "word":
        out = []
        for c in sel:
            for w in c["words"]:
                out.append({"start": w["start"], "end": w["end"], "text": w["text"], "words": [w]})
        return out
    return sel


def _clip_cues(cues: List[Dict[str, Any]], duration: float) -> List[Dict[str, Any]]:
    out = []
    for c in cues:
        words = []
        for w in c.get("words") or []:
            ws, we = max(0.0, float(w["start"])), min(duration, float(w["end"]))
            if we - ws > 0.02:
                words.append({"start": round(ws, 3), "end": round(we, 3), "text": w["text"]})
        if not words:
            continue
        s, e = max(0.0, words[0]["start"]), min(duration, words[-1]["end"])
        if e - s <= 0.03:
            continue
        out.append({"start": s, "end": e, "text": " ".join(w["text"] for w in words), "words": words})
    return out


def build_cues(layout: str, wpc: int, text: Optional[str], srt: Optional[str] = None,
               words: Optional[str] = None, start: float = 0.0, duration: float = 6.0) -> Tuple[List[Dict[str, Any]], str]:
    """Return (cues relative to clip start, source: 'transcript' | 'demo')."""
    dur = float(duration)
    # 1) word-level JSON wins (it drives word-by-word + exact karaoke timing)
    if words:
        try:
            raw = _load_words_file(words)
        except Exception:
            raw = []
        if raw:
            win = []
            for w in raw:
                s, e = w["start"] - start, w["end"] - start
                if e <= 0.02 or s >= dur - 0.02:
                    continue
                win.append({"start": max(0.0, s), "end": min(dur, e), "text": w["text"]})
            if win:
                cues = _clip_cues(cs.cues_from_words(win, layout=layout, wpc=wpc), dur)
                if cues:
                    return cues, "transcript"
    # 2) SRT (evenly timed words synthesized for the style)
    if srt:
        cues = _clip_cues(_cues_from_srt(srt, layout, start, dur), dur)
        if cues:
            return cues, "transcript"
    # 3) demo text
    demo = text or (cs.WORD_DEMO if layout == "word" else cs.DEMO_TEXT)
    cues = cs.demo_cues(demo, duration=dur, wpc=wpc, start=0.0)
    return cues, "demo"


# --------------------------------------------------------------------------
# Thumbnails
# --------------------------------------------------------------------------

def thumb_file(style_id: str, opts: Optional[Dict[str, Any]] = None, text: Optional[str] = None,
               cfg: Optional[Dict[str, Any]] = None, ratio: str = "16:9") -> Path:
    """Render (or reuse) a still of a style over a cinematic gradient.

    ratio='16:9' renders 1280x720 (long-form); ratio='9:16' renders 720x1280 (reels).
    """
    cfg = cfg or cfgmod.load_config()
    pdir = previews_dir(cfg)
    ratio = norm_ratio(ratio)
    st = cs.resolve_style(style_id, opts)
    layout = st.get("layout", "line")
    demo = text or (cs.WORD_DEMO if layout == "word" else cs.DEMO_TEXT)
    style = cs.get_style(style_id)["id"]
    key = _sha(["thumb-v9", style, opts or {}, demo, ratio], 14)
    png = pdir / "thumbs" / ("%s_%s.png" % (re.sub(r"[^a-z0-9]+", "-", style.lower()).strip("-") or "style", key))
    if png.is_file() and png.stat().st_size > 500:
        return png
    w, h = (720, 1280) if ratio == "9:16" else (1280, 720)
    wpc = 1 if layout == "word" else int(st.get("wpc") or 4)
    cues = cs.demo_cues(demo, duration=9.0, wpc=wpc, word_dur=0.46)
    ass_text = cs.render_ass(cues, style, opts, width=w, height=h)
    tag = uuid.uuid4().hex[:8]
    tmp_ass = pdir / "thumbs" / ("%s_%s.ass" % (key, tag))
    tmp_png = pdir / "thumbs" / ("%s_%s.png" % (key, tag))
    tmp_ass.write_text(ass_text, encoding="utf-8")
    frame_t = {"word": 1.62, "stack": 1.62, "type": 2.25, "scramble": 0.30}.get(layout, 2.62)
    vf = ("ass=filename=%s:fontsdir=%s" % (_filter_path(tmp_ass), _filter_path(cs.FONTS_DIR)))
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i",
        "gradients=s=%dx%d:c0=0x33405a:c1=0x140d0a:x0=0:y0=0:x1=%d:y1=%d,format=yuv420p" % (w, h, w, h),
        "-vf", vf, "-ss", "%.2f" % frame_t, "-frames:v", "1", str(tmp_png),
    ]
    try:
        proc.run(cmd, timeout=90)
        if not tmp_png.is_file() or tmp_png.stat().st_size < 200:
            raise RuntimeError("thumbnail render produced no image")
        os.replace(tmp_png, png)
    finally:
        tmp_ass.unlink(missing_ok=True)
        tmp_png.unlink(missing_ok=True)
    return png


# --------------------------------------------------------------------------
# Live preview (user's own video)
# --------------------------------------------------------------------------

def generate_preview(video: Any, style_id: Optional[str] = None, opts: Optional[Dict[str, Any]] = None,
                     text: Optional[str] = None, srt: Optional[str] = None, words: Optional[str] = None,
                     start: float = 0.0, duration: float = 6.0, cfg: Optional[Dict[str, Any]] = None,
                     ratio: str = "16:9") -> Dict[str, Any]:
    """Burn a short preview of a style onto the chosen video. Cached by params.

    ratio='16:9' -> 720p landscape; ratio='9:16' -> 720x1280 centre-cropped reels preview.
    """
    cfg = cfg or cfgmod.load_config()
    ratio = norm_ratio(ratio)
    style = cs.get_style(style_id)["id"]
    st = cs.resolve_style(style, opts)
    if not str(video or "").strip():
        raise ValueError("Choose a video clip to preview on.")
    vpath = Path(str(video))
    if not vpath.is_file():
        raise FileNotFoundError("Video not found: %s" % vpath)
    if vpath.suffix.lower() not in VIDEO_EXTS:
        raise ValueError("Live preview needs a video file (mp4, mov, mkv, webm, avi).")
    info = probe_video(vpath)
    vdur = float(info.get("duration") or 0.0)
    try:
        start = float(start or 0.0)
    except (TypeError, ValueError):
        start = 0.0
    try:
        duration = float(duration or 6.0)
    except (TypeError, ValueError):
        duration = 6.0
    duration = max(1.5, min(15.0, duration))
    start = max(0.0, start)
    if vdur > 0:
        if start > max(0.0, vdur - 0.8):
            start = max(0.0, vdur - duration)
        duration = min(duration, max(1.0, vdur - start))
    wpc = cs.preferred_wpc(st, int(cfg.get("captions", {}).get("words_per_cue", 4)))
    cues, source = build_cues(st.get("layout", "line"), wpc, text, srt=srt, words=words, start=start, duration=duration)
    if not cues:
        raise RuntimeError("No captions to preview. Check the demo text or transcript.")

    pdir = previews_dir(cfg)
    key = _sha([
        "preview-v6", str(vpath.resolve()), _mtime(str(vpath)), vpath.stat().st_size,
        style, opts or {}, text or "", str(srt or ""), _mtime(srt), str(words or ""), _mtime(words),
        round(start, 2), round(duration, 2), ratio,
    ])
    mp4 = pdir / (key + ".mp4")
    ass = pdir / (key + ".ass")
    cached = mp4.is_file() and mp4.stat().st_size > 1000
    if not cached:
        aw, ah = (720, 1280) if ratio == "9:16" else (info["width"], info["height"])
        ass_text = cs.render_ass(cues, style, opts, width=aw, height=ah)
        tag = uuid.uuid4().hex[:8]
        tmp_ass = pdir / (key + "." + tag + ".ass")
        tmp_mp4 = pdir / (key + "." + tag + ".mp4")
        tmp_ass.write_text(ass_text, encoding="utf-8")
        try:
            burn_video(vpath, tmp_ass, tmp_mp4, start=start, duration=duration, height=720, crf=23, ratio=ratio)
            os.replace(tmp_mp4, mp4)
            os.replace(tmp_ass, ass)
        finally:
            tmp_ass.unlink(missing_ok=True)
            tmp_mp4.unlink(missing_ok=True)
        prune_cache(pdir)
    return {
        "file": mp4.name,
        "url": "/api/style/media/" + mp4.name,
        "cached": cached,
        "source": source,
        "cues": len(cues),
        "style": style,
        "style_name": st["name"],
        "start": round(start, 2),
        "duration": round(duration, 2),
        "ratio": ratio,
        "video": str(vpath),
        "scene": "Rendered preview — captions are burned into this clip for preview only",
    }


# --------------------------------------------------------------------------
# Styled ASS export / full burn (CLI)
# --------------------------------------------------------------------------

def find_transcript(cfg: Dict[str, Any], words: Optional[str] = None, srt: Optional[str] = None) -> Dict[str, Optional[str]]:
    """Resolve transcript inputs. Prefers explicit paths, then the latest captions run."""
    out = {"words": None, "srt": None, "label": "transcript"}
    latest = cfgmod.state_dir(cfg) / "latest_captions.json"
    meta = {}
    if latest.is_file():
        try:
            meta = json.loads(latest.read_text(encoding="utf-8-sig"))
        except Exception:
            meta = {}
    if words:
        out["words"] = str(words)
    elif not srt and meta.get("words_path") and Path(meta["words_path"]).is_file():
        out["words"] = str(meta["words_path"])
    if srt:
        out["srt"] = str(srt)
    elif not words and meta.get("srt_path") and Path(meta["srt_path"]).is_file():
        out["srt"] = str(meta["srt_path"])
    if not out["words"] and not out["srt"]:
        caps = cfgmod.state_subdir(cfg, "captions")
        wjs = sorted(caps.glob("*.words.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        srts = sorted(caps.glob("*.srt"), key=lambda p: p.stat().st_mtime, reverse=True)
        if wjs:
            out["words"] = str(wjs[0])
        elif srts:
            out["srt"] = str(srts[0])
    src = out["words"] or out["srt"] or ""
    if src:
        name = Path(src).name
        out["label"] = re.sub(r"\.(words\.json|srt)$", "", name) or "captions"
    return out


def cues_from_transcript(tr: Dict[str, Optional[str]], layout: str, wpc: int,
                         start: float = 0.0, duration: Optional[float] = None) -> List[Dict[str, Any]]:
    """Full-transcript cues (optionally windowed to [start, start+duration])."""
    raw: List[Dict[str, Any]] = []
    if tr.get("words") and Path(str(tr["words"])).is_file():
        raw = _load_words_file(tr["words"])
        if raw:
            cues = cs.cues_from_words(raw, layout=layout, wpc=wpc)
        else:
            cues = []
    else:
        cues = []
    if not cues and tr.get("srt") and Path(str(tr["srt"])).is_file():
        if duration is None:
            raw_srt = formats.parse_srt(Path(str(tr["srt"])))
            cues = cs.add_word_timings(raw_srt)
            if layout == "word":
                cues = [{"start": w["start"], "end": w["end"], "text": w["text"], "words": [w]}
                        for c in cues for w in c["words"]]
        else:
            cues = _cues_from_srt(tr["srt"], layout, start, duration)
    if duration is not None:
        # clip/shift a word-level list to the window
        win = []
        end = start + duration
        for w in _flatten_words(cues):
            s, e = w["start"] - start, w["end"] - start
            if e <= 0.02 or s >= duration - 0.02:
                continue
            win.append({"start": max(0.0, s), "end": min(duration, e), "text": w["text"]})
        cues = _clip_cues(cs.cues_from_words(win, layout=layout, wpc=wpc), duration) if win else []
    return cues


def export_styled_ass(style_id: Optional[str], opts: Optional[Dict[str, Any]] = None,
                      words: Optional[str] = None, srt: Optional[str] = None,
                      cfg: Optional[Dict[str, Any]] = None, ratio: str = "16:9") -> Dict[str, Any]:
    """Write a styled .ass for the latest (or chosen) transcript into state/captions.

    ratio='9:16' writes the ASS on a 1080x1920 reel canvas.
    """
    cfg = cfg or cfgmod.load_config()
    ratio = norm_ratio(ratio)
    st = cs.resolve_style(style_id, opts)
    style = cs.get_style(style_id)["id"]
    tr = find_transcript(cfg, words=words, srt=srt)
    if not tr.get("words") and not tr.get("srt"):
        raise FileNotFoundError("No transcript yet. Run Captions first so there is an SRT or words JSON to style.")
    wpc = cs.preferred_wpc(st, int(cfg.get("captions", {}).get("words_per_cue", 4)))
    cues = cues_from_transcript(tr, st.get("layout", "line"), wpc)
    if not cues:
        raise RuntimeError("The transcript has no cues to style.")
    caps = cfgmod.state_subdir(cfg, "captions")
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", tr.get("label") or "captions").strip("_") or "captions"
    suffix = ".reels" if ratio == "9:16" else ""
    out = caps / ("%s.%s%s.ass" % (stem, style, suffix))
    aw, ah = (1080, 1920) if ratio == "9:16" else (1920, 1080)
    cs.write_style_ass(cues, out, style, opts, width=aw, height=ah)
    return {
        "path": str(out), "name": out.name, "cues": len(cues),
        "style": style, "style_name": st["name"], "ratio": ratio,
        "source": {"words": tr.get("words"), "srt": tr.get("srt")},
        "scene": "Rendered file — styled ASS for burning in with ffmpeg (not editable in Resolve)",
    }


def render_full_video(video: Any, style_id: Optional[str], out: Any, opts: Optional[Dict[str, Any]] = None,
                      words: Optional[str] = None, srt: Optional[str] = None, text: Optional[str] = None,
                      start: float = 0.0, duration: Optional[float] = None, height: int = 1080,
                      crf: int = 20, cfg: Optional[Dict[str, Any]] = None,
                      progress=print, ratio: str = "16:9") -> Dict[str, Any]:
    """Burn a styled caption track into a video (CLI / full render)."""
    cfg = cfg or cfgmod.load_config()
    ratio = norm_ratio(ratio)
    st = cs.resolve_style(style_id, opts)
    style = cs.get_style(style_id)["id"]
    vpath = Path(str(video or ""))
    if not vpath.is_file():
        raise FileNotFoundError("Video not found: %s" % vpath)
    info = probe_video(vpath)
    vdur = float(info.get("duration") or 0.0)
    start = max(0.0, float(start or 0.0))
    if vdur > 0 and start > max(0.0, vdur - 0.6):
        start = max(0.0, vdur - 6.0)
    wpc = cs.preferred_wpc(st, int(cfg.get("captions", {}).get("words_per_cue", 4)))
    layout = st.get("layout", "line")

    tr = {"words": None, "srt": None}
    if words or srt or (duration is None and not text):
        tr = find_transcript(cfg, words=words, srt=srt)
    source = "demo"
    if duration is None:
        if tr.get("words") or tr.get("srt"):
            dur = max(0.5, (vdur - start) if vdur > 0 else 30.0)
        elif text:
            dur = 7.0
        else:
            raise ValueError("No transcript found. Run Captions first, or pass --text for a demo burn.")
        cues = cues_from_transcript(tr, layout, wpc, start=start, duration=dur if (tr.get("words") or tr.get("srt")) else None)
        if cues:
            source = "transcript"
        else:
            cues, source = build_cues(layout, wpc, text, start=0.0, duration=dur)
    else:
        dur = max(1.0, min(3600.0, float(duration)))
        if vdur > 0:
            dur = min(dur, max(1.0, vdur - start))
        cues, source = build_cues(layout, wpc, text, srt=tr.get("srt"), words=tr.get("words"), start=start, duration=dur)
    if not cues:
        raise RuntimeError("No captions to burn (empty transcript and no demo text).")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    pdir = previews_dir(cfg)
    ass_path = pdir / ("export_%s_%s.ass" % (re.sub(r"[^A-Za-z0-9]+", "_", style), datetime.now().strftime("%Y%m%d_%H%M%S")))
    aw, ah = (1080, 1920) if ratio == "9:16" else (info["width"], info["height"])
    ass_text = cs.render_ass(cues, style, opts, width=aw, height=ah)
    ass_path.write_text(ass_text, encoding="utf-8")
    if progress:
        progress("[kit] Burning '%s' (%s, %d cues, %.1fs from %.1fs, %s)..." % (st["name"], source, len(cues), dur, start, ratio))
    burn_video(vpath, ass_path, out, start=start, duration=dur if vdur > 0 or duration is not None else None,
               height=height, crf=crf, timeout=3600, ratio=ratio)
    return {
        "out": str(out), "ass": str(ass_path), "cues": len(cues), "source": source,
        "style": style, "style_name": st["name"], "duration": round(dur, 2), "start": round(start, 2),
        "ratio": ratio,
        "scene": "Rendered file — captions are burned into the video (not editable in Resolve)",
    }
