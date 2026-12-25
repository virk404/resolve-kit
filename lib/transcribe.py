"""Local transcription: faster-whisper -> word JSON -> SRT + ASS captions.

Modes:
  english  - clean English transcription
  hinglish - Hindi speech transcribed (language forced 'hi'), Devanagari
             transliterated to everyday Roman Hindi
  punjabi  - Punjabi speech (language forced 'pa'), Gurmukhi transliterated
             to Roman Punjabi
  auto     - let Whisper detect the language, no transliteration

Runs 100% locally on GPU (int8_float16). No cloud APIs.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import config as cfgmod
from . import formats

_MODE_LANGUAGE = {"english": "en", "hinglish": "hi", "punjabi": "pa", "auto": None}

_INDIC_RE = re.compile(r"[\u0900-\u097F\u0A00-\u0A7F]")

# --- Devanagari/Gurmukhi -> Latin ------------------------------------------
# Word + loanword maps and the fallback transliterator live in lib/hinglish.py
# so everyday Hindi words and English loanwords get their natural spellings.
from . import hinglish as _hinglish  # noqa: E402


def transliterate(text: str, script: str = "devanagari") -> str:
    """Approximate transliteration (maps first, then character fallback)."""
    return _hinglish.transliterate(text, script)


def ensure_latin(text: str, mode: str) -> str:
    """For hinglish/punjabi modes, romanize any Indic script to Latin."""
    return _hinglish.ensure_latin(text, mode)


# --------------------------------------------------------------------------
# Model
# --------------------------------------------------------------------------

_model_cache: Dict[Any, Any] = {}
_dll_handles: List[Any] = []
_GPU_HINTS = ("cublas", "cudnn", "cuda", "nvcuda", "library", "dll", "out of memory")


def _enable_cuda_dlls() -> None:
    """Make CUDA 12 / cuDNN 9 runtime DLLs discoverable for CTranslate2.

    DaVinci Resolve's install folder (resolve.install_dir in config.json) ships
    cublas64_12, cudart64_12 and cudnn64_9, so the GPU path needs no extra
    multi-GB CUDA wheel downloads.
    """
    try:
        paths = cfgmod.resolve_paths(cfgmod.load_config())
        d = paths["install_dir"]
    except Exception:
        return
    if not d.exists():
        return
    ds = str(d)
    cur = os.environ.get("PATH", "")
    if ds.lower() not in cur.lower():
        os.environ["PATH"] = ds + os.pathsep + cur
    try:
        _dll_handles.append(os.add_dll_directory(ds))
    except Exception:
        pass


def _create_model(name: str, device: str, compute_type: str):
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    if str(device).lower() != "cpu":
        _enable_cuda_dlls()
    from faster_whisper import WhisperModel  # deferred: heavy import
    return WhisperModel(name, device=device, compute_type=compute_type)


def _load_with_device(cfg_whisper: Dict, model_override: Optional[str] = None):
    """Return (model, device_actually_used); falls back to CPU if GPU init fails."""
    name = model_override or cfg_whisper.get("model") or "large-v3"
    device = cfg_whisper.get("device", "cuda")
    compute = cfg_whisper.get("compute_type", "int8_float16")
    fallback = cfg_whisper.get("fallback_device", "cpu")
    key = (name, device, compute, fallback)
    if key in _model_cache:
        return _model_cache[key]
    try:
        model = _create_model(name, device, compute)
        used = device
        print("[kit] Whisper model '%s' loaded on %s (%s)." % (name, device, compute))
    except Exception as exc:
        print("[kit] Whisper load on %s failed (%s). Falling back to %s." % (device, exc, fallback))
        model = _create_model(name, fallback, "int8")
        used = fallback
        print("[kit] Whisper model '%s' loaded on %s (int8)." % (name, fallback))
    _model_cache[key] = (model, used)
    return model, used


def load_model(cfg_whisper: Dict, model_override: Optional[str] = None):
    model, _ = _load_with_device(cfg_whisper, model_override)
    return model


# --------------------------------------------------------------------------
# Transcription
# --------------------------------------------------------------------------

def transcribe(audio_path, cfg: Optional[Dict] = None, mode: str = "auto",
               model_override: Optional[str] = None,
               progress: Optional[Callable[[str], None]] = None) -> Dict:
    """Transcribe a 16 kHz WAV. Returns {words, segment_count, language, mode}.

    CTranslate2 loads the CUDA runtime libraries lazily on first use, so a
    missing cublas/cudnn DLL only shows up when iteration starts. Any GPU
    runtime error is caught here and the same audio is retried on CPU.
    """
    cfg = cfg or cfgmod.load_config()
    wh = cfg.get("whisper", {})
    lang = _MODE_LANGUAGE.get(mode)
    if mode not in _MODE_LANGUAGE:
        raise ValueError("Unknown caption mode '%s' (use %s)" % (mode, list(_MODE_LANGUAGE)))
    model, device = _load_with_device(wh, model_override)
    if progress:
        progress("Transcribing (%s mode, model=%s, device=%s)..."
                 % (mode, model_override or wh.get("model"), device))

    def _run(m):
        segments_iter, info = m.transcribe(
            str(audio_path),
            language=lang,
            beam_size=int(wh.get("beam_size", 5)),
            word_timestamps=True,
            vad_filter=bool(wh.get("vad_filter", True)),
        )
        out_words: List[Dict] = []
        seg_count = 0
        for seg in segments_iter:
            seg_count += 1
            for w in (seg.words or []):
                raw = str(w.word).strip()
                if not raw:
                    continue
                txt = ensure_latin(raw, mode)
                if not txt:
                    continue
                out_words.append({
                    "start": round(float(w.start), 3),
                    "end": round(float(w.end), 3),
                    "text": txt,
                })
        return out_words, seg_count, info

    try:
        words, seg_count, info = _run(model)
    except Exception as exc:
        msg = str(exc).lower()
        if str(device).lower() != "cpu" and any(h in msg for h in _GPU_HINTS):
            print("[kit] GPU runtime unavailable (%s). Retrying on CPU..." % exc)
            name = model_override or wh.get("model") or "large-v3"
            ckey = (name, "cpu", "int8", str(wh.get("fallback_device", "cpu")))
            if ckey in _model_cache:
                cpu_model, _ = _model_cache[ckey]
            else:
                cpu_model = _create_model(name, "cpu", "int8")
                _model_cache[ckey] = (cpu_model, "cpu")
                print("[kit] Whisper model '%s' loaded on cpu (int8)." % name)
            words, seg_count, info = _run(cpu_model)
        else:
            raise
    return {
        "words": words,
        "segment_count": seg_count,
        "language": getattr(info, "language", None),
        "mode": mode,
    }


# --------------------------------------------------------------------------
# Word JSON persistence (input for text-based editing)
# --------------------------------------------------------------------------

def save_words(words: List[Dict], path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(words, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return path


def load_words(path: Path) -> List[Dict]:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def transcript_text(words: List[Dict], line_gap: float = 1.0, max_words: int = 14) -> str:
    """Plain-text transcript from word timings, broken into readable lines.

    Starts a new line at a pause of ``line_gap`` seconds or after ``max_words``
    words. Used by the Copy transcript button and the Shorts text file.
    """
    lines: List[str] = []
    cur: List[str] = []
    prev_end: Optional[float] = None
    for w in words or []:
        txt = str(w.get("text", "")).strip()
        if not txt:
            continue
        try:
            s = float(w.get("start", 0.0))
            e = float(w.get("end", s))
        except (TypeError, ValueError):
            s, e = 0.0, 0.0
        if cur and ((prev_end is not None and s - prev_end >= float(line_gap)) or len(cur) >= int(max_words)):
            lines.append(" ".join(cur))
            cur = []
        cur.append(txt)
        prev_end = e
    if cur:
        lines.append(" ".join(cur))
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Cue building (silence-aware, <= words_per_cue)
# --------------------------------------------------------------------------

def build_cues(words: List[Dict], words_per_cue: int = 4, max_cue: float = 3.0,
               min_cue: float = 0.6, split_gap: float = 0.45) -> List[Dict]:
    """Group word timestamps into short caption cues.

    Splits at: word-count limit, max duration, natural pauses (gap > split_gap),
    and sentence-ending punctuation.
    """
    cues: List[Dict] = []
    cur: List[Dict] = []

    def flush() -> None:
        nonlocal cur
        if cur:
            cues.append({
                "start": cur[0]["start"],
                "end": cur[-1]["end"],
                "text": " ".join(w["text"] for w in cur),
                "words": list(cur),
            })
            cur = []

    for w in words:
        if cur:
            gap = float(w["start"]) - float(cur[-1]["end"])
            span = float(w["end"]) - float(cur[0]["start"])
            if gap > split_gap or span > max_cue or len(cur) >= words_per_cue:
                flush()
        cur.append(w)
        if w["text"] and w["text"][-1] in ".!?।":
            flush()
    flush()

    # Merge too-short cues into the previous one (only across tiny gaps).
    merged: List[Dict] = []
    for cue in cues:
        dur = cue["end"] - cue["start"]
        if merged and dur < min_cue and (cue["start"] - merged[-1]["end"]) < 0.5:
            prev = merged[-1]
            prev["end"] = cue["end"]
            prev["text"] = (prev["text"] + " " + cue["text"]).strip()
            prev["words"] = prev.get("words", []) + cue.get("words", [])
            continue
        merged.append(cue)
    return merged


# --------------------------------------------------------------------------
# Full caption generation (SRT + ASS + words JSON)
# --------------------------------------------------------------------------

def generate_captions(words: List[Dict], cfg: Optional[Dict] = None, stem: str = "captions",
                     outdir: Optional[Path] = None, mode: str = "english",
                     write_ass: bool = True, style: Optional[str] = None,
                     style_opts: Optional[Dict] = None,
                     snap_beats: bool = False, beats: Optional[List[float]] = None,
                     beat_tol: Optional[float] = None,
                     shorts: bool = False, shorts_style: Optional[str] = None,
                     shorts_max_words: int = 3) -> Dict:
    """Build cues and write <stem>.words.json, <stem>.srt, <stem>.vtt and <stem>.ass.

    When a Caption Style Studio preset is requested (``style`` or
    config.captions.style) an extra styled ``<stem>.<style-id>.ass`` is written
    that matches the live preview exactly.

    ``snap_beats`` + ``beats`` moves cue start/end times toward the nearest
    musical beat (within ``beat_tol``, default 0.25 s) — the same snapping is
    applied to the styled ASS cues. ``shorts`` writes a YouTube Shorts pack
    (short cues, 9:16 ASS, VTT/SRT + zip) next to the regular files.
    """
    cfg = cfg or cfgmod.load_config()
    cap_cfg = cfg.get("captions", {})
    outdir = Path(outdir) if outdir else cfgmod.state_subdir(cfg, "captions")
    stem = stem or "captions"

    cues = build_cues(
        words,
        words_per_cue=int(cap_cfg.get("words_per_cue", 4)),
        max_cue=float(cap_cfg.get("max_cue_sec", 3.0)),
        min_cue=float(cap_cfg.get("min_cue_sec", 0.6)),
        split_gap=float(cap_cfg.get("split_gap_sec", 0.45)),
    )
    if not cues:
        return {"cues": [], "srt": None, "vtt": None, "ass": None, "style_ass": None,
                "words": None, "cue_count": 0, "style": None,
                "beats_used": 0, "beats_snapped": 0, "shorts": None}

    tol = float(cap_cfg.get("beat_tol_sec", 0.25) if beat_tol is None else beat_tol)
    beat_grid = []
    snapped_count = 0
    if snap_beats and beats:
        from . import beatsync
        beat_grid = beatsync.clean_beats(beats)
        if beat_grid:
            before = [(c["start"], c["end"]) for c in cues]
            cues = beatsync.snap_cues(cues, beat_grid, tol=tol)
            snapped_count = sum(
                1 for old, c in zip(before, cues)
                if abs(old[0] - c["start"]) > 1e-4 or abs(old[1] - c["end"]) > 1e-4
            )

    srt_path = formats.write_srt(cues, outdir / ("%s.srt" % stem))
    vtt_path = formats.write_vtt(cues, outdir / ("%s.vtt" % stem))
    words_path = save_words(words, outdir / ("%s.words.json" % stem))
    ass_path = None
    if write_ass:
        ass_path = formats.write_ass(cues, outdir / ("%s.ass" % stem), cap_cfg.get("ass", {}))

    style_id = str(style or cap_cfg.get("style") or "").strip()
    style_ass = None
    if style_id:
        from . import caption_styles as cs
        base = cs.get_style(style_id)
        st = cs.resolve_style(base["id"], style_opts)
        scues = cs.cues_from_words(
            words, layout=st.get("layout", "line"),
            wpc=cs.preferred_wpc(st, int(cap_cfg.get("words_per_cue", 4))),
        )
        if beat_grid and snap_beats:
            from . import beatsync
            scues = beatsync.snap_cues(scues, beat_grid, tol=tol)
        style_id = base["id"]
        style_ass = cs.write_style_ass(
            scues, outdir / ("%s.%s.ass" % (stem, style_id)),
            style_id, style_opts, width=1920, height=1080,
        )

    shorts_info = None
    if shorts:
        from . import caption_styles as cs2
        from . import shorts as shortsmod
        s_id = str(shorts_style or style_id or cs2.DEFAULT_STYLE).strip()
        if beat_grid and snap_beats:
            # snap the shorts cue set too (word timings stay intact)
            from . import beatsync
            s_cues = shortsmod.shorts_cues(words, s_id, max_words=shorts_max_words)
            snapped = beatsync.snap_cues(s_cues, beat_grid, tol=tol)
            shorts_info = shortsmod.export_shorts(
                words, outdir, stem, style_id=s_id, style_opts=style_opts,
                max_words=shorts_max_words, cues_override=snapped,
            )
        else:
            shorts_info = shortsmod.export_shorts(
                words, outdir, stem, style_id=s_id, style_opts=style_opts,
                max_words=shorts_max_words,
            )

    return {
        "cues": cues,
        "srt": srt_path,
        "vtt": vtt_path,
        "ass": ass_path,
        "style_ass": style_ass,
        "style": style_id or None,
        "words": words_path,
        "cue_count": len(cues),
        "beats_used": len(beat_grid),
        "beats_snapped": snapped_count,
        "shorts": shorts_info,
    }
