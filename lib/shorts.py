"""YouTube Shorts export: short punchy cues in a vertical 1080x1920 package.

A Shorts package is one zip next to the captions containing:
  * ``<stem>.shorts.vtt``  - WebVTT for YouTube Studio / HTML5 players
  * ``<stem>.shorts.srt``  - the same short cues as SubRip (Resolve ST1)
  * ``<stem>.shorts.<style>.ass`` - vertical 1080x1920 styled captions for burn-in
  * ``<stem>.shorts.txt``  - plain transcript (copy/paste into description or edit)
  * ``HOW_TO_USE.txt``     - the exact upload/burn commands

Everything is local, stdlib-only (zipfile) and shares the Style Studio presets
with the long-form caption flow.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from . import caption_styles as cs
from . import formats

SHORTS_W = 1080
SHORTS_H = 1920
SHORTS_MAX_WORDS = 3
SHORTS_MAX_CUE = 1.9
SHORTS_MIN_CUE = 0.35
SHORTS_SPLIT_GAP = 0.34


def _clean_words(words: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for w in words or []:
        try:
            txt = str(w.get("text", "")).strip()
            if not txt:
                continue
            s, e = float(w["start"]), float(w["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if s < 0:
            s = 0.0
        if e <= s:
            e = s + 0.08
        out.append({"start": round(s, 3), "end": round(e, 3), "text": txt})
    out.sort(key=lambda w: (w["start"], w["end"]))
    return out


def shorts_cues(words: Sequence[Dict[str, Any]], style_id: Optional[str] = None,
                max_words: int = SHORTS_MAX_WORDS, max_dur: float = SHORTS_MAX_CUE,
                min_dur: float = SHORTS_MIN_CUE) -> List[Dict[str, Any]]:
    """Group word timings into Shorts-sized cues for the chosen style layout."""
    from . import transcribe  # local import avoids a cycle

    clean = _clean_words(words)
    if not clean:
        return []
    st = cs.resolve_style(style_id, None)
    layout = st.get("layout", "line")
    if layout == "word":
        return cs.cues_from_words(clean, layout="word", wpc=1)
    wpc = st.get("wpc") or max_words
    try:
        wpc = int(wpc)
    except (TypeError, ValueError):
        wpc = int(max_words)
    wpc = max(1, min(wpc, max(1, int(max_words))))
    cues = transcribe.build_cues(clean, words_per_cue=wpc, max_cue=float(max_dur),
                                 min_cue=float(min_dur), split_gap=SHORTS_SPLIT_GAP)
    return cs.add_word_timings(cues)


def _how_to(paths: Dict[str, str], style_id: str) -> str:
    ass = paths.get("ass", "")
    vtt = paths.get("vtt", "")
    srt = paths.get("srt", "")
    return "\n".join([
        "ResolveKit Studio - YouTube Shorts caption pack",
        "===============================================",
        "",
        "Format: vertical 9:16 canvas, %dx%d, short cues (max 3 words)" % (SHORTS_W, SHORTS_H),
        "Style : %s" % style_id,
        "",
        "Files in this zip",
        "-----------------",
        "1. %s" % Path(vtt).name,
        "   WebVTT - upload in YouTube Studio > Subtitles > Add > Upload file",
        "   (works for Shorts and long-form; timing is already split for vertical).",
        "2. %s" % Path(srt).name,
        "   SubRip - import into DaVinci Resolve on subtitle track ST1 (Editable in Resolve).",
        "3. %s" % Path(ass).name,
        "   Rendered styled captions for 1080x1920 (NOT editable in Resolve - burn in with ffmpeg).",
        "4. %s" % Path(paths.get("txt", "transcript.txt")).name,
        "   Plain transcript - paste into the Shorts description or reuse as a script.",
        "",
        "Burn the styled captions into a vertical clip",
        "---------------------------------------------",
        "ffmpeg -i vertical_clip.mp4 -vf \"subtitles='%s'\" -c:a copy short_final.mp4"
        % Path(ass).name.replace("\\", "/").replace(":", "\\:"),
        "",
        "Tips",
        "----",
        "- Upload at 1080x1920 (9:16) and keep the title/topic in the first line.",
        "- In YouTube Studio pick the .vtt file (not the .ass) for soft captions.",
        "- Add #Shorts to the title or description so YouTube treats it as a Short.",
        "",
    ])


def export_shorts(words: Sequence[Dict[str, Any]], outdir: Path, stem: str,
                  style_id: Optional[str] = None, style_opts: Optional[Dict[str, Any]] = None,
                  max_words: int = SHORTS_MAX_WORDS, max_dur: float = SHORTS_MAX_CUE,
                  cues_override: Optional[Sequence[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Write the Shorts pack + zip it. Returns paths and metadata (no network).

    ``cues_override`` lets the caller pass already-snapped cues (e.g. beat-synced).
    """
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    stem = str(stem or "captions")
    st = cs.resolve_style(style_id, style_opts)
    sid = st["id"]
    layout = st.get("layout", "line")
    if cues_override is not None:
        cues = [dict(c) for c in cues_override]
    elif layout == "word":
        cues = cs.cues_from_words(_clean_words(words), layout="word", wpc=1)
    else:
        wpc = st.get("wpc") or max_words
        try:
            wpc = int(wpc)
        except (TypeError, ValueError):
            wpc = int(max_words)
        wpc = max(1, min(wpc, max(1, int(max_words))))
        from . import transcribe
        cues = cs.add_word_timings(transcribe.build_cues(
            _clean_words(words), words_per_cue=wpc, max_cue=float(max_dur),
            min_cue=SHORTS_MIN_CUE, split_gap=SHORTS_SPLIT_GAP,
        ))

    base = "%s.shorts" % stem
    srt_path = formats.write_srt(cues, outdir / (base + ".srt"))
    vtt_path = formats.write_vtt(cues, outdir / (base + ".vtt"),
                                 header="ResolveKit Shorts cues (%s)" % sid)
    ass_path = cs.write_style_ass(cues, outdir / (base + "." + sid + ".ass"), sid, style_opts,
                                  width=SHORTS_W, height=SHORTS_H)
    txt_path = outdir / (base + ".txt")
    text = "\n".join(str(c.get("text", "")).strip() for c in cues if str(c.get("text", "")).strip())
    tmp_txt = txt_path.with_suffix(".txt.tmp")
    tmp_txt.write_text(text + ("\n" if text else ""), encoding="utf-8")
    tmp_txt.replace(txt_path)

    paths = {"srt": str(srt_path), "vtt": str(vtt_path), "ass": str(ass_path), "txt": str(txt_path)}
    how_path = outdir / (base + "_how_to_use.txt")
    how_path.write_text(_how_to(paths, sid), encoding="utf-8")

    zip_path = outdir / ("%s_shorts.zip" % stem)
    members = [vtt_path, srt_path, ass_path, txt_path, how_path]
    tmp_zip = zip_path.with_name(zip_path.name + ".tmp")
    try:
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for p in members:
                zf.write(p, arcname=Path(p).name)
        tmp_zip.replace(zip_path)
    finally:
        if tmp_zip.exists():
            try:
                tmp_zip.unlink()
            except OSError:
                pass

    return {
        "zip": str(zip_path),
        "zip_name": zip_path.name,
        "srt": str(srt_path),
        "vtt": str(vtt_path),
        "ass": str(ass_path),
        "txt": str(txt_path),
        "style": sid,
        "width": SHORTS_W,
        "height": SHORTS_H,
        "cue_count": len(cues),
        "max_words": int(max_words),
    }
