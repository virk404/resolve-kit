"""Text-based editing (Descript-style).

Flow: word-timestamp JSON -> plain-text transcript -> you edit the text
(delete words/sentences) -> diff finds deletions -> keep-ranges -> CMX3600
EDL (import as new timeline) + regenerated SRT for the new cut.

Works on a single media file or a full timeline map (multi-clip cuts split
at clip boundaries).
"""

from __future__ import annotations

import difflib
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import config as cfgmod
from . import audio as audio_mod, formats, transcribe

_FILLERS = {
    "um", "umm", "uh", "uhh", "uhm", "hmm", "hm", "like", "basically",
    "actually", "literally", "right", "so", "you know", "i mean",
    "matlab", "yaar", "haan", "hmm", "arre", "achha", "ya", "toh",
}
_PUNCT_STRIP = re.compile(r"[^0-9a-z\u0900-\u097F\u0A00-\u0A7F]+")


def _norm_token(tok: str) -> str:
    return _PUNCT_STRIP.sub("", tok.lower())


# --------------------------------------------------------------------------
# Transcript build / parse
# --------------------------------------------------------------------------

def build_transcript(words: List[Dict], out_txt: Path, line_width: int = 70) -> Path:
    """Write a readable transcript: blocks of text, wrapped, separated by blank lines.

    Keep the edit simple: delete whatever should not be in the final video.
    Do not reorder, do not add new words (additions are reported and ignored).
    """
    lines = []
    cur = ""
    for w in words:
        tok = w["text"]
        if cur and len(cur) + 1 + len(tok) > line_width:
            lines.append(cur)
            cur = tok
        else:
            cur = (cur + " " + tok).strip()
        if tok and tok[-1] in ".!?":
            lines.append(cur)
            cur = ""
    if cur:
        lines.append(cur)
    out_txt = Path(out_txt)
    out_txt.parent.mkdir(parents=True, exist_ok=True)
    out_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_txt


def parse_edited_transcript(path: Path) -> List[str]:
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    return [t for t in re.split(r"\s+", text.strip()) if t]


# --------------------------------------------------------------------------
# Diff
# --------------------------------------------------------------------------

def diff_kept_indices(original_words: List[Dict], edited_tokens: List[str]) -> Dict:
    """Order-preserving diff. Returns kept indices + warnings about additions."""
    orig_norm = [_norm_token(w["text"]) for w in original_words]
    edit_norm = [_norm_token(t) for t in edited_tokens]
    sm = difflib.SequenceMatcher(None, orig_norm, edit_norm, autojunk=False)
    kept: List[int] = []
    added: List[str] = []
    for op, a1, a2, b1, b2 in sm.get_opcodes():
        if op == "equal":
            kept.extend(range(a1, a2))
        elif op == "insert":
            added.extend(edited_tokens[b1:b2])
        elif op in ("delete", "replace"):
            if op == "replace":
                added.extend(edited_tokens[b1:b2])
    return {"kept": kept, "added": added,
            "kept_count": len(kept), "deleted_count": len(orig_norm) - len(kept)}


# --------------------------------------------------------------------------
# Kept indices -> keep ranges (original-media seconds)
# --------------------------------------------------------------------------

