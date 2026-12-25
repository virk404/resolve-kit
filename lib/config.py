"""Config loading + suite path resolution.

All machine-specific absolute paths live in config.json (user editable).
Defaults auto-detect this machine's known locations; anything found in
config.json overrides them. Relative paths (e.g. "state", "models/x") resolve
against the suite root.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict

SUITE_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = SUITE_ROOT / "config.json"

_DEFAULTS: Dict[str, Any] = {
    "resolve": {
        "install_dir": "",
        "script_modules_dir": "",
        "python_exe": "",
    },
    "whisper": {
        "model": "large-v3",
        "device": "cuda",
        "compute_type": "int8_float16",
        "fallback_device": "cpu",
        "vad_filter": True,
        "beam_size": 5,
    },
    "captions": {
        "mode": "english",
        "words_per_cue": 4,
        "max_cue_sec": 3.0,
        "min_cue_sec": 0.6,
        "split_gap_sec": 0.45,
        "style": "",
        "textplus_max_clips": 120,
        "ass": {
            "font": "Bebas Neue",
            "font_size_1080": 96,
            "highlight_color": "&H0000E5FF",  # ASS &HAABBGGRR (yellow)
            "base_color": "&H00FFFFFF",       # white
            "outline_color": "&H00000000",
            "outline": 3,
            "shadow": 1,
            "margin_v": 90,
        },
    },
    "silence": {
        "noise_db": -35.0,
        "min_silence_sec": 0.35,
        "pad_sec": 0.12,
        "min_keep_sec": 0.8,
    },
    "scenes": {
        "threshold": 0.35,
        "min_interval_sec": 0.8,
        "max_markers": 400,
    },
    "prep": {
        "proxy_scale": 0.5,
        "sheet_cols": 4,
        "sheet_rows": 6,
        "sheet_thumb_width": 320,
    },
    "reframe": {
        "sample_fps": 2.0,
        "smoothing": 0.85,
        "face_min_size": 60,
        "pip_width": 400,
    },
    "audio": {
        "target_lufs": -14.0,
        "true_peak_db": -1.5,
        "denoise": "afftdn",
        "rnnn_model": "models/std.rnnn",
    },
    "beats": {"max_markers": 500},
    "broll": {"library_dir": "", "max_candidates": 4},
    "render": {
        "youtube": {"crf": 18, "preset": "slow", "audio_kb": 192},
        "shorts": {"crf": 18, "preset": "medium", "audio_kb": 160},
        "review": {"crf": 23, "preset": "veryfast", "audio_kb": 128},
    },
    "bins": [
        "01_A_ROLL",
        "02_B_ROLL",
        "03_AUDIO_SFX",
        "04_GFX_OVERLAYS",
        "05_TIMELINES",
    ],
    "youtube_upload": {"enabled": False},
    "state_dir": "state",
}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(path: Path = CONFIG_PATH) -> Dict[str, Any]:
    user: Dict[str, Any] = {}
    if path.exists():
        user = json.loads(path.read_text(encoding="utf-8-sig"))
    return _deep_merge(_DEFAULTS, user)


def suite_path(*parts) -> Path:
    return SUITE_ROOT.joinpath(*parts)


def abs_path(value, base: Path = SUITE_ROOT) -> Path:
    """Resolve a config value: absolute stays as-is, relative joins the suite root."""
    p = Path(str(value))
    return p if p.is_absolute() else base / p


def state_dir(cfg: Dict[str, Any]) -> Path:
    p = abs_path(cfg.get("state_dir") or "state")
    p.mkdir(parents=True, exist_ok=True)
    return p


def state_subdir(cfg: Dict[str, Any], name: str) -> Path:
    p = state_dir(cfg) / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def resolve_paths(cfg: Dict[str, Any]) -> Dict[str, Path]:
    """Frequently used resolved paths.

    Every machine-specific location comes from config.json; the only fallbacks
    are environment-derived (PROGRAMDATA for Resolve's scripting modules, and
    the interpreter running this suite for python_exe).
    """
    r = cfg.get("resolve", {})
    install_raw = str(r.get("install_dir") or "").strip()
    if not install_raw:
        raise RuntimeError(
            "resolve.install_dir is empty - set it to your DaVinci Resolve "
            "install folder in config.json"
        )
    install_dir = Path(install_raw)

    mod_raw = str(r.get("script_modules_dir") or "").strip()
    if mod_raw:
        modules_dir = Path(mod_raw)
    elif os.environ.get("PROGRAMDATA"):
        modules_dir = (Path(os.environ["PROGRAMDATA"]) / "Blackmagic Design"
                       / "DaVinci Resolve" / "Support" / "Developer" / "Scripting" / "Modules")
    else:
        modules_dir = Path()

    py_raw = str(r.get("python_exe") or "").strip()
    python_exe = Path(py_raw) if py_raw else Path(sys.executable)

    return {
        "install_dir": install_dir,
        "script_dll": install_dir / "fusionscript.dll",
        "modules_dir": modules_dir,
        "python_exe": python_exe,
    }
