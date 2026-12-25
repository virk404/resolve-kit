"""Silence detection -> keep-list -> CMX3600 EDL / markers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import config as cfgmod, previews
from . import audio as audio_mod, formats


def keep_segments(total_dur: float, silences: List[Tuple[float, float]],
                  min_keep: float = 0.8, pad: float = 0.12) -> List[Tuple[float, float]]:
    """Invert silence ranges into keep ranges.

    - pads each speech boundary 'pad' seconds into the silence
    - drops keeps shorter than min_keep (clicks / breaths)
    - if everything is filtered out, keeps the single longest range
    """
    keeps: List[Tuple[float, float]] = []
    cursor = 0.0
    for s, e in silences:
        if s - cursor >= 0.01:
            keeps.append((cursor, s))
        cursor = max(cursor, e)
    if total_dur - cursor >= 0.01:
        keeps.append((cursor, total_dur))

    padded: List[Tuple[float, float]] = []
    for i, (a, b) in enumerate(keeps):
        a2 = a + (pad if i > 0 else 0.0)
        b2 = b - (pad if i < len(keeps) - 1 else 0.0)
        if b2 > a2:
            padded.append((round(a2, 3), round(b2, 3)))

    filtered = [(a, b) for a, b in padded if (b - a) >= min_keep]
    if not filtered and padded:
        longest = max(padded, key=lambda seg: seg[1] - seg[0])
        return [longest]
    return filtered


def autocut(media, cfg: Optional[Dict] = None, out_edl: Optional[Path] = None,
            title: Optional[str] = None) -> Dict:
    """Detect silences and write a CMX3600 EDL of kept segments.

    Import into Resolve: File > Import > Timeline (media must be in the pool,
    then relink by filename), or use cli/autocut.py --import to do it via API.
    """
    cfg = cfg or cfgmod.load_config()
    sc = cfg.get("silence", {})
    media = Path(media)
    sil_cfg = sc
    silences = audio_mod.detect_silences(
        media,
        noise_db=float(sil_cfg.get("noise_db", -35.0)),
        min_dur=float(sil_cfg.get("min_silence_sec", 0.35)),
    )
    total = audio_mod.probe_duration(media)
    keeps = keep_segments(
        total, silences,
        min_keep=float(sil_cfg.get("min_keep_sec", 0.8)),
        pad=float(sil_cfg.get("pad_sec", 0.12)),
    )
    if not keeps:
        keeps = [(0.0, total)]

    fps = audio_mod.probe_fps(media) or 30.0
    kept = sum(b - a for a, b in keeps)
    result = {
        "media": str(media),
        "total_dur": round(total, 3),
        "kept_dur": round(kept, 3),
        "removed_dur": round(total - kept, 3),
        "silence_count": len(silences),
        "keep_count": len(keeps),
        "keeps": keeps,
        "fps": fps,
    }

    if out_edl is None:
        out_edl = cfgmod.state_subdir(cfg, "edl") / ("%s_autocut.edl" % media.stem)
    events = []
    rec = 0.0
    for a, b in keeps:
        events.append({
            "src_in": a, "src_out": b, "rec_in": rec, "rec_out": rec + (b - a),
            "clip_name": media.name,
        })
        rec += b - a
    edl_text = formats.build_edl(events, title or ("%s autocut" % media.stem), fps)
    result["edl"] = str(formats.write_edl(edl_text, out_edl))
    return result


def silence_marker_times(silences: List[Tuple[float, float]]) -> List[float]:
    """Midpoints of each silence (for jump-cut markers)."""
    return [round((s + e) / 2.0, 3) for s, e in silences]


# --------------------------------------------------------------------------
# Kept-vs-removed storyboard preview (Phase 3)
# --------------------------------------------------------------------------

def removed_segments(total_dur: float, keeps: List[Tuple[float, float]],
                     min_gap: float = 0.02) -> List[Tuple[float, float]]:
    """Gaps between kept ranges inside [0, total_dur] — the footage AutoCut drops."""
    out: List[Tuple[float, float]] = []
    cursor = 0.0
    for a, b in keeps:
        a = max(0.0, min(total_dur, float(a)))
        b = max(0.0, min(total_dur, float(b)))
        if a - cursor > min_gap:
            out.append((round(cursor, 3), round(a, 3)))
        cursor = max(cursor, b)
    if total_dur - cursor > min_gap:
        out.append((round(cursor, 3), round(total_dur, 3)))
    return out


def _spread_indices(n: int, limit: int) -> List[int]:
    if n <= limit:
        return list(range(n))
    if limit <= 1:
        return [0]
    return sorted({int(round(i * (n - 1) / float(limit - 1))) for i in range(limit)})


def preview_storyboard(media, cfg: Optional[Dict] = None, limit: int = 6,
                       out_root=None) -> Dict:
    """Scan silences and return kept/removed segment tiles (cached, preview only).

    Nothing is written to state\\edl except the preview cache folder.
    """
    src = Path(media)
    if not src.is_file():
        raise FileNotFoundError("Source clip not found: %s" % src)
    cfg = cfg or cfgmod.load_config()
    sc = cfg.get("silence", {})
    noise_db = float(sc.get("noise_db", -35.0))
    min_silence = float(sc.get("min_silence_sec", 0.35))
    pad = float(sc.get("pad_sec", 0.12))
    min_keep = float(sc.get("min_keep_sec", 0.8))
    limit = max(1, int(limit or 6))
    key = previews.sha1_key(
        "autocut-preview-v1", previews.file_sig(src),
        noise_db, min_silence, pad, min_keep, limit,
    )
    base = Path(out_root) if out_root else (cfgmod.state_subdir(cfg, "edl") / "preview")
    outdir = base / key
    outdir.mkdir(parents=True, exist_ok=True)
    meta_path = outdir / "meta.json"
    if meta_path.exists():
        try:
            cached = json.loads(meta_path.read_text(encoding="utf-8"))
            ok = True
            for group in ("keeps", "removed"):
                for it in cached.get(group, []):
                    fn = it.get("filename")
                    if fn and not (outdir / fn).is_file():
                        ok = False
            if ok:
                for group in ("keeps", "removed"):
                    for it in cached.get(group, []):
                        it["thumb_path"] = str(outdir / it["filename"]) if it.get("filename") else None
                return cached
        except Exception:
            pass

    silences = audio_mod.detect_silences(src, noise_db=noise_db, min_dur=min_silence)
    total = audio_mod.probe_duration(src)
    if total <= 0:
        raise ValueError("Could not read the clip duration: %s" % src)
    keeps = keep_segments(total, silences, min_keep=min_keep, pad=pad)
    if not keeps:
        keeps = [(0.0, total)]
    removed = removed_segments(total, keeps)
    kept_dur = sum(b - a for a, b in keeps)
    removed_dur = max(0.0, total - kept_dur)

    def build(segs: List[Tuple[float, float]], prefix: str) -> List[Dict]:
        items: List[Dict] = []
        idxs = _spread_indices(len(segs), limit)
        for n, i in enumerate(idxs):
            a, b = segs[i]
            dur = max(0.0, b - a)
            t = round(max(0.0, min(total - 0.05, a + dur * 0.5)), 2)
            fn = "%s_%02d.jpg" % (prefix, n + 1)
            fp = outdir / fn
            ok = False
            if not fp.exists() or fp.stat().st_size < 200:
                try:
                    previews.grab_still(src, t, fp, vf="scale=360:-2:flags=lanczos")
                    ok = fp.exists() and fp.stat().st_size > 200
                except Exception:
                    ok = False
            else:
                ok = True
            if not ok:
                try:
                    fp.unlink()
                except OSError:
                    pass
                fn = None
            items.append({
                "index": i + 1,
                "start": round(a, 3),
                "end": round(b, 3),
                "dur": round(dur, 3),
                "t": t,
                "filename": fn,
            })
        return items

    meta = {
        "key": key,
        "source": str(src),
        "total_dur": round(total, 3),
        "kept_dur": round(kept_dur, 3),
        "removed_dur": round(removed_dur, 3),
        "silence_count": len(silences),
        "keep_count": len(keeps),
        "cut_count": len(removed),
        "keeps_total": len(keeps),
        "removed_total": len(removed),
        "limited": len(keeps) > limit or len(removed) > limit,
        "thresholds": {
            "noise_db": noise_db,
            "min_silence_sec": min_silence,
            "pad_sec": pad,
            "min_keep_sec": min_keep,
        },
        "keeps": build(keeps, "keep"),
        "removed": build(removed, "cut"),
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    for group in ("keeps", "removed"):
        for it in meta[group]:
            it["thumb_path"] = str(outdir / it["filename"]) if it.get("filename") else None
    return meta
