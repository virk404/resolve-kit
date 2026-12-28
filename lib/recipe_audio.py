"""Reel Recipe - audio breakdown (loudness, beats, speech, SFX guesses, Demucs stems).

All processing is local. Speech uses the already-cached faster-whisper model
(never triggers a download) and stems use the optional ``demucs`` package.
Every section degrades to a plain status note when a dependency or model is
missing.
"""

from __future__ import annotations

import importlib.util
import math
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import audio as audio_mod
from . import cleaner
from . import formats
from . import proc

STEM_ORDER = ["vocals", "drums", "bass", "other"]
STEM_LABELS = {"vocals": "Vocals / speech", "drums": "Drums", "bass": "Bass", "other": "Other instruments"}
WHISPER_ORDER = ["large-v3", "medium", "small", "base", "tiny"]


# --------------------------------------------------------------------------
# Optional dependency status
# --------------------------------------------------------------------------

def demucs_available() -> bool:
    try:
        return importlib.util.find_spec("demucs") is not None and importlib.util.find_spec("torch") is not None
    except (ImportError, ValueError):
        return False


def cached_whisper_models() -> List[str]:
    """Short names of faster-whisper models already in the local HF cache."""
    out: List[str] = []
    try:
        for m in cleaner.whisper_models():
            name = str(m.get("name") or "")
            short = name.split("/")[-1].replace("faster-whisper-", "")
            if short and short not in out:
                out.append(short)
    except Exception:
        pass
    return out


def pick_whisper_model(cfg: Optional[Dict[str, Any]] = None) -> str:
    """Best *cached* model: configured model first, then large -> tiny. '' when none."""
    cached = cached_whisper_models()
    if not cached:
        return ""
    want = str(((cfg or {}).get("whisper") or {}).get("model") or "large-v3")
    if want in cached:
        return want
    for m in WHISPER_ORDER:
        if m in cached:
            return m
    return cached[0]


def optional_status(cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {
        "demucs": demucs_available(),
        "rapidocr": _ocr_available(),
        "whisper_model": pick_whisper_model(cfg),
        "whisper_cached": cached_whisper_models(),
    }


def _ocr_available() -> bool:
    try:
        return importlib.util.find_spec("rapidocr_onnxruntime") is not None
    except (ImportError, ValueError):
        return False


# --------------------------------------------------------------------------
# Audio extraction + basic stats
# --------------------------------------------------------------------------

def extract_audio(media: Path, out_wav: Path, sr: int = 44100, channels: int = 2) -> Path:
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    proc.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(media),
        "-vn", "-ac", str(channels), "-ar", str(sr), "-c:a", "pcm_s16le", str(out_wav),
    ])
    return out_wav


