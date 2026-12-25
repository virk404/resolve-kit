"""FFmpeg audio operations: probe, extract, timeline stitching, silence/loudness/beats/denoise."""

from __future__ import annotations

import json as jsonlib
import re
import wave
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from . import proc

AUDIO_SR = 16000
BYTES_PER_SAMPLE = 2  # s16le mono


# --------------------------------------------------------------------------
# Probing
# --------------------------------------------------------------------------

def probe(path) -> Dict:
    text = proc.run_text([
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ])
    return jsonlib.loads(text)


def probe_duration(path) -> float:
    info = probe(path)
    fmt = info.get("format") or {}
    dur = float(fmt.get("duration") or 0.0)
    if dur <= 0:
        for st in info.get("streams", []):
            if st.get("duration"):
                dur = max(dur, float(st["duration"]))
    return dur


def probe_fps(path) -> Optional[float]:
    info = probe(path)
    for st in info.get("streams", []):
        if st.get("codec_type") == "video" and st.get("avg_frame_rate") not in (None, "0/0", "N/A"):
            num, den = st["avg_frame_rate"].split("/")
            if int(den) > 0:
                return int(num) / int(den)
    return None


def probe_size(path) -> Tuple[int, int]:
    """Return (width, height) of the first video stream."""
    info = probe(path)
    for st in info.get("streams", []):
        if st.get("codec_type") == "video" and st.get("width") and st.get("height"):
            return int(st["width"]), int(st["height"])
    raise ValueError("no video stream with size info: %s" % path)


def has_audio(path) -> bool:
    info = probe(path)
    return any(st.get("codec_type") == "audio" for st in info.get("streams", []))


# --------------------------------------------------------------------------
# WAV extraction / timeline stitching
# --------------------------------------------------------------------------

def extract_wav16k(media, out_wav: Path, progress: Optional[Callable[[str], None]] = None) -> Tuple[Path, float]:
    """Extract 16 kHz mono s16le WAV from any media file."""
    src = Path(media).resolve()
    if not src.exists():
        raise FileNotFoundError("Media file not found: %s" % src)
    if not has_audio(src):
        raise ValueError("Selected file has no audio stream: %s" % src.name)
    if progress:
        progress("Extracting 16 kHz mono WAV from %s..." % src.name)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    proc.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(src), "-vn", "-ac", "1", "-ar", str(AUDIO_SR), "-c:a", "pcm_s16le",
        str(out_wav),
    ])
    with wave.open(str(out_wav), "rb") as wf:
        dur = wf.getnframes() / float(wf.getframerate() or AUDIO_SR)
    return out_wav, dur


def _extract_pcm_slice(media_path: Path, start_sec: float, duration_sec: float, expected_samples: int) -> bytes:
    """Exact expected_samples of 16 kHz mono s16le PCM, silence-padded on shortfall."""
    target_bytes = expected_samples * BYTES_PER_SAMPLE
    if target_bytes <= 0:
        return b""
    if not media_path.exists() or not has_audio(media_path):
        return b"\x00" * target_bytes
    p = proc.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-ss", "%.6f" % max(0.0, start_sec),
        "-i", str(media_path),
        "-t", "%.6f" % max(0.0, duration_sec),
        "-vn", "-ac", "1", "-ar", str(AUDIO_SR), "-f", "s16le", "-",
    ])
    raw = p.stdout or b""
    if len(raw) % 2 == 1:
        raw = raw[:-1]
    if len(raw) > target_bytes:
        return raw[:target_bytes]
    if len(raw) < target_bytes:
        return raw + (b"\x00" * (target_bytes - len(raw)))
    return raw


def _write_silence(wf: wave.Wave_write, num_samples: int) -> None:
    chunk = AUDIO_SR
    zeros = b"\x00" * (chunk * BYTES_PER_SAMPLE)
    remaining = num_samples
    while remaining > 0:
        take = min(chunk, remaining)
        wf.writeframesraw(zeros if take == chunk else b"\x00" * (take * BYTES_PER_SAMPLE))
        remaining -= take


def stitch_timeline_wav(tl_map: Dict, out_wav: Path,
                        progress: Optional[Callable[[str], None]] = None) -> Tuple[Path, float]:
    """Build a single frame-accurate 16 kHz mono WAV matching a Resolve V1 timeline map."""
    clips = [c for c in (tl_map.get("clips") or []) if isinstance(c, dict)]
    if not clips:
        raise ValueError("timeline map contains zero clips")
    clips.sort(key=lambda c: float(c.get("timeline_start_sec") or 0.0))
    out_wav.parent.mkdir(parents=True, exist_ok=True)

    cursor = 0
    total = len(clips)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(BYTES_PER_SAMPLE)
        wf.setframerate(AUDIO_SR)
        for idx, clip in enumerate(clips, start=1):
            tl_start = max(0.0, float(clip.get("timeline_start_sec") or 0.0))
            dur_sec = max(0.0, float(clip.get("duration_sec") or 0.0))
            src_in = max(0.0, float(clip.get("source_in_sec") or 0.0))
            fp_raw = str(clip.get("file_path") or "").strip()

            clip_start = int(round(tl_start * AUDIO_SR))
            clip_dur = int(round(dur_sec * AUDIO_SR))
            if clip_dur <= 0:
                continue

            if clip_start > cursor:
                _write_silence(wf, clip_start - cursor)
                cursor = clip_start
            elif clip_start < cursor:
                overlap = cursor - clip_start
                if overlap >= clip_dur:
                    continue
                src_in += overlap / float(AUDIO_SR)
                clip_dur -= overlap
                dur_sec = clip_dur / float(AUDIO_SR)

            if progress:
                progress("Stitching V1 audio [%d/%d]: %s" % (idx, total, Path(fp_raw).name if fp_raw else "clip %d" % idx))
            if fp_raw:
                pcm = _extract_pcm_slice(Path(fp_raw), src_in, dur_sec, clip_dur)
            else:
                pcm = b"\x00" * (clip_dur * BYTES_PER_SAMPLE)
            wf.writeframesraw(pcm)
            cursor += clip_dur
    return out_wav, cursor / float(AUDIO_SR)


