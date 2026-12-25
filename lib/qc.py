"""QC audit: loudness, black frames, freeze frames, caption sanity."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from . import config as cfgmod, proc
from . import audio as audio_mod, formats


def detect_black_frames(media, min_dur: float = 0.2) -> List[Dict]:
    text = proc.run_text([
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(media),
        "-vf", "blackdetect=d=%.2f:pix_th=0.10" % min_dur, "-f", "null", "-",
    ])
    out = []
    for m in re.finditer(r"black_start:(\S+)\s+black_end:(\S+)\s+black_duration:(\S+)", text):
        out.append({
            "start": float(m.group(1)), "end": float(m.group(2)),
            "duration": round(float(m.group(3)), 2),
        })
    return out


def detect_freeze_frames(media, min_dur: float = 2.0) -> List[Dict]:
    text = proc.run_text([
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(media),
        "-vf", "freezedetect=n=0.003:d=%.2f" % min_dur, "-f", "null", "-",
    ])
    out = []
    for m in re.finditer(r"freeze_start:(\S+)\s+freeze_end:(\S+)\s+freeze_duration:(\S+)", text):
        out.append({
            "start": float(m.group(1)), "end": float(m.group(2)),
            "duration": round(float(m.group(3)), 2),
        })
    return out


def audit_captions(srt_path, media_duration: float, cfg: Optional[Dict] = None) -> Dict:
    """Sanity-check an SRT against the media duration."""
    cfg = cfg or cfgmod.load_config()
    cues = formats.parse_srt(srt_path)
    issues: List[str] = []
    overlaps = 0
    too_fast = 0
    min_cue = float(cfg.get("captions", {}).get("min_cue_sec", 0.6))
    if not cues:
        return {"cue_count": 0, "issues": ["SRT is empty or could not be parsed"]}
    prev_end = None
    for cue in cues:
        dur = cue["end"] - cue["start"]
        if prev_end is not None and cue["start"] < prev_end - 0.05:
            overlaps += 1
        if cue["start"] + dur > media_duration + 1.0:
            issues.append("cue ends after media duration near t=%.1fs" % cue["start"])
        chars = len(cue["text"])
        if chars / max(0.1, dur) > 21.0 and chars > 12:
            too_fast += 1
        if dur < 0.3:
            issues.append("very short cue at t=%.1fs" % cue["start"])
        prev_end = cue["end"]
    if overlaps:
        issues.append("%d overlapping cues" % overlaps)
    if too_fast:
        issues.append("%d cues read too fast (>21 chars/sec)" % too_fast)
    shortest = min(c["end"] - c["start"] for c in cues)
    longest = max(c["end"] - c["start"] for c in cues)
    if shortest < min_cue * 0.5:
        issues.append("shortest cue is only %.2fs" % shortest)
    if longest > 6.0:
        issues.append("longest cue is %.1fs (split it?)" % longest)
    return {
        "cue_count": len(cues),
        "overlaps": overlaps,
        "too_fast": too_fast,
        "shortest_cue_sec": round(shortest, 2),
        "longest_cue_sec": round(longest, 2),
        "issues": issues,
    }


def audit(media, srt: Optional[Path] = None, cfg: Optional[Dict] = None,
          write_report: bool = True) -> Dict:
    """Full QC audit of one media file (+ optional captions)."""
    cfg = cfg or cfgmod.load_config()
    media = Path(media)
    total = audio_mod.probe_duration(media)

    report: Dict = {
        "media": str(media),
        "duration_sec": round(total, 2),
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }
    report["loudness"] = audio_mod.measure_loudness(media)
    target = float(cfg.get("audio", {}).get("target_lufs", -14.0))
    lufs = report["loudness"].get("lufs")
    no_audio = lufs is None and report["loudness"].get("note") == "no audio stream"
    if lufs is not None and abs(lufs - target) > 1.0:
        report["loudness"]["note"] = "off target (%.1f LUFS vs %.1f)" % (lufs, target)

    try:
        report["black_frames"] = detect_black_frames(media)
    except Exception as exc:
        report["black_frames"] = []
        report["black_frames_error"] = str(exc)
    try:
        report["freeze_frames"] = detect_freeze_frames(media)
    except Exception as exc:
        report["freeze_frames"] = []
        report["freeze_frames_error"] = str(exc)

    if srt is not None and Path(srt).exists():
        report["captions"] = audit_captions(srt, total, cfg)

    # Verdict
    problems = []
    if no_audio:
        problems.append("no audio")
    if lufs is not None and abs(lufs - target) > 1.0:
        problems.append("loudness")
    if report.get("black_frames"):
        problems.append("black frames")
    if report.get("freeze_frames"):
        problems.append("freeze frames")
    cap = report.get("captions") or {}
    if cap.get("issues"):
        problems.append("captions")
    report["problems"] = problems
    report["verdict"] = "PASS" if not problems else "REVIEW (%s)" % ", ".join(problems)

    if write_report:
        out_dir = cfgmod.state_subdir(cfg, "reports")
        stem = media.stem
        (out_dir / ("%s_qc.json" % stem)).write_text(
            __import__("json").dumps(report, indent=2, default=str), encoding="utf-8"
        )
        lines = [
            "QC REPORT: %s" % media.name,
            "Duration: %.1fs  |  Verdict: %s" % (total, report["verdict"]),
            ("Loudness: no audio stream (target %.1f)" % target) if no_audio
            else ("Loudness: %s LUFS integrated (target %.1f)" % (lufs, target)),
            "Black frames: %d  |  Freeze frames: %d" % (
                len(report.get("black_frames") or []),
                len(report.get("freeze_frames") or []),
            ),
        ]
        cap = report.get("captions")
        if cap:
            lines.append("Captions: %d cues, %d overlaps, issues: %s" % (
                cap.get("cue_count", 0), cap.get("overlaps", 0),
                "; ".join(cap.get("issues", [])) or "none",
            ))
        (out_dir / ("%s_qc.txt" % stem)).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report
