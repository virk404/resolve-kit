"""Timecode, CMX3600 EDL, SRT and ASS caption formats."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence

# --------------------------------------------------------------------------
# Timecode
# --------------------------------------------------------------------------

def label_rate(fps: float) -> int:
    """CMX3600 uses integer label rates (29.97 -> 30, 23.976 -> 24, 59.94 -> 60)."""
    f = float(fps)
    for rate in (24, 25, 30, 50, 60):
        if abs(f - rate) < 1.0:
            return rate
    return max(1, int(round(f)))


def sec_to_frames(sec: float, fps: float) -> int:
    return max(0, int(round(float(sec) * float(fps))))


def frames_to_tc(frames: int, rate: int) -> str:
    frames = max(0, int(frames))
    f = frames % rate
    total_s = frames // rate
    return "%02d:%02d:%02d:%02d" % (
        total_s // 3600,
        (total_s // 60) % 60,
        total_s % 60,
        f,
    )


def sec_to_tc(sec: float, fps: float) -> str:
    return frames_to_tc(sec_to_frames(sec, fps), label_rate(fps))


# --------------------------------------------------------------------------
# SRT
# --------------------------------------------------------------------------

def format_srt_time(sec: float) -> str:
    total_ms = max(0, int(round(float(sec) * 1000.0)))
    ms = total_ms % 1000
    s = total_ms // 1000
    return "%02d:%02d:%02d,%03d" % (s // 3600, (s // 60) % 60, s % 60, ms)


def write_srt(cues: List[Dict], path: Path) -> Path:
    """cues: [{"start": sec, "end": sec, "text": str}, ...]"""
    blocks = []
    for idx, cue in enumerate(cues, start=1):
        text = str(cue.get("text", "")).strip()
        if not text:
            continue
        blocks.append(
            "%d\n%s --> %s\n%s"
            % (idx, format_srt_time(cue["start"]), format_srt_time(cue["end"]), text)
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".srt.tmp")
    tmp.write_text(("\n\n".join(blocks) + "\n") if blocks else "", encoding="utf-8")
    tmp.replace(path)
    return path


_SRT_TIME = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)")


def parse_srt(path: Path) -> List[Dict]:
    cues = []
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        times = _SRT_TIME.findall(lines[1])
        if len(times) < 2:
            continue
        def to_sec(t):
            h, mi, s, ms = (int(x) for x in t)
            return h * 3600 + mi * 60 + s + ms / 1000.0
        cues.append({
            "start": to_sec(times[0]),
            "end": to_sec(times[1]),
            "text": " ".join(lines[2:]).strip(),
        })
    return cues


# --------------------------------------------------------------------------
# WebVTT (YouTube / HTML5 <track>)
# --------------------------------------------------------------------------

def format_vtt_time(sec: float) -> str:
    """WebVTT timestamp: HH:MM:SS.mmm (always hours, dot before millis)."""
    total_ms = max(0, int(round(float(sec) * 1000.0)))
    ms = total_ms % 1000
    s = total_ms // 1000
    return "%02d:%02d:%02d.%03d" % (s // 3600, (s // 60) % 60, s % 60, ms)


def _vtt_escape(text: str) -> str:
    # WebVTT reserves &, < and >; keep the cue text safe for HTML5 players.
    s = str(text or "")
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return s.replace("\r\n", "\n").replace("\r", "\n").strip()


def write_vtt(cues: List[Dict], path: Path, header: str = "") -> Path:
    """Write cues ([{"start","end","text"}, ...]) as a WebVTT file."""
    blocks = []
    for idx, cue in enumerate(cues, start=1):
        text = _vtt_escape(cue.get("text", ""))
        if not text:
            continue
        blocks.append(
            "%d\n%s --> %s\n%s"
            % (idx, format_vtt_time(cue["start"]), format_vtt_time(cue["end"]), text)
        )
    body = "WEBVTT\n"
    if header:
        body += "NOTE " + str(header).replace("\n", " ") + "\n"
    body += ("\n" + "\n\n".join(blocks) + "\n") if blocks else ""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".vtt.tmp")
    tmp.write_text(body, encoding="utf-8")
    tmp.replace(path)
    return path


_VTT_TIME = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})\.(\d{3})")


def parse_vtt(path: Path) -> List[Dict]:
    """Parse a WebVTT file back into cue dicts (for tests / round-trips)."""
    cues: List[Dict] = []
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
    if not text.lstrip().startswith("WEBVTT"):
        raise ValueError("Not a WebVTT file: %s" % path)
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        if not lines or lines[0].strip().startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            continue
        t_idx = None
        for i, ln in enumerate(lines):
            if "-->" in ln:
                t_idx = i
                break
        if t_idx is None:
            continue
        stamps = _VTT_TIME.findall(lines[t_idx])
        if len(stamps) < 2:
            continue

        def to_sec(t):
            h = int(t[0] or 0)
            return h * 3600 + int(t[1]) * 60 + int(t[2]) + int(t[3]) / 1000.0

        body = " ".join(lines[t_idx + 1:]).strip()
        body = body.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
        cues.append({"start": to_sec(stamps[0]), "end": to_sec(stamps[1]), "text": body})
    return cues


# --------------------------------------------------------------------------
# ASS (burn-in captions with word highlight)
# --------------------------------------------------------------------------

def _ass_time(sec: float) -> str:
    total_cs = max(0, int(round(float(sec) * 100.0)))
    cs = total_cs % 100
    s = total_cs // 100
    return "%d:%02d:%02d.%02d" % (s // 3600, (s // 60) % 60, s % 60, cs)


def _ass_color(value: str) -> str:
    v = str(value).strip()
    return v if v.startswith("&H") else "&H00FFFFFF"


def write_ass(cues: List[Dict], path: Path, style: Optional[Dict] = None, word_highlight: bool = True) -> Path:
    """cues may carry "words": [{"start","end","text"}] for per-word highlight events."""
    style = style or {}
    font = style.get("font", "Bebas Neue")
    size = int(style.get("font_size_1080", 96))
    base = _ass_color(style.get("base_color", "&H00FFFFFF"))
    highlight = _ass_color(style.get("highlight_color", "&H0000E5FF"))
    outline_col = _ass_color(style.get("outline_color", "&H00000000"))
    outline_w = int(style.get("outline", 3))
    shadow = int(style.get("shadow", 1))
    margin_v = int(style.get("margin_v", 90))

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1920\n"
        "PlayResY: 1080\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Kit,%s,%d,%s,%s,%s,&H80000000,0,0,0,0,100,100,0,0,1,%d,%d,2,60,60,%d,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    ) % (font, size, base, base, outline_col, outline_w, shadow, margin_v)

    events: List[str] = []

    def add_event(start, end, text):
        if end <= start:
            end = start + 0.05
        events.append("Dialogue: 0,%s,%s,Kit,,0,0,0,,%s" % (_ass_time(start), _ass_time(end), text))

    for cue in cues:
        words = cue.get("words") or []
        text = str(cue.get("text", "")).strip()
        if not text:
            continue
        if not word_highlight or not words:
            add_event(cue["start"], cue["end"], text.replace("\n", " "))
            continue
        tokens = [w["text"] for w in words]
        for k, w in enumerate(words):
            start = max(float(w["start"]) - 0.05, float(cue["start"]))
            if k + 1 < len(words):
                end = min(float(words[k + 1]["start"]) - 0.01, float(cue["end"]))
            else:
                end = cue["end"]
            parts = []
            for j, tok in enumerate(tokens):
                if j == k:
                    parts.append("{\\c&H%s&}%s{\\c&H%s&}" % (highlight[2:], tok, base[2:]))
                else:
                    parts.append(tok)
            add_event(start, end, " ".join(parts))

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# CMX3600 EDL
# --------------------------------------------------------------------------

def sanitize_reel(name: str) -> str:
    keep = re.sub(r"[^A-Za-z0-9]", "", str(name)).upper()
    return (keep or "AX")[:8].ljust(2, "X")


def build_edl(events: List[Dict], title: str, fps: float) -> str:
    """events: [{"src_in": sec, "src_out": sec, "rec_in": sec, "rec_out": sec,
                "clip_name": str}, ...]"""
    rate = label_rate(fps)
    fps = float(fps)

    lines = ["TITLE: %s" % re.sub(r"[^A-Za-z0-9 _-]", "", str(title))[:70],
             "FCM: NON-DROP FRAME", ""]
    reels = {}
    for idx, ev in enumerate(events, start=1):
        reel = sanitize_reel(ev.get("clip_name", "clip"))
        reels[reel] = ev.get("clip_name", "")
        src_in = frames_to_tc(sec_to_frames(ev["src_in"], fps), rate)
        src_out = frames_to_tc(sec_to_frames(ev["src_out"], fps), rate)
        rec_in = frames_to_tc(sec_to_frames(ev["rec_in"], fps), rate)
        rec_out = frames_to_tc(sec_to_frames(ev["rec_out"], fps), rate)
        lines.append(
            "%03d  %-8s V C  %s %s %s %s"
            % (idx, reel, src_in, src_out, rec_in, rec_out)
        )
        lines.append("* FROM CLIP NAME: %s" % ev.get("clip_name", ""))
        lines.append("")
    return "\n".join(lines)


def write_edl(text: str, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="ascii", errors="replace")
    return path