def keep_ranges(words: List[Dict], kept: List[int], pad: float = 0.06,
                merge_gap: float = 0.30, tight_pause: Optional[float] = None) -> List[Tuple[float, float]]:
    """Consecutive kept word indices become ranges; small gaps merge.

    tight_pause: if set (e.g. 1.2), also cut natural pauses longer than this
    even without deletions (aggressive rough cut).
    """
    if not kept:
        return []
    kept = sorted(kept)
    ranges: List[Tuple[int, int]] = [(kept[0], kept[0])]
    for idx in kept[1:]:
        lo, hi = ranges[-1]
        if idx == hi + 1:
            pause = float(words[idx]["start"]) - float(words[hi]["end"])
            if tight_pause is not None and pause > tight_pause:
                ranges.append((idx, idx))
                continue
            ranges[-1] = (lo, idx)
        else:
            ranges.append((idx, idx))
    # merge ranges separated by tiny time gaps (deleted single words inside speech)
    merged: List[Tuple[int, int]] = [ranges[0]]
    for lo, hi in ranges[1:]:
        p_lo, p_hi = merged[-1]
        if float(words[lo]["start"]) - float(words[p_hi]["end"]) <= merge_gap:
            merged[-1] = (p_lo, hi)
        else:
            merged.append((lo, hi))
    total = float(words[-1]["end"])
    out: List[Tuple[float, float]] = []
    for lo, hi in merged:
        a = max(0.0, float(words[lo]["start"]) - pad)
        b = min(total, float(words[hi]["end"]) + pad)
        if b > a:
            out.append((round(a, 3), round(b, 3)))
    return out


# --------------------------------------------------------------------------
# Ranges -> cut plan (single file OR timeline map)
# --------------------------------------------------------------------------

def _split_ranges_on_clips(ranges: List[Tuple[float, float]], tl_map: Dict) -> List[Dict]:
    """Split timeline ranges at clip boundaries -> per-clip source ranges."""
    clips = sorted(tl_map.get("clips", []), key=lambda c: c["timeline_start_sec"])
    events: List[Dict] = []
    for a, b in ranges:
        for clip in clips:
            cs = float(clip["timeline_start_sec"])
            ce = cs + float(clip["duration_sec"])
            s, e = max(a, cs), min(b, ce)
            if e - s < 0.05:
                continue
            events.append({
                "clip_name": Path(clip.get("file_path") or clip.get("clip_name") or "clip").name,
                "file_path": clip.get("file_path", ""),
                "src_in": float(clip["source_in_sec"]) + (s - cs),
                "src_out": float(clip["source_in_sec"]) + (e - cs),
                "tl_in": s,
                "tl_out": e,
            })
    return events


def build_cut_edl(ranges: List[Tuple[float, float]], media=None, tl_map: Optional[Dict] = None,
                  fps: float = 30.0, title: str = "textcut") -> Dict:
    """Build EDL events for the keep ranges. Single file or timeline map."""
    events: List[Dict] = []
    if tl_map:
        for ev in _split_ranges_on_clips(ranges, tl_map):
            events.append(ev)
        # events already carry src_in/src_out
        rec = 0.0
        for ev in events:
            dur = ev["src_out"] - ev["src_in"]
            ev["rec_in"], ev["rec_out"] = rec, rec + dur
            rec += dur
    else:
        rec = 0.0
        for a, b in ranges:
            events.append({"src_in": a, "src_out": b, "rec_in": rec,
                           "rec_out": rec + (b - a), "clip_name": Path(media).name})
            rec += b - a
    return {"events": events, "edl_text": formats.build_edl(events, title, fps),
            "new_duration": rec}


# --------------------------------------------------------------------------
# Captions for the new cut
# --------------------------------------------------------------------------

def retime_captions(words: List[Dict], ranges: List[Tuple[float, float]]) -> List[Dict]:
    """Re-time kept words onto the new (compacted) timeline and rebuild cues."""
    new_words: List[Dict] = []
    offset = 0.0
    for a, b in ranges:
        shift = offset - a
        for w in words:
            if a <= float(w["start"]) and float(w["end"]) <= b:
                new_words.append({
                    "start": round(float(w["start"]) + shift, 3),
                    "end": round(float(w["end"]) + shift, 3),
                    "text": w["text"],
                })
        offset += (b - a)
    return new_words


# --------------------------------------------------------------------------
# Suggestions
# --------------------------------------------------------------------------