def _bucket_rms_db(mono: "Any", sr: int, hop_sec: float = 0.25) -> Tuple[List[float], float]:
    """RMS in dBFS per hop window (list) + hop seconds."""
    import numpy as np
    hop = max(1, int(sr * hop_sec))
    n = int(len(mono) // hop)
    out: List[float] = []
    for i in range(n):
        seg = mono[i * hop:(i + 1) * hop]
        if len(seg) == 0:
            out.append(-90.0)
            continue
        rms = float(np.sqrt(np.mean(np.square(seg.astype(np.float64)))))
        out.append(round(20.0 * math.log10(max(rms, 1e-6)), 2))
    return out, hop_sec


def analyse_levels(wav_path: Path, duration: float) -> Dict[str, Any]:
    """Loudness (EBU R128) + peak/silence envelope, measured on an extracted WAV."""
    info: Dict[str, Any] = {
        "lufs": None, "lra": None, "true_peak_db": None,
        "rms_db": None, "peak_db": None, "silence_ratio": 0.0, "envelope_db": [],
        "target_note": "", "has_audio": True,
    }
    try:
        loud = audio_mod.measure_loudness(wav_path)
        info.update({k: loud.get(k) for k in ("lufs", "lra", "true_peak_db")})
    except Exception as exc:
        info["note"] = "Could not measure loudness: %s" % exc
    try:
        import numpy as np
        import soundfile as sf
        data, sr = sf.read(str(wav_path), dtype="float32", always_2d=True)
        mono = data.mean(axis=1)
        if len(mono):
            rms = float(np.sqrt(np.mean(np.square(mono.astype(np.float64)))))
            peak = float(np.max(np.abs(mono)))
            info["rms_db"] = round(20.0 * math.log10(max(rms, 1e-6)), 2)
            info["peak_db"] = round(20.0 * math.log10(max(peak, 1e-6)), 2)
            env, hop = _bucket_rms_db(mono, sr, 0.25)
            info["envelope_db"] = env[:400]
            quiet = sum(1 for v in env if v < -45.0)
            info["silence_ratio"] = round(quiet / float(max(1, len(env))), 3)
    except Exception as exc:
        info.setdefault("note", "")
        if exc:
            info["note"] = (info["note"] + " " if info["note"] else "") + "Level scan skipped: %s" % exc
    lufs = info.get("lufs")
    if lufs is None:
        info["target_note"] = "Loudness could not be measured (the reel may have no audio track)."
    elif lufs < -19:
        info["target_note"] = "Quieter than social platforms expect (about %.1f LUFS) - the draft is normalised to -14 LUFS." % lufs
    elif lufs > -10:
        info["target_note"] = "Hot mix (about %.1f LUFS) - platforms may turn it down. The draft is normalised to -14 LUFS." % lufs
    else:
        info["target_note"] = "Healthy social loudness (%.1f LUFS, close to the -14 LUFS target)." % lufs
    return info


# --------------------------------------------------------------------------
# Beats + tempo
# --------------------------------------------------------------------------

_TEMPO_LABELS = [(80.0, "Slow"), (100.0, "Laid-back"), (120.0, "Steady groove"), (140.0, "Upbeat"), (1e9, "High-energy")]


def tempo_label(bpm: Optional[float]) -> str:
    if not bpm:
        return ""
    for lim, name in _TEMPO_LABELS:
        if float(bpm) < lim:
            return name
    return ""


def beat_analysis(wav_path: Path) -> Dict[str, Any]:
    out: Dict[str, Any] = {"bpm": None, "beats": [], "tempo_label": "", "available": False}
    try:
        import numpy as np
        import librosa
        y, sr = librosa.load(str(wav_path), sr=22050, mono=True)
        if len(y) < sr * 1.5:
            out["note"] = "Clip is too short for beat tracking."
            return out
        tempo, beats = librosa.beat.beat_track(y=y, sr=sr, units="time")
        bpm = float(np.atleast_1d(tempo)[0]) if tempo is not None else 0.0
        # Fold half/double-time estimates into a musical 70-180 range.
        if bpm > 0:
            while bpm < 70.0:
                bpm *= 2.0
            while bpm > 180.0:
                bpm /= 2.0
        times = [round(float(t), 3) for t in beats if 0.0 <= float(t)]
        out.update({
            "bpm": round(bpm, 1) if bpm > 0 else None,
            "beats": times[:400],
            "tempo_label": tempo_label(bpm if bpm > 0 else None),
            "available": bool(times),
        })
        if times:
            gaps = [b - a for a, b in zip(times, times[1:]) if b - a > 0.05]
            if gaps:
                med = sorted(gaps)[len(gaps) // 2]
                out["beat_interval"] = round(med, 3)
        # Onset strength envelope (for SFX guesses).
        onset_env = librosa.onset.onset_strength(y=y, sr=sr)
        out["_onset_env"] = onset_env
        out["_sr"] = sr
    except Exception as exc:
        out["note"] = "Beat tracking skipped: %s" % exc
    return out


def _beat_sync(cut_times: List[float], beats: List[float], tol: float = 0.12) -> Dict[str, Any]:
    if not cut_times or not beats:
        return {"cut_on_beat_pct": None, "cuts_on_beat": 0, "cut_on_beat": []}
    import bisect
    flags: List[bool] = []
    for t in cut_times:
        i = bisect.bisect_left(beats, t)
        cands = [beats[j] for j in (i - 1, i) if 0 <= j < len(beats)]
        flags.append(bool(cands) and min(abs(b - t) for b in cands) <= tol)
    n = sum(1 for f in flags if f)
    return {"cut_on_beat_pct": int(round(100.0 * n / len(cut_times))), "cuts_on_beat": n, "cut_on_beat": flags}


# --------------------------------------------------------------------------
# SFX guesses (heuristic, low confidence)
# --------------------------------------------------------------------------

def sfx_candidates(mono_path: Path, beats: List[float], duration: float, limit: int = 8) -> List[Dict[str, Any]]:
    """Short distinctive transients that are probably added SFX (whoosh / impact / riser)."""
    try:
        import numpy as np
        import librosa
        y, sr = librosa.load(str(mono_path), sr=22050, mono=True)
        if len(y) < sr * 1.0:
            return []
        hop = 512
        onset_env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
        if onset_env.size < 8:
            return []
        times = librosa.frames_to_time(np.arange(len(onset_env)), sr=sr, hop_length=hop)
        thr = float(np.mean(onset_env) + 1.15 * np.std(onset_env))
        if thr <= 0:
            return []
        peaks = librosa.util.peak_pick(onset_env, pre_max=4, post_max=4, pre_avg=10, post_avg=10,
                                       delta=max(0.25 * float(np.mean(onset_env)), 0.1), wait=10)
        cands = []
        for pk in peaks:
            strength = float(onset_env[pk])
            if strength < thr:
                continue
            t = float(times[pk])
            if t < 0.15 or t > duration - 0.2:
                continue
            cands.append((strength, t))
        if not cands:
            return []
        cands.sort(key=lambda x: -x[0])
        picked = []
        for strength, t in cands:
            if any(abs(t - p) < 0.30 for p in picked):
                continue
            picked.append(t)
            if len(picked) >= limit * 2:
                break
        picked.sort()

        def band_energy(a: float, b: float) -> Optional[Dict[str, float]]:
            i0, i1 = int(max(0.0, a) * sr), int(min(len(y) / float(sr), b) * sr)
            if i1 - i0 < 256:
                return None
            seg = y[i0:i1] * np.hanning(i1 - i0)
            spec = np.abs(np.fft.rfft(seg)) ** 2
            freqs = np.fft.rfftfreq(len(seg), d=1.0 / sr)
            tot = float(spec.sum()) + 1e-12
            low = float(spec[freqs < 160].sum()) / tot
            mid = float(spec[(freqs >= 160) & (freqs < 2500)].sum()) / tot
            high = float(spec[freqs >= 2500].sum()) / tot
            cent = float((freqs * spec).sum() / tot)
            return {"low": low, "mid": mid, "high": high, "centroid": cent, "rms": float(np.sqrt(np.mean(seg ** 2)))}

        out: List[Dict[str, Any]] = []
        for t in picked:
            pre = band_energy(t - 0.22, t - 0.03)
            atk = band_energy(t, t + 0.14)
            tail = band_energy(t + 0.20, t + 0.42)
            rise = band_energy(t - 0.55, t - 0.10)
            if not (pre and atk and tail and rise):
                continue
            # Skip anything sitting on the beat grid: those are almost always drum hits.
            if beats and min(abs(b - t) for b in beats) <= 0.07:
                continue
            kind = None
            label = None
            note = ""
            atk_cent, pre_cent = atk["centroid"], pre["centroid"]
            e_atk = atk["rms"] + 1e-9
            e_tail = tail["rms"] + 1e-9
            e_pre = pre["rms"] + 1e-9
            transient = e_atk > 1.8 * e_pre and e_atk > 1.25 * e_tail
            if transient and atk["low"] > 0.62 and atk["low"] > pre["low"] * 1.25:
                kind, label = "impact", "Impact / thud (guess)"
                note = "Short low-end hit. Layer a sub boom or kick accent here."
            elif transient and (atk["high"] > pre["high"] * 1.35 or atk_cent > pre_cent * 1.35) and tail["rms"] < atk["rms"]:
                kind, label = "whoosh", "Whoosh / swipe (guess)"
                note = "Fast bright transient that fades quickly. Try a transition whoosh at this cut."
            elif atk["rms"] > 2.2 * rise["rms"] and atk["high"] > 0.18:
                kind, label = "riser", "Riser / build-up (guess)"
                note = "Energy builds into a hit. Try a riser that ends on this point."
            elif transient and atk["mid"] > 0.5 and (atk["high"] > pre["high"] * 1.2 or atk["low"] > pre["low"] * 1.2):
                kind, label = "pop", "Pop / accent (guess)"
                note = "Short broadband accent. Could be a pop, clap or word punch."
            if kind is None:
                continue
            gain = round(20.0 * math.log10(max(e_atk, 1e-9)) - 6.0, 1)
            out.append({
                "t": round(t, 2), "type": kind, "label": label, "note": note,
                "gain_db": gain, "confidence": "low",
            })
        out.sort(key=lambda x: x["t"])
        return out[:limit]
    except Exception:
        return []


# --------------------------------------------------------------------------
# Speech (cached faster-whisper models only; never downloads)
# --------------------------------------------------------------------------

def words_to_segments(words: List[Dict[str, Any]], gap: float = 0.55, max_words: int = 14) -> List[Dict[str, Any]]:
    segs: List[Dict[str, Any]] = []
    cur: List[Dict[str, Any]] = []
    for w in words or []:
        txt = str(w.get("text") or "").strip()
        if not txt:
            continue
        if cur:
            prev_end = float(cur[-1].get("end") or 0.0)
            if float(w.get("start") or 0.0) - prev_end >= gap or len(cur) >= max_words:
                segs.append({"start": float(cur[0]["start"]), "end": float(cur[-1]["end"]),
                             "text": " ".join(str(x["text"]).strip() for x in cur)})
                cur = []
        cur.append(w)
    if cur:
        segs.append({"start": float(cur[0]["start"]), "end": float(cur[-1]["end"]),
                     "text": " ".join(str(x["text"]).strip() for x in cur)})
    return segs


def _transcribe_raw(wav16: Path, cfg: Dict[str, Any], model_name: str, progress=None) -> Dict[str, Any]:
    """Transcribe with a cached faster-whisper model, keeping text in its own language.

    Unlike the caption tools (which romanise Hindi/Punjabi), Reel Recipe wants the
    raw words so Devanagari / Gurmukhi / etc. are never flattened to '?'.
    """
    from . import transcribe as tr_mod
    wh = cfg.get("whisper") or {}
    model, device = tr_mod._load_with_device(wh, model_name)
    if progress:
        progress("[reel recipe] Listening to speech (cached model: %s, %s)..." % (model_name, device))

    def _run(m):
        segments_iter, info = m.transcribe(
            str(wav16), language=None, beam_size=int(wh.get("beam_size", 5)),
            word_timestamps=True, vad_filter=bool(wh.get("vad_filter", True)),
        )
        words: List[Dict[str, Any]] = []
        for seg in segments_iter:
            for w in (seg.words or []):
                raw = str(w.word).strip()
                if not raw:
                    continue
                words.append({"start": round(float(w.start), 3), "end": round(float(w.end), 3), "text": raw})
        return words, info

    try:
        words, info = _run(model)
    except Exception as exc:
        msg = str(exc).lower()
        if str(device).lower() != "cpu" and any(h in msg for h in tr_mod._GPU_HINTS):
            cpu_model = tr_mod._create_model(model_name, "cpu", "int8")
            words, info = _run(cpu_model)
        else:
            raise
    lang = str(getattr(info, "language", "") or "")
    prob = getattr(info, "language_probability", None)
    return {"words": words, "language": lang, "language_probability": prob}


def speech_analysis(media: Path, wav16: Path, duration: float, cfg: Dict[str, Any],
                    progress=None, skip: bool = False) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "status": "skipped", "note": "", "model": "", "language": "", "language_probability": None,
        "words": 0, "speech_sec": 0.0, "coverage_pct": 0.0, "segments": [], "transcript": "",
    }
    if skip:
        out["note"] = "Speech recognition was turned off for this run."
        return out
    model = pick_whisper_model(cfg)
    if not model:
        out["status"] = "unavailable"
        out["note"] = ("No speech model is downloaded yet. Open Setup & Help and press "
                       "\"Download speech model now\" to let Reel Recipe read what is being said.")
        return out
    out["model"] = model
    try:
        tr = _transcribe_raw(wav16, cfg, model, progress=progress)
        words = [w for w in (tr.get("words") or []) if str(w.get("text") or "").strip()]
        segs = words_to_segments(words)
        speech_sec = sum(max(0.0, float(s["end"]) - float(s["start"])) for s in segs)
        lang = str(tr.get("language") or "")
        prob = tr.get("language_probability")
        out.update({
            "status": "done",
            "language": lang,
            "language_probability": round(float(prob), 3) if isinstance(prob, (int, float)) else None,
            "words": len(words),
            "speech_sec": round(speech_sec, 2),
            "coverage_pct": round(100.0 * speech_sec / max(0.1, duration), 1),
            "segments": [{"start": round(s["start"], 2), "end": round(s["end"], 2), "text": s["text"]} for s in segs],
            "transcript": " ".join(str(w["text"]) for w in words),
        })
        if not words:
            out["note"] = "No speech was detected - this reel looks music-led or text-led."
    except Exception as exc:
        out["status"] = "failed"
        out["note"] = "Speech recognition could not run (%s). Everything else in the recipe is unaffected." % str(exc)[:160]
    return out


# --------------------------------------------------------------------------
# Stems (optional Demucs)
# --------------------------------------------------------------------------

def _rms_share_db(mono) -> float:
    import numpy as np
    if len(mono) == 0:
        return -90.0
    return float(20.0 * math.log10(max(float(np.sqrt(np.mean(np.square(mono.astype(np.float64))))), 1e-6)))


def separate_stems(wav_path: Path, out_dir: Path, progress=None, device: Optional[str] = None) -> Dict[str, Any]:
    """Run htdemucs separation and save 4 WAV stems. Returns status + paths."""
    out: Dict[str, Any] = {"status": "unavailable", "note": "", "model": "htdemucs", "tracks": [], "paths": {}}
    if not demucs_available():
        out["note"] = "Demucs is not installed, so the audio was not split into stems. Install it with: pip install demucs"
        return out
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = out_dir / ".tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    last_exc = None
    for dev in ([device] if device else [None, "cpu"]):
        try:
            import torch
            from demucs.api import Separator, save_audio
            use_dev = dev or ("cuda" if torch.cuda.is_available() else "cpu")
            if progress:
                progress("[reel recipe] Splitting audio into stems with Demucs (%s)..." % use_dev)
            try:
                sep = Separator(model="htdemucs", device=use_dev, shifts=1, overlap=0.25, progress=False)
            except Exception:
                if use_dev != "cuda":
                    raise
                use_dev = "cpu"
                if progress:
                    progress("[reel recipe] GPU unavailable for Demucs - using CPU (slower).")
                sep = Separator(model="htdemucs", device="cpu", shifts=1, overlap=0.25, progress=False)
            _origin, separated = sep.separate_audio_file(str(wav_path))
            paths: Dict[str, str] = {}
            for name in STEM_ORDER:
                if name not in separated:
                    continue
                target = tmp_dir / ("%s.wav" % name)
                save_audio(separated[name], str(target), samplerate=sep.samplerate)
                final = out_dir / ("%s.wav" % name)
                try:
                    target.replace(final)
                except OSError:
                    final = target
                paths[name] = str(final)
            if not paths:
                raise RuntimeError("Demucs returned no stems")
            out.update({"status": "done", "paths": paths})
            return out
        except Exception as exc:  # try next device / report
            last_exc = exc
            continue
    out["status"] = "failed"
    msg = str(last_exc or "unknown error")
    if any(h in msg.lower() for h in ("download", "url", "connection", "timed out", "offline", "name or service")):
        out["note"] = ("Demucs could not fetch its model weights (first use needs about 80 MB, one time). "
                       "Stems were skipped; everything else still works.")
    else:
        out["note"] = "Demucs stem separation failed (%s). Stems were skipped." % msg[:160]
    return out


def summarise_stems(stems: Dict[str, Any], duration: float, mix_wav: Path) -> Dict[str, Any]:
    """Add energy shares, presence and a per-second activity timeline to stems."""
    paths = stems.get("paths") or {}
    res = {k: v for k, v in stems.items() if k != "paths"}
    res["tracks"] = []
    res["timeline"] = []
    if stems.get("status") != "done" or not paths:
        return res
    try:
        import numpy as np
        import soundfile as sf
        mono: Dict[str, Any] = {}
        sr_ref = 44100
        for name in STEM_ORDER:
            if name not in paths:
                continue
            data, sr = sf.read(paths[name], dtype="float32", always_2d=True)
            sr_ref = sr
            mono[name] = data.mean(axis=1)
        if not mono:
            return res
        n = min(len(v) for v in mono.values())
        sq = {k: float(np.mean(np.square(v[:n].astype(np.float64)))) for k, v in mono.items()}
        total_sq = sum(sq.values()) or 1e-12
        shares = {k: v / total_sq for k, v in sq.items()}
        # 1-second activity buckets (max 90).
        bucket = max(1.0, float(duration) / 90.0) if duration > 0 else 1.0
        nb = max(1, int(math.ceil(float(duration) / bucket)))
        timeline = []
        for i in range(nb):
            a, b = int(i * bucket * sr_ref), int(min(n, (i + 1) * bucket * sr_ref))
            if b <= a:
                continue
            row: Dict[str, Any] = {"t": round(i * bucket, 2)}
            for k, v in mono.items():
                rms = float(np.sqrt(np.mean(np.square(v[a:b].astype(np.float64)))))
                row[k] = round(min(1.0, rms / 0.22), 2)
            timeline.append(row)
        notes = {
            "vocals": "Speech / singing energy.",
            "drums": "Percussion and kick/snare transients.",
            "bass": "Low-end foundation.",
            "other": "Synths, guitars, pads and other instruments.",
        }
        for name in STEM_ORDER:
            if name not in shares:
                continue
            pct = int(round(shares[name] * 100.0))
            res["tracks"].append({
                "id": name, "name": STEM_LABELS.get(name, name),
                "path": paths[name], "share_pct": pct, "present": shares[name] >= 0.04,
                "energy_db": round(10.0 * math.log10(max(sq[name], 1e-12)), 1),
                "note": notes.get(name, ""),
            })
        res["timeline"] = timeline
        res["bucket_sec"] = round(bucket, 2)
        # Short human summary.
        vocals_pct = int(round(100.0 * shares.get("vocals", 0.0)))
        drums_pct = int(round(100.0 * shares.get("drums", 0.0)))
        other_pct = int(round(100.0 * (shares.get("other", 0.0) + shares.get("bass", 0.0))))
        res["summary"] = ("Vocals carry about %d%% of the audio energy; drums %d%%, bass + other instruments %d%%."
                          % (vocals_pct, drums_pct, other_pct))
        res["music_share"] = round(shares.get("drums", 0.0) + shares.get("bass", 0.0) + shares.get("other", 0.0), 3)
        if vocals_pct >= 92:
            res["feel"] = "Voice-only mix - no music bed was detected."
        elif vocals_pct >= 35 and drums_pct < 25:
            res["feel"] = "Voice-led mix with a light music bed."
        elif drums_pct + shares.get("bass", 0.0) * 100.0 >= 45:
            res["feel"] = "Beat-driven mix - drums and bass carry the track."
        elif vocals_pct >= 20:
            res["feel"] = "Balanced mix of voice and music."
        else:
            res["feel"] = "Music-led mix with no clear voice."
    except Exception as exc:
        res["note"] = ((res.get("note") or "") + " Could not summarise stems: %s" % exc).strip()
    return res


def _demucs_bpm(stems: Dict[str, Any]) -> Optional[float]:
    paths = stems.get("paths") or {}
    if not paths.get("drums"):
        return None
    try:
        res = beat_analysis(Path(paths["drums"]))
        return res.get("bpm")
    except Exception:
        return None


# --------------------------------------------------------------------------
# Full audio pass
# --------------------------------------------------------------------------

def analyze(media: Path, duration: float, cfg: Dict[str, Any], work_dir: Path,
            want_stems: bool = True, want_speech: bool = True, progress=None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Return (audio_block, extras). extras carries wav paths for later steps."""
    audio: Dict[str, Any] = {
        "available": False, "has_audio": False,
        "loudness": {}, "bpm": None, "tempo_label": "", "beats": [],
        "music": {"present": False, "summary": "", "mood": "", "confidence": "medium"},
        "stems": {"status": "skipped", "note": "Not requested.", "tracks": [], "timeline": []},
        "speech": {"status": "skipped", "note": "Not requested.", "segments": [], "transcript": ""},
        "sfx": [], "sfx_note": "", "beat_sync": {"cut_on_beat_pct": None},
    }
    extras: Dict[str, Any] = {"stems": {}}
    try:
        has_audio = audio_mod.has_audio(media)
    except Exception:
        has_audio = False
    audio["has_audio"] = bool(has_audio)
    if not has_audio:
        audio["note"] = "This reel has no audio track - audio, stems, SFX and speech sections were skipped."
        if want_stems:
            audio["stems"] = {"status": "skipped", "note": "No audio track.", "tracks": [], "timeline": []}
        if want_speech:
            audio["speech"] = {"status": "skipped", "note": "No audio track.", "segments": [], "transcript": ""}
        audio["music"] = {"present": False, "summary": "No audio track.", "mood": "", "confidence": "high"}
        return audio, extras
    audio["available"] = True
    work_dir = Path(work_dir)
    wav44 = work_dir / "audio_44k.wav"
    wav16 = work_dir / "audio_16k.wav"
    try:
        if progress:
            progress("[reel recipe] Reading the audio track...")
        extract_audio(media, wav44, sr=44100, channels=2)
        audio_mod.extract_wav16k(media, wav16)
    except Exception as exc:
        audio["available"] = False
        audio["note"] = "Could not read the audio track (%s). Audio sections were skipped." % exc
        if want_stems:
            audio["stems"] = {"status": "failed", "note": audio["note"], "tracks": [], "timeline": []}
        if want_speech:
            audio["speech"] = {"status": "failed", "note": audio["note"], "segments": [], "transcript": ""}
        return audio, extras
    extras["wav44"] = str(wav44)
    extras["wav16"] = str(wav16)
    audio["loudness"] = analyse_levels(wav44, duration)
    # Beats + tempo from the stereo mix.
    if progress:
        progress("[reel recipe] Finding the beat...")
    beats = beat_analysis(wav44)
    audio["bpm"] = beats.get("bpm")
    audio["tempo_label"] = beats.get("tempo_label") or ""
    audio["beats"] = beats.get("beats") or []
    audio["beat_note"] = beats.get("note") or ""
    bpm = audio.get("bpm")
    if bpm:
        mood = audio["tempo_label"] or "Steady"
        audio["music"] = {
            "present": True,
            "summary": "%s tempo - about %.0f BPM." % (mood, float(bpm)),
            "mood": mood, "confidence": "medium",
        }
    else:
        audio["music"] = {"present": False, "summary": "No clear beat grid detected (the track may be free-tempo or quiet).",
                          "mood": "", "confidence": "low"}
    # Stems first: whether a real music bed exists decides how much to trust the beat estimate.
    stems: Dict[str, Any] = {"status": "skipped", "note": "Stem separation was turned off for this run.", "tracks": [], "timeline": []}
    if want_stems:
        if progress:
            progress("[reel recipe] Checking stem separation (Demucs)...")
        stems = separate_stems(wav44, work_dir / "stems", progress=progress)
        if stems.get("status") == "done":
            stems = summarise_stems(stems, duration, wav44)
    voices_only = False
    if stems.get("status") == "done":
        music_share = float(stems.get("music_share") or 0.0)
        if music_share < 0.12:
            voices_only = True
            audio["bpm"] = None
            audio["tempo_label"] = ""
            audio["beats"] = []
            audio["beat_note"] = "The stems are almost all vocals, so no music beat grid is reported."
            audio["music"] = {"present": False, "summary": "No music bed detected by the stems - the audio is voice only.",
                              "mood": "", "confidence": "high"}
            stems["bpm_drums"] = None
        else:
            dbpm = _demucs_bpm(stems)
            if dbpm:
                stems["bpm_drums"] = dbpm
                stems["bpm_drums_label"] = tempo_label(dbpm)
                if not audio.get("bpm"):
                    audio["bpm"] = dbpm
                    audio["tempo_label"] = tempo_label(dbpm)
                    audio["beat_note"] = "Beat estimate came from the separated drum stem."
            base = audio.get("music", {}).get("summary") or ""
            feel = stems.get("feel") or ""
            audio["music"] = {
                "present": bool(audio.get("bpm")),
                "summary": (" ".join(x for x in (base, feel) if x)).strip(),
                "mood": audio.get("tempo_label") or "",
                "confidence": "high" if audio.get("bpm") else "low",
            }
    else:
        # No stems: librosa's estimate came from the full mix (speech can skew it).
        bpm = audio.get("bpm")
        if bpm:
            audio["music"] = {
                "present": True,
                "summary": "%s tempo - about %.0f BPM (estimated from the full mix; stems were not separated, so speech can push this off)." % (
                    audio.get("tempo_label") or "Steady", float(bpm)),
                "mood": audio.get("tempo_label") or "", "confidence": "low",
            }
        else:
            audio["music"] = {"present": False,
                              "summary": "No clear beat grid detected (the track may be free-tempo, quiet or voice-led).",
                              "mood": "", "confidence": "low"}
    audio["stems"] = {k: v for k, v in stems.items() if k not in ("paths",)}
    extras["stems"] = stems
    # SFX guesses (skip the beat grid when the mix is voice-only so word punches can show up).
    if progress:
        progress("[reel recipe] Looking for sound-effect hits...")
    audio["sfx"] = sfx_candidates(wav44, [] if voices_only else audio["beats"], duration)
    if audio["sfx"]:
        audio["sfx_note"] = ("%d possible sound-effect hit(s) found away from the beat grid. "
                             "These are guesses from the waveform - listen before copying." % len(audio["sfx"]))
    else:
        audio["sfx_note"] = "No obvious standalone SFX hits found (normal if the music or voice covers them)."
    # Speech.
    if want_speech:
        audio["speech"] = speech_analysis(media, wav16, duration, cfg, progress=progress, skip=False)
    else:
        audio["speech"] = {"status": "skipped", "note": "Speech recognition was turned off for this run.",
                           "segments": [], "transcript": "", "model": "", "language": ""}
    return audio, extras


def apply_beat_sync(audio: Dict[str, Any], cut_times: List[float]) -> None:
    sync = _beat_sync(cut_times, audio.get("beats") or [])
    audio["beat_sync"] = sync


# --------------------------------------------------------------------------
# Silence gaps (used when tightening pauses in the draft)
# --------------------------------------------------------------------------

def silent_gaps(media: Path, noise_db: float = -34.0, min_dur: float = 0.7) -> List[Tuple[float, float]]:
    try:
        return audio_mod.detect_silences(media, noise_db=noise_db, min_dur=min_dur)
    except Exception:
        return []
