"""Beat grid helpers: snap caption cues and keyframes to musical beats.

Uses the same optional librosa detector as Audio FX (``audio_fx.beat_times``).
Every helper is pure and deterministic so the snapping logic can be tested
without audio: pass a list of beat timestamps in seconds.

Design rules for snapping:
  * only move a boundary when a beat is within ``tol`` seconds;
  * never let a cue start before the previous cue ends + ``min_gap``;
  * never let a cue get shorter than ``min_dur``;
  * keep the order of cues; boundaries never cross.
When librosa or ffmpeg is unavailable the caller gets an empty beat list and
everything is left untouched (graceful fallback).
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence


def clean_beats(beats: Optional[Iterable[Any]]) -> List[float]:
    """Return a sorted, de-duplicated list of finite positive beat times."""
    out: List[float] = []
    for b in beats or []:
        try:
            t = float(b)
        except (TypeError, ValueError):
            continue
        if t >= 0 and (not out or t > out[-1] + 1e-6):
            out.append(t)
    return out


def nearest_beat(t: float, beats: Sequence[float]) -> Optional[float]:
    """Closest beat to ``t`` (or None when there are no beats)."""
    if not beats:
        return None
    t = float(t)
    # linear scan is plenty fast for a few hundred beats and avoids importing bisect
    best = None
    best_d = None
    for b in beats:
        d = abs(float(b) - t)
        if best_d is None or d < best_d:
            best_d = d
            best = float(b)
    return best


def snap_time(t: float, beats: Optional[Sequence[float]], tol: float = 0.25,
              lo: Optional[float] = None, hi: Optional[float] = None) -> float:
    """Snap one time to the nearest beat within tolerance, clamped to [lo, hi]."""
    t = float(t)
    nb = nearest_beat(t, beats or [])
    if nb is not None and abs(nb - t) <= max(0.0, float(tol)):
        t = nb
    if lo is not None and t < lo:
        t = float(lo)
    if hi is not None and t > hi:
        t = float(hi)
    return round(max(0.0, t), 3)


def snap_cues(cues: Sequence[Dict[str, Any]], beats: Optional[Sequence[float]],
              tol: float = 0.25, min_dur: float = 0.35,
              min_gap: float = 0.04) -> List[Dict[str, Any]]:
    """Return a copy of ``cues`` with start/end snapped toward nearby beats.

    Each cue's start and end are snapped independently, then validated:
    start must be >= previous end + min_gap and end >= start + min_dur
    (within the original cue's natural room). Cues never reorder or overlap.
    Any "words" list on a cue is left untouched (word timings stay exact).
    """
    grid = clean_beats(beats)
    out: List[Dict[str, Any]] = [dict(c) for c in cues]
    if not grid:
        return out
    gap = max(0.0, float(min_gap))
    n = len(out)
    prev_end: Optional[float] = None
    for i, c in enumerate(out):
        try:
            s0 = float(c.get("start", 0.0))
            e0 = float(c.get("end", s0))
        except (TypeError, ValueError):
            continue
        if e0 < s0:
            e0 = s0
        dur0 = e0 - s0
        if dur0 > 0:
            min_len = max(0.05, min(dur0, float(min_dur)))
        else:
            min_len = max(0.05, float(min_dur))
        next_s0: Optional[float] = None
        if i + 1 < n:
            try:
                next_s0 = float(out[i + 1].get("start"))
            except (TypeError, ValueError, KeyError):
                next_s0 = None
        floor = (prev_end + gap) if prev_end is not None else 0.0

        # --- start: snap only if the beat stays clear of the previous cue and
        #     leaves the cue at least min(min_dur, original duration) long.
        s1 = s0
        nb_s = nearest_beat(s0, grid)
        if nb_s is not None and abs(nb_s - s0) <= float(tol) and nb_s >= 0:
            if nb_s >= floor - 1e-9 and nb_s <= e0 - min_len + 1e-9:
                s1 = nb_s
        if s1 < floor - 1e-9:  # original cues overlapped; restore ordering
            s1 = floor

        # --- end: snap only if it keeps the minimum duration and does not
        #     run into the next cue's original start.
        e1 = e0
        nb_e = nearest_beat(e0, grid)
        if nb_e is not None and abs(nb_e - e0) <= float(tol):
            ok = nb_e >= s1 + min_len - 1e-9
            if ok and next_s0 is not None and nb_e > next_s0 - gap + 1e-9:
                ok = False
            if ok:
                e1 = nb_e
        if e1 < s1 + min_len - 1e-9:
            e1 = s1 + min_len
        if e1 <= s1:
            e1 = s1 + 0.05

        new_s = round(max(0.0, s1), 3)
        new_e = round(e1, 3)
        if new_s != round(s0, 3) or new_e != round(e0, 3):
            c["snapped"] = True
        c["start"] = new_s
        c["end"] = new_e
        prev_end = new_e
    return out


def snap_keyframes(keyframes: Sequence[Dict[str, Any]], beats: Optional[Sequence[float]],
                   tol: float = 0.18, duration: Optional[float] = None,
                   min_gap: float = 0.08) -> List[Dict[str, Any]]:
    """Snap time-ramp keyframes ({"time"/"t": sec, ...}) to the nearest beat.

    The first keyframe (t=0) and the final keyframe stay put when they sit at
    the clip edges; interior points may move within ``tol`` while preserving
    order and a minimum gap between neighbours. Values (speed/label) are kept.
    """
    grid = clean_beats(beats)
    out = [dict(k) for k in keyframes]
    if not grid or len(out) < 2:
        return out

    def get_t(k: Dict[str, Any]) -> float:
        return float(k.get("time", k.get("t", 0.0)))

    def set_t(k: Dict[str, Any], v: float) -> None:
        if "time" in k or "t" not in k:
            k["time"] = round(v, 3)
        else:
            k["t"] = round(v, 3)

    times = [get_t(k) for k in out]
    n = len(times)
    snapped = [t for t in times]
    # Decide target times first (interior points only).
    for i in range(1, n - 1):
        nb = nearest_beat(times[i], grid)
        if nb is None or abs(nb - times[i]) > float(tol):
            continue
        if nb <= times[i - 1] + float(min_gap):
            continue
        if nb >= times[i + 1] - float(min_gap):
            continue
        if duration is not None and nb >= float(duration) - float(min_gap):
            continue
        snapped[i] = nb
    # Enforce monotonic ordering after snapping (clamp toward the original).
    for i in range(1, n):
        if snapped[i] < snapped[i - 1] + float(min_gap):
            snapped[i] = min(times[i], snapped[i - 1] + float(min_gap))
            if snapped[i] < snapped[i - 1]:
                snapped[i] = snapped[i - 1] + float(min_gap)
    for i, k in enumerate(out):
        if abs(snapped[i] - times[i]) > 1e-6:
            set_t(k, snapped[i])
            k["snapped"] = True
    return out


def detect_beats(media: Any, cfg: Optional[Dict[str, Any]] = None,
                 enabled: bool = True, progress: Any = None) -> List[float]:
    """Beat times for a media file; [] when disabled or librosa/ffmpeg missing.

    Never raises: beat snapping is an enhancement, not a hard dependency.
    """
    if not enabled or not media:
        return []
    try:
        from . import audio_fx
        beats = audio_fx.beat_times(media, cfg=cfg)
        return clean_beats(beats)
    except Exception as exc:  # librosa missing, no audio stream, ffmpeg error...
        if progress:
            try:
                progress("[kit] Beat detection unavailable (%s) - keeping original timings." % str(exc).splitlines()[0][:120])
            except Exception:
                pass
        return []
