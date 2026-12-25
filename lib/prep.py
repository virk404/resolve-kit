"""Media prep: contact sheets, half-res proxies, loudness normalization."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from . import config as cfgmod, proc
from . import audio as audio_mod


def contact_sheet(media, out_png, cfg: Optional[Dict] = None,
                  interval_sec: float = 2.0, cols: int = 4, rows: int = 6,
                  thumb_w: int = 320) -> Path:
    """One-glance storyboard image of the footage."""
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    thumb_h = int(thumb_w * 9 / 16 / 2) * 2
    vf = (
        "fps=1/%.3f,scale=%d:%d,tile=%dx%d"
        % (max(0.2, float(interval_sec)), thumb_w, thumb_h, int(cols), int(rows))
    )
    proc.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(media), "-vf", vf, "-frames:v", "1",
        str(out_png),
    ])
    return out_png


def make_proxy(media, out_mov, cfg: Optional[Dict] = None, scale: float = 0.5) -> Path:
    """Half-res ProRes Proxy in .mov (small, edit-friendly)."""
    out_mov = Path(out_mov)
    out_mov.parent.mkdir(parents=True, exist_ok=True)
    proc.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(media),
        "-vf", "scale=trunc(iw*%.2f/2)*2:trunc(ih*%.2f/2)*2" % (scale, scale),
        "-c:v", "prores_ks", "-profile:v", "0",
        "-c:a", "pcm_s16le",
        str(out_mov),
    ])
    return out_mov


def try_attach_proxy(media_path, proxy_path, project) -> bool:
    """Best-effort: attach a proxy to the matching media pool item via the API."""
    try:
        mp = project.GetMediaPool()
        root = mp.GetRootFolder()
        target_name = Path(media_path).name.lower()
        proxy = Path(proxy_path).resolve()
        for c in (root.GetClipList() or []):
            try:
                cpath = str(c.GetClipProperty("File Path") or "")
                if cpath and Path(cpath).name.lower() == target_name:
                    res = c.AttachProxy(str(proxy), True) if hasattr(c, "AttachProxy") else False
                    return bool(res)
            except Exception:
                continue
    except Exception:
        pass
    return False


def prep_media(media, cfg: Optional[Dict] = None, outdir: Optional[Path] = None,
               project=None) -> Dict:
    """Contact sheet + proxy for one media file. Returns paths."""
    cfg = cfg or cfgmod.load_config()
    pc = cfg.get("prep", {})
    media = Path(media)
    outdir = Path(outdir) if outdir else cfgmod.state_subdir(cfg, "prep") / media.stem
    outdir.mkdir(parents=True, exist_ok=True)

    sheet = contact_sheet(
        media, outdir / ("%s_sheet.png" % media.stem), cfg,
        interval_sec=2.0, cols=int(pc.get("sheet_cols", 4)), rows=int(pc.get("sheet_rows", 6)),
        thumb_w=int(pc.get("sheet_thumb_width", 320)),
    )
    proxy = make_proxy(
        media, outdir / ("%s_proxy.mov" % media.stem), cfg,
        scale=float(pc.get("proxy_scale", 0.5)),
    )
    attached = False
    if project is not None:
        attached = try_attach_proxy(media, proxy, project)
    return {"media": str(media), "sheet": str(sheet), "proxy": str(proxy), "proxy_attached": attached}
