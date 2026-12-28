"""Reel Recipe - rebuild a draft MP4 from the detected shots + write an EDL.

The draft re-cuts the source's own shots on the same timeline (so every second
matches the source reel), optionally removes long silent gaps (``tighten``),
bakes the matched built-in Look LUT, restores fades and normalises audio to
-14 LUFS. The EDL lists the same cuts in CMX 3600 format for Resolve.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import color as color_mod
from . import formats
from . import previews
from . import proc

TARGET_LUFS = -14.0


def _kept_segments(shots: List[Dict[str, Any]], silences: Optional[List[Tuple[float, float]]] = None,
                   tighten: bool = False) -> List[Dict[str, Any]]:
    segs: List[Dict[str, Any]] = []
    for s in shots:
        a, b = float(s.get("start") or 0.0), float(s.get("end") or 0.0)
        if b - a < 0.05:
            continue
        if not tighten or not silences:
            segs.append({"shot": s.get("index"), "src_in": a, "src_out": b})
            continue
        # Cut silent intervals out of this shot (leave a short breath either side).
        cuts: List[Tuple[float, float]] = []
        for sa, sb in silences:
            ca, cb = max(a, float(sa) + 0.10), min(b, float(sb) - 0.08)
            if cb - ca >= 0.28:
                cuts.append((ca, cb))
        cuts.sort()
        cur = a
        pieces: List[Tuple[float, float]] = []
        for ca, cb in cuts:
            if ca > cur + 0.12:
                pieces.append((cur, ca))
            cur = max(cur, cb)
        if b > cur + 0.12:
            pieces.append((cur, b))
        if not pieces:
            pieces = [(a, b)]
        for pa, pb in pieces:
            segs.append({"shot": s.get("index"), "src_in": round(pa, 3), "src_out": round(pb, 3), "tightened": True})
    return segs


def _friendly_ffmpeg_error(exc: Exception, stderr: str = "") -> str:
    msg = (stderr or str(exc) or "").strip()
    low = msg.lower()
    if isinstance(exc, FileNotFoundError) or "unable to find" in low or "no such file or directory: 'ffmpeg'" in low:
        return "ffmpeg was not found on this PC. Open Setup & Help to install it, then run Reel Recipe again."
    if "no such filter" in low:
        return "This ffmpeg build is missing a filter the draft needs (lut3d/loudnorm). The recipe files were still saved."
    tail = " | ".join(line.strip() for line in msg.splitlines()[-2:] if line.strip())
    return "The draft could not be rendered (%s). The recipe files were still saved." % (tail[:200] or "ffmpeg error")


def build_draft(media: Path, info: Dict[str, Any], shots: List[Dict[str, Any]], out_dir: Path, *,
                name: str, look_id: Optional[str] = None, tighten: bool = False,
                silences: Optional[List[Tuple[float, float]]] = None,
                fade_in: float = 0.0, fade_out: float = 0.0,
                progress: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
    """Render draft.mp4 + draft.edl into out_dir. Never raises: returns ok + note."""
    media = Path(media)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    fps = float(info.get("fps") or 30.0)
    has_audio = bool(info.get("has_audio"))
    res: Dict[str, Any] = {
        "ok": False, "file": "", "path": "", "edl": "", "edl_path": "", "duration": 0.0,
        "source_duration": float(info.get("duration") or 0.0), "segments": [], "events": [],
        "look_id": look_id or "", "look_name": "", "tightened": bool(tighten), "removed_sec": 0.0,
        "audio": has_audio, "note": "",
    }
    if look_id:
        look = color_mod.LOOK_BY_ID.get(look_id)
        if look is None:
            return dict(res, note="Unknown Look '%s' - the draft was not rendered." % look_id)
        res["look_name"] = look["name"]
    segs = _kept_segments(shots, silences, tighten)
    res["segments"] = segs
    if not segs:
        return dict(res, note="No usable shots were found, so no draft was rendered.")
    rec = 0.0
    for seg in segs:
        dur = float(seg["src_out"]) - float(seg["src_in"])
        seg["rec_in"] = round(rec, 3)
        rec += dur
        seg["rec_out"] = round(rec, 3)
    total = round(rec, 3)
    res["duration"] = total
    src_total = float(info.get("duration") or 0.0)
    res["removed_sec"] = round(max(0.0, src_total - total), 2)
    # EDL (always written, even if the MP4 fails - it is tiny and useful on its own).
    events = [{
        "src_in": s["src_in"], "src_out": s["src_out"],
        "rec_in": s["rec_in"], "rec_out": s["rec_out"],
        "clip_name": media.name,
    } for s in segs]
    res["events"] = events
    edl_path = out_dir / "draft.edl"
    try:
        edl_text = formats.build_edl(events, name or media.stem, fps)
        formats.write_edl(edl_text, edl_path)
        res["edl"], res["edl_path"] = "draft.edl", str(edl_path)
    except Exception as exc:
        res["note"] = "The EDL could not be written (%s)." % str(exc)[:120]
    # Filter graph for the MP4 draft.
    parts: List[str] = []
    for i, seg in enumerate(segs):
        a, b = float(seg["src_in"]), float(seg["src_out"])
        parts.append("[0:v]trim=start=%.3f:end=%.3f,setpts=PTS-STARTPTS[v%d]" % (a, b, i))
        if has_audio:
            parts.append("[0:a]atrim=start=%.3f:end=%.3f,asetpts=PTS-STARTPTS[a%d]" % (a, b, i))
    n = len(segs)
    if n > 1:
        cat_in = "".join(("[v%d][a%d]" % (i, i)) if has_audio else ("[v%d]" % i) for i in range(n))
        parts.append("%sconcat=n=%d:v=1:a=%d[vcat]%s" % (cat_in, n, 1 if has_audio else 0, "[acat]" if has_audio else ""))
        vcat, acat = "vcat", "acat"
    else:
        vcat, acat = "v0", "a0"
    vchain = ["scale=trunc(iw/2)*2:trunc(ih/2)*2", "setsar=1"]
    if look_id:
        try:
            lut = color_mod.look_lut_path(look_id)
            vchain.append("lut3d=file='%s'" % previews.esc_lut_path(lut))
        except Exception as exc:
            res["note"] = ((res.get("note") or "") + " The Look LUT was skipped (%s)." % str(exc)[:100]).strip()
            res["look_id"], res["look_name"] = "", ""
    fi = min(float(fade_in or 0.0), max(0.0, total * 0.3))
    fo = min(float(fade_out or 0.0), max(0.0, total * 0.3))
    if fi >= 0.1:
        vchain.append("fade=t=in:st=0:d=%.2f" % fi)
    if fo >= 0.1 and total > fo + 0.2:
        vchain.append("fade=t=out:st=%.3f:d=%.2f" % (total - fo, fo))
    vchain.append("format=yuv420p")
    parts.append("[%s]%s[vout]" % (vcat, ",".join(vchain)))
    if has_audio:
        achain = []
        if fi >= 0.1:
            achain.append("afade=t=in:st=0:d=%.2f" % fi)
        achain.append("loudnorm=I=%.1f:TP=-1.5:LRA=11" % TARGET_LUFS)
        if fo >= 0.1 and total > fo + 0.2:
            achain.append("afade=t=out:st=%.3f:d=%.2f" % (total - fo, fo))
        achain.append("aresample=44100")
        parts.append("[%s]%s[aout]" % (acat, ",".join(achain)))
    graph = ";".join(parts)
    draft_path = out_dir / "draft.mp4"
    fps_arg = str(info.get("fps_rational") or "").strip()
    try:
        if not fps_arg or "/" not in fps_arg or fps_arg.startswith("0"):
            fps_arg = "%.3f" % fps
    except Exception:
        fps_arg = "%.3f" % fps
    cmd: List[Any] = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(media),
        "-filter_complex", graph, "-map", "[vout]",
    ]
    if has_audio:
        cmd += ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2"]
    else:
        cmd += ["-an"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-r", fps_arg, "-movflags", "+faststart", "-shortest", str(draft_path)]
    if progress:
        progress("[reel recipe] Rebuilding the draft (%d shot%s%s)..." % (
            n, "" if n == 1 else "s", ", look: %s" % res["look_name"] if look_id else ""))
    stderr = ""
    try:
        cp = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=2400, encoding="utf-8", errors="replace")
        stderr = (cp.stderr or "") + (cp.stdout or "")
        if cp.returncode != 0 or not draft_path.is_file() or draft_path.stat().st_size < 1000:
            res["note"] = ((res.get("note") or "") + " " + _friendly_ffmpeg_error(RuntimeError("ffmpeg failed"), stderr)).strip()
            return res
    except Exception as exc:
        res["note"] = ((res.get("note") or "") + " " + _friendly_ffmpeg_error(exc, stderr)).strip()
        return res
    res["ok"] = True
    res["file"], res["path"] = "draft.mp4", str(draft_path)
    msg = "Draft rebuilt: %d cut%s, %.1fs" % (n, "" if n == 1 else "s", total)
    if res["tightened"]:
        msg += " (%s)" % ("removed %.1fs of silence" % res["removed_sec"] if res["removed_sec"] > 0.05
                          else "no long silent gaps found, original timing kept")
    if look_id:
        msg += ", %s baked in" % res["look_name"]
    if has_audio:
        msg += ", audio normalised to -14 LUFS"
    res["summary"] = msg + "."
    if res["tightened"] and res["removed_sec"] <= 0.05:
        res["note"] = "No long silent gaps were found, so tightening kept the original timing."
    return res