def filler_report(words: List[Dict]) -> List[Dict]:
    """Times of common filler words (English + Hinglish)."""
    hits = []
    for i, w in enumerate(words):
        tok = _norm_token(w["text"])
        if tok in _FILLERS:
            hits.append({"index": i, "start": w["start"], "end": w["end"], "text": w["text"]})
    return hits


def retake_suggestions(words: List[Dict], ngram: int = 6,
                       window_sec: float = 45.0) -> List[Dict]:
    """Detect repeated phrases (likely retakes): the EARLIER take is suggested for cutting."""
    seen: Dict[tuple, int] = {}
    suggestions: List[Dict] = []
    blocked_until = -1.0
    for i in range(len(words) - ngram + 1):
        if float(words[i]["start"]) < blocked_until:
            continue
        key = tuple(_norm_token(w["text"]) for w in words[i:i + ngram])
        if not all(key):
            continue
        if key in seen:
            j = seen[key]
            gap = float(words[i]["start"]) - float(words[j]["end"])
            if gap < window_sec:
                suggestions.append({
                    "cut_start": words[j]["start"], "cut_end": words[i]["start"],
                    "phrase": " ".join(w["text"] for w in words[j:j + ngram]),
                    "gap_sec": round(gap, 2),
                })
                blocked_until = float(words[i + ngram - 1]["end"])
        else:
            seen[key] = i
    return suggestions


# --------------------------------------------------------------------------
# Full pipeline
# --------------------------------------------------------------------------

def run_textcut(words_path: Path, edited_txt: Path, cfg: Optional[Dict] = None,
                media=None, tl_map_path: Optional[Path] = None,
                tight: bool = False, out_dir: Optional[Path] = None) -> Dict:
    """Diff an edited transcript against word JSON and produce the new cut."""
    cfg = cfg or cfgmod.load_config()
    words = transcribe.load_words(words_path)
    edited_tokens = parse_edited_transcript(edited_txt)
    diff = diff_kept_indices(words, edited_tokens)

    pad = float(cfg.get("silence", {}).get("pad_sec", 0.12)) * 0.5
    ranges = keep_ranges(
        words, diff["kept"], pad=pad,
        tight_pause=1.2 if tight else None,
    )
    if not ranges:
        raise RuntimeError("Nothing kept after the edit - all words were deleted?")

    tl_map = None
    if tl_map_path is not None and Path(tl_map_path).exists():
        tl_map = json.loads(Path(tl_map_path).read_text(encoding="utf-8-sig"))
        fps = float(tl_map.get("timeline_fps") or 30.0)
    else:
        fps = audio_mod.probe_fps(media) or 30.0

    stem = Path(edited_txt).stem
    out_dir = Path(out_dir) if out_dir else cfgmod.state_subdir(cfg, "textcut")
    out_dir.mkdir(parents=True, exist_ok=True)

    cut = build_cut_edl(ranges, media=media, tl_map=tl_map, fps=fps,
                        title="%s textcut" % stem)
    edl_path = formats.write_edl(cut["edl_text"], out_dir / ("%s_textcut.edl" % stem))

    new_words = retime_captions(words, ranges)
    cap_cfg = cfg.get("captions", {})
    from .transcribe import build_cues
    cues = build_cues(
        new_words,
        words_per_cue=int(cap_cfg.get("words_per_cue", 4)),
        max_cue=float(cap_cfg.get("max_cue_sec", 3.0)),
        min_cue=float(cap_cfg.get("min_cue_sec", 0.6)),
        split_gap=float(cap_cfg.get("split_gap_sec", 0.45)),
    )
    srt_path = formats.write_srt(cues, out_dir / ("%s_textcut.srt" % stem)) if cues else None

    return {
        "edl": str(edl_path),
        "srt": str(srt_path) if srt_path else None,
        "kept_words": diff["kept_count"],
        "deleted_words": diff["deleted_count"],
        "added_words": diff["added"],
        "keep_ranges": ranges,
        "new_duration_sec": round(cut["new_duration"], 2),
        "events": cut["events"],
    }