# --------------------------------------------------------------------------
# Silence detection
# --------------------------------------------------------------------------

def detect_silences(media, noise_db: float = -35.0, min_dur: float = 0.35) -> List[Tuple[float, float]]:
    """Return [(silence_start, silence_end), ...] using ffmpeg silencedetect."""
    text = proc.run_text([
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(media),
        "-af", "silencedetect=noise=%.1fdB:d=%.3f" % (noise_db, min_dur),
        "-f", "null", "-",
    ])
    starts: List[float] = []
    ranges: List[Tuple[float, float]] = []
    for line in text.splitlines():
        m = re.search(r"silence_start:\s*([-+]?\d+(?:\.\d+)?)", line)
        if m:
            starts.append(max(0.0, float(m.group(1))))
            continue
        m = re.search(r"silence_end:\s*([-+]?\d+(?:\.\d+)?)", line)
        if m:
            end = max(0.0, float(m.group(1)))
            if starts:
                s = starts.pop(0)
                if end > s:
                    ranges.append((s, end))
    total = probe_duration(media)
    for s in starts:  # unterminated trailing silence
        if total > s:
            ranges.append((s, total))
    return ranges


# --------------------------------------------------------------------------
# Loudness
# --------------------------------------------------------------------------

def measure_loudness(media) -> Dict[str, Optional[float]]:
    """EBU R128 integrated loudness via ffmpeg ebur128."""
    try:
        if not has_audio(media):
            return {"lufs": None, "lra": None, "true_peak_db": None, "note": "no audio stream"}
    except Exception:
        pass
    text = proc.run_text([
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(media),
        "-filter_complex", "ebur128=peak=true", "-f", "null", "-",
    ])

    def last_float(pattern: str) -> Optional[float]:
        # ebur128 logs a running "I:" from the first frame (starts at -70);
        # the final summary block is the authoritative value, so take the last.
        hits = re.findall(pattern, text)
        return float(hits[-1]) if hits else None

    return {
        "lufs": last_float(r"I:\s*([-+]?\d+(?:\.\d+)?)\s*LUFS"),
        "lra": last_float(r"LRA:\s*([-+]?\d+(?:\.\d+)?)\s*LU"),
        "true_peak_db": last_float(r"Peak:\s*([-+]?\d+(?:\.\d+)?)\s*dBFS"),
    }


def loudnorm(media, out, target_lufs: float = -14.0, true_peak: float = -1.5) -> Path:
    """Normalize loudness in one pass (dynamic mode). Video stream is copied untouched."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    src = Path(media)
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(src),
        "-af", "loudnorm=I=%.1f:TP=%.1f:LRA=11" % (target_lufs, true_peak),
    ]
    try:
        info = probe(src)
        has_video = any(st.get("codec_type") == "video" for st in info.get("streams", []))
    except Exception:
        has_video = False
    if has_video:
        cmd += ["-c:v", "copy"]
    cmd += ["-c:a", "aac", "-b:a", "192k", str(out)]
    proc.run(cmd)
    return out


# --------------------------------------------------------------------------
# Denoise
# --------------------------------------------------------------------------

def denoise_audio(media, out, mode: str = "afftdn", rnnn_model=None) -> Path:
    """Denoise: 'afftdn' (built-in FFT) or 'arnndn' (RNNoise, needs model file)."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if mode == "arnndn":
        model = Path(rnnn_model) if rnnn_model else None
        if model is None or not model.exists():
            raise FileNotFoundError(
                "arnndn needs an RNNoise model file (.rnnn). Configure audio.rnnn_model in config.json "
                "or use mode 'afftdn' (no model needed)."
            )
        af = "arnndn=m=%s" % str(model).replace("\\", "/").replace(":", "\\:")
    else:
        af = "afftdn=nr=12:nf=-25"
    proc.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(media), "-af", af,
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        str(out),
    ])
    return out


# --------------------------------------------------------------------------
# Beats (librosa, optional)
# --------------------------------------------------------------------------

def detect_beats(wav_path, max_beats: int = 500) -> List[float]:
    try:
        import librosa  # type: ignore
    except ImportError:
        raise RuntimeError("librosa is not installed: run  python -m pip install librosa")
    y, sr = librosa.load(str(wav_path), sr=16000, mono=True)
    _tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
    import numpy as np  # type: ignore
    times = librosa.frames_to_time(beat_frames, sr=sr)
    return [float(t) for t in np.asarray(times).ravel()][:max_beats]
