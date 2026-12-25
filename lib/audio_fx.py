"""Audio cleanup orchestration: voice denoise + loudnorm, music ducking, beat markers."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from . import config as cfgmod, proc
from . import audio as audio_mod


def clean_voice(media, out, cfg: Optional[Dict] = None,
                denoise: Optional[str] = None) -> Path:
    """One-pass voice cleanup: denoise then normalize to the target LUFS."""
    cfg = cfg or cfgmod.load_config()
    ac = cfg.get("audio", {})
    mode = denoise or ac.get("denoise", "afftdn")
    target = float(ac.get("target_lufs", -14.0))
    peak = float(ac.get("true_peak_db", -1.5))

    if mode == "arnndn":
        model = cfgmod.abs_path(ac.get("rnnn_model", "models/std.rnnn"))
        if not model.exists():
            raise FileNotFoundError(
                "RNNoise model missing: %s (download an .rnnn model or set audio.denoise='afftdn')" % model
            )
        af = "arnndn=m='%s'" % str(model).replace("\\", "/").replace(":", "\\:")
    else:
        af = "afftdn=nr=12:nf=-25"
    af += ",loudnorm=I=%.1f:TP=%.1f:LRA=11" % (target, peak)

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    proc.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(media), "-af", af,
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        str(out),
    ])
    return out


def duck_music(voice, music, out, duck_db: float = -12.0, cfg: Optional[Dict] = None) -> Path:
    """Duck music under the voice track (sidechain compression)."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fc = (
        "[1:a]volume=1.0[m];"
        "[m][0:a]sidechaincompress=threshold=0.03:ratio=8:attack=200:release=1000[ducked]"
    )
    proc.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(voice), "-i", str(music),
        "-filter_complex", fc,
        "-map", "[ducked]",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest", str(out),
    ])
    return out


def beat_times(media, cfg: Optional[Dict] = None, max_beats: int = 500) -> List[float]:
    """Extract musical beat times via librosa (optional dependency)."""
    cfg = cfg or cfgmod.load_config()
    tmp = cfgmod.state_subdir(cfg, "tmp")
    wav = tmp / ("%s_beats.wav" % Path(media).stem)
    audio_mod.extract_wav16k(media, wav)
    try:
        times = audio_mod.detect_beats(wav, max_beats=max_beats)
    finally:
        if wav.exists():
            wav.unlink()
    return times
