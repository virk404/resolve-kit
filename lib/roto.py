"""Rotoscope (video object segmentation) helpers for ResolveKit Studio.

Lightweight, stdlib-only part of the Rotoscope tool: project storage under the
user's Rotoscope folder (``config.json`` -> ``roto.dir``), prompt normalisation,
model metadata and a fast engine probe that never imports torch (the app server
imports this module; the heavy SAM 2.1 engine lives in ``lib/roto_engine.py``
and only runs inside the ``cli/roto.py`` job process).

Outputs (per clip project, under ``<roto.dir>/projects/<id>/``):
  frames/000000.jpg ...       extracted source frames (kept for re-runs)
  masks/000000.png ...        tracked alpha mattes (8-bit grayscale)
  output/<name>_roto_alpha.mov    RGBA cutout, QuickTime Animation (qtrle, lossless alpha)
  output/<name>_roto_matte.mp4    black/white luma matte (for Fusion / Matte Control)
  output/<name>_roto_preview.mp4  cutout over a neutral background + source audio
  output/alpha_png/...            optional RGBA PNG sequence
  project.json                project record (source, prompts, outputs, stats)
``<roto.dir>/latest.json`` points at the latest finished project for
``scripts/kit_14_rotoscope.py``.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import config as cfgmod

ROOT = Path(__file__).resolve().parent.parent
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

DEFAULT_DIR = ROOT.parent / "Rotoscope"
DEFAULT_MODEL = "large"
DEFAULT_PREVIEW_BG = "#121417"

MODELS: List[Dict[str, Any]] = [
    {
        "id": "tiny",
        "name": "Fast",
        "label": "SAM 2.1 Tiny",
        "ckpt": "sam2.1_hiera_tiny.pt",
        "config": "configs/sam2.1/sam2.1_hiera_t.yaml",
        "size_mb": 149,
        "vram": "~1.5 GB",
        "note": "Optional light fallback - not installed.",
    },
    {
        "id": "base_plus",
        "name": "Balanced",
        "label": "SAM 2.1 Base+",
        "ckpt": "sam2.1_hiera_base_plus.pt",
        "config": "configs/sam2.1/sam2.1_hiera_b+.yaml",
        "size_mb": 309,
        "vram": "~3 GB",
        "note": "Lighter on VRAM - automatic fallback when Large runs out.",
    },
    {
        "id": "large",
        "name": "Best",
        "label": "SAM 2.1 Large",
        "ckpt": "sam2.1_hiera_large.pt",
        "config": "configs/sam2.1/sam2.1_hiera_l.yaml",
        "size_mb": 856,
        "vram": "~5 GB",
        "note": "Best quality - default. Close Resolve to free VRAM.",
    },
]
MODEL_IDS = tuple(m["id"] for m in MODELS)
MODEL_BY_ID = {m["id"]: m for m in MODELS}

VIDEO_EXTS = {".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi"}
MEDIA_TYPES = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo",
    ".png": "image/png",
    ".jpg": "image/jpeg",
}


# --------------------------------------------------------------------------
# Config / folders
# --------------------------------------------------------------------------

def roto_cfg(cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = cfg if cfg is not None else cfgmod.load_config()
    raw = cfg.get("roto") if isinstance(cfg.get("roto"), dict) else {}
    return raw


def roto_dir(cfg: Optional[Dict[str, Any]] = None) -> Path:
    raw = str(roto_cfg(cfg).get("dir") or "").strip()
    p = Path(raw) if raw else DEFAULT_DIR
    if not p.is_absolute():
        p = ROOT / p
    return p


def models_dir(cfg: Optional[Dict[str, Any]] = None) -> Path:
    raw = str(roto_cfg(cfg).get("models_dir") or "").strip()
    return Path(raw) if raw else (roto_dir(cfg) / "models")


def projects_dir(cfg: Optional[Dict[str, Any]] = None) -> Path:
    return roto_dir(cfg) / "projects"


def roto_cache_dir(cfg: Optional[Dict[str, Any]] = None) -> Path:
    """Frame-picker grab cache (``<roto.dir>/cache``) - safe to delete, regenerated on demand."""
    return roto_dir(cfg) / "cache"


def cache_stats(cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return _dir_stats(roto_cache_dir(cfg))


def latest_path(cfg: Optional[Dict[str, Any]] = None) -> Path:
    return roto_dir(cfg) / "latest.json"


def default_model(cfg: Optional[Dict[str, Any]] = None) -> str:
    return norm_model(roto_cfg(cfg).get("model"))


def default_refine(cfg: Optional[Dict[str, Any]] = None) -> bool:
    v = roto_cfg(cfg).get("refine")
    return True if v is None else bool(v)


def default_preview_bg(cfg: Optional[Dict[str, Any]] = None) -> str:
    raw = str(roto_cfg(cfg).get("preview_bg") or "").strip()
    return norm_hex(raw) or DEFAULT_PREVIEW_BG


def ensure_dirs(cfg: Optional[Dict[str, Any]] = None) -> Path:
    d = roto_dir(cfg)
    for sub in (d, projects_dir(cfg), models_dir(cfg)):
        sub.mkdir(parents=True, exist_ok=True)
    return d


def norm_model(value: Any) -> str:
    s = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "": DEFAULT_MODEL, "b+": "base_plus", "base+": "base_plus", "base": "base_plus",
        "baseplus": "base_plus", "balanced": "base_plus", "sam2.1_hiera_base_plus": "base_plus", "medium": "base_plus",
        "t": "tiny", "small": "tiny", "fast": "tiny", "sam2.1_hiera_tiny": "tiny",
        "l": "large", "best": "large", "sam2.1_hiera_large": "large",
    }
    s = aliases.get(s, s)
    return s if s in MODEL_BY_ID else DEFAULT_MODEL


def norm_hex(value: Any) -> str:
    s = str(value or "").strip()
    if re.fullmatch(r"#?[0-9a-fA-F]{6}", s):
        return "#" + s.lstrip("#").upper()
    return ""


def model_path(cfg: Optional[Dict[str, Any]], model: Any) -> Path:
    m = MODEL_BY_ID[norm_model(model)]
    return models_dir(cfg) / m["ckpt"]


def model_downloaded(cfg: Optional[Dict[str, Any]], model: Any) -> bool:
    p = model_path(cfg, model)
    try:
        return p.is_file() and p.stat().st_size > 10_000_000
    except OSError:
        return False


# --------------------------------------------------------------------------
# Prompts
# --------------------------------------------------------------------------

def _clamp01(v: Any) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        x = 0.0
    if x != x:  # NaN
        x = 0.0
    return max(0.0, min(1.0, x))


def _norm_point(p: Any) -> Optional[Dict[str, Any]]:
    if isinstance(p, dict):
        x, y = p.get("x"), p.get("y")
        label = p.get("label", 1)
    elif isinstance(p, (list, tuple)) and len(p) >= 2:
        x, y = p[0], p[1]
        label = p[2] if len(p) >= 3 else 1
    else:
        return None
    try:
        lab = 1 if int(label) == 1 else 0
    except (TypeError, ValueError):
        lab = 1
    return {"x": round(_clamp01(x), 5), "y": round(_clamp01(y), 5), "label": lab}


def _norm_box(b: Any) -> Optional[List[float]]:
    if not isinstance(b, (list, tuple)) or len(b) != 4:
        return None
    try:
        xa, ya, xb, yb = (_clamp01(v) for v in b)
    except Exception:
        return None
    x0, x1 = min(xa, xb), max(xa, xb)
    y0, y1 = min(ya, yb), max(ya, yb)
    if x1 - x0 < 0.002 or y1 - y0 < 0.002:
        return None
    return [round(x0, 5), round(y0, 5), round(x1, 5), round(y1, 5)]


OBJ_COLORS = ("#FFB454", "#6FA8DC", "#7FC08A", "#D98BB5", "#C9A86A")
MAX_OBJECTS = 16
BRUSH_MIN = 0.002
BRUSH_MAX = 0.3
BRUSH_DEFAULT = 0.04


def default_objects() -> List[Dict[str, Any]]:
    return [{"id": 0, "name": "Subject 1", "color": OBJ_COLORS[0]}]


def _norm_obj_id(v: Any) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return 0
    return max(0, min(MAX_OBJECTS - 1, n))


def _norm_object(o: Any, index: int = 0) -> Optional[Dict[str, Any]]:
    if isinstance(o, dict):
        oid = _norm_obj_id(o.get("id", o.get("obj", index)))
        raw_name = re.sub(r"\s+", " ", str(o.get("name") or "")).strip()[:40]
        name = raw_name or ("Subject %d" % (oid + 1))
        color = norm_hex(o.get("color")) or OBJ_COLORS[oid % len(OBJ_COLORS)]
        return {"id": oid, "name": name, "color": color}
    if isinstance(o, str) and o.strip():
        name = re.sub(r"\s+", " ", o).strip()[:40]
        return {"id": index, "name": name, "color": OBJ_COLORS[index % len(OBJ_COLORS)]}
    return None


def _norm_stroke(s: Any) -> Optional[Dict[str, Any]]:
    """Normalise one brush stroke: ``{label: 1 add | 0 erase, size: frac of width, hold, points}``."""
    if isinstance(s, dict):
        raw_pts = s.get("points") if s.get("points") is not None else s.get("path")
        label = 1 if _norm_obj_id(s.get("label", 1)) == 1 else 0
        hold = bool(s.get("hold"))
        raw_size = s.get("size", BRUSH_DEFAULT)
    elif isinstance(s, (list, tuple)):
        raw_pts, label, hold, raw_size = s, 1, False, BRUSH_DEFAULT
    else:
        return None
    if not isinstance(raw_pts, (list, tuple)):
        return None
    try:
        size = float(raw_size)
    except (TypeError, ValueError):
        size = BRUSH_DEFAULT
    if size != size:
        size = BRUSH_DEFAULT
    size = max(BRUSH_MIN, min(BRUSH_MAX, size))
    pts: List[List[float]] = []
    for p in raw_pts:
        np_ = _norm_point(p)
        if np_:
            pts.append([np_["x"], np_["y"]])
    if not pts:
        return None
    if len(pts) > 400:
        step = (len(pts) - 1) / 399.0
        thinned = [pts[int(round(i * step))] for i in range(400)]
        thinned[-1] = pts[-1]
        pts = thinned
    return {"label": label, "size": round(size, 4), "hold": hold, "points": pts}


def norm_prompts(raw: Any) -> Dict[str, Any]:
    """Normalise any accepted prompt shape into ``{"groups": [...], "objects": [...]}``.

    A group is ``{"frame": int, "obj": int, "points": [{"x","y","label"}],
    "box": [x0,y0,x1,y1]|None, "strokes": [{label,size,hold,points}]}`` with normalised
    0..1 coordinates.  ``obj`` is a 0-based object id (multiple subjects/objects are
    tracked separately); ``objects`` carries the display names/colours.  Accepted inputs:
      * ``{"frame": 0, "points": [[x,y,1]...], "box": [...], "extra": [group, ...]}``
      * ``{"groups": [group, ...], "objects": [{"id","name","color"}, ...]}``
      * a bare list of groups
      * groups may also carry ``"obj"`` and ``"strokes"`` (or ``"brush"``)
    """
    groups_in: List[Any] = []
    raw_objs: List[Any] = []
    if isinstance(raw, dict):
        if isinstance(raw.get("groups"), list):
            groups_in = list(raw["groups"])
            if isinstance(raw.get("objects"), list):
                raw_objs = list(raw["objects"])
        else:
            groups_in = [raw]
            if isinstance(raw.get("extra"), list):
                groups_in.extend(raw["extra"])
    elif isinstance(raw, list):
        groups_in = list(raw)

    merged: Dict[Tuple[int, int], Dict[str, Any]] = {}
    for g in groups_in:
        if not isinstance(g, dict):
            continue
        try:
            frame = max(0, int(g.get("frame") or 0))
        except (TypeError, ValueError):
            frame = 0
        obj = _norm_obj_id(g.get("obj", g.get("object", 0)))
        pts = []
        for p in (g.get("points") or []):
            np_ = _norm_point(p)
            if np_:
                pts.append(np_)
        box = _norm_box(g.get("box"))
        strokes = []
        for s in (g.get("strokes") or g.get("brush") or []):
            ns = _norm_stroke(s)
            if ns:
                strokes.append(ns)
        if not pts and not box and not strokes:
            continue
        slot = merged.setdefault((frame, obj), {"frame": frame, "obj": obj, "points": [], "box": None, "strokes": []})
        slot["points"].extend(pts)
        slot["strokes"].extend(strokes)
        if box and not slot["box"]:
            slot["box"] = box
    groups = [merged[k] for k in sorted(merged)]

    obj_map: Dict[int, Dict[str, Any]] = {}
    for i, o in enumerate(raw_objs):
        no = _norm_object(o, i)
        if no is not None:
            obj_map[no["id"]] = no
    for g in groups:
        oid = int(g.get("obj") or 0)
        if oid not in obj_map:
            obj_map[oid] = {"id": oid, "name": "Subject %d" % (oid + 1), "color": OBJ_COLORS[oid % len(OBJ_COLORS)]}
    objects = [obj_map[k] for k in sorted(obj_map)] or default_objects()
    return {"groups": groups, "objects": objects}


def _has_group_prompt(g: Dict[str, Any]) -> bool:
    return bool(g.get("points") or g.get("box") or g.get("strokes"))


def prompts_empty(prompts: Any) -> bool:
    p = prompts if isinstance(prompts, dict) and "groups" in prompts else norm_prompts(prompts)
    return not any(_has_group_prompt(g) for g in (p.get("groups") or []))


def prompt_object_ids(prompts: Any) -> List[int]:
    p = prompts if isinstance(prompts, dict) and "groups" in prompts else norm_prompts(prompts)
    ids = {int(g.get("obj") or 0) for g in (p.get("groups") or []) if _has_group_prompt(g)}
    return sorted(ids)


def prompt_summary(prompts: Any) -> str:
    p = prompts if isinstance(prompts, dict) and "groups" in prompts else norm_prompts(prompts)
    groups = p.get("groups") or []
    n_pos = sum(1 for g in groups for x in g.get("points", []) if x.get("label") == 1)
    n_neg = sum(1 for g in groups for x in g.get("points", []) if x.get("label") == 0)
    n_box = sum(1 for g in groups if g.get("box"))
    strokes = [s for g in groups for s in (g.get("strokes") or [])]
    n_add = sum(1 for s in strokes if int(s.get("label", 1)) == 1)
    n_erase = sum(1 for s in strokes if int(s.get("label", 1)) == 0)
    objs = sorted({int(g.get("obj") or 0) for g in groups if _has_group_prompt(g)})
    parts = []
    if n_pos:
        parts.append("%d subject click%s" % (n_pos, "" if n_pos == 1 else "s"))
    if n_neg:
        parts.append("%d exclude click%s" % (n_neg, "" if n_neg == 1 else "s"))
    if n_box:
        parts.append("%d box%s" % (n_box, "" if n_box == 1 else "es"))
    if n_add:
        parts.append("%d paint stroke%s" % (n_add, "" if n_add == 1 else "s"))
    if n_erase:
        parts.append("%d erase stroke%s" % (n_erase, "" if n_erase == 1 else "s"))
    if len(objs) > 1:
        parts.append("%d objects" % len(objs))
    if len(groups) > 1:
        parts.append("%d prompt frames" % len(groups))
    return " + ".join(parts) if parts else "no prompts"


# --------------------------------------------------------------------------
# Projects
# --------------------------------------------------------------------------

def slugify(text: Any) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", str(text or "")).strip("_").lower()
    return (s[:36] or "clip")


def project_id_for(video: Any, name: Any = None) -> str:
    base = slugify(name or Path(str(video)).stem)
    key = str(Path(str(video)).resolve()).lower()
    return "%s_%s" % (base, hashlib.sha1(key.encode("utf-8")).hexdigest()[:6])


def project_dir(cfg: Optional[Dict[str, Any]], project_id: str) -> Path:
    return projects_dir(cfg) / str(project_id)


def _read_json(p: Path) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _write_json(p: Path, data: Dict[str, Any]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(str(tmp), str(p))


def load_project(cfg: Optional[Dict[str, Any]], project_id: str) -> Optional[Dict[str, Any]]:
    if not project_id or "/" in project_id or "\\" in project_id or project_id.startswith("."):
        return None
    return _read_json(project_dir(cfg, project_id) / "project.json")


def save_project(cfg: Optional[Dict[str, Any]], project: Dict[str, Any]) -> Path:
    pid = str(project.get("id") or "")
    p = project_dir(cfg, pid) / "project.json"
    _write_json(p, project)
    return p


def save_latest(cfg: Optional[Dict[str, Any]], project: Dict[str, Any]) -> Path:
    pid = str(project.get("id") or "")
    p = latest_path(cfg)
    _write_json(p, {
        "version": 1,
        "project_id": pid,
        "project_path": str(project_dir(cfg, pid) / "project.json"),
        "name": project.get("name") or pid,
        "source": (project.get("source") or {}).get("path") or "",
        "updated": project.get("updated") or time.strftime("%Y-%m-%dT%H:%M:%S"),
        "outputs": project.get("outputs") or {},
        "files": project.get("files") or {},
    })
    return p


def mark_interrupted_job(cfg: Optional[Dict[str, Any]], cli_args: Any, status: str = "cancelled") -> Optional[str]:
    """Mark a Rotoscope project whose CLI job was cancelled/failed after the process died.

    The engine writes ``status: running`` when it starts; a cancelled or crashed job never
    reaches its own cleanup. This flips the project to ``cancelled``/``failed`` and removes
    the partial ``frames``/``masks`` folders to reclaim disk (they are regenerated on the
    next run). Returns the project id when updated.
    """
    cfg = cfg if cfg is not None else cfgmod.load_config()
    args = [str(a) for a in (cli_args or [])] if isinstance(cli_args, (list, tuple)) else []

    def _val(flag: str) -> Optional[str]:
        try:
            i = args.index(flag)
            return args[i + 1] if i + 1 < len(args) else None
        except ValueError:
            return None

    video = _val("--video")
    if not video:
        return None
    pid = project_id_for(video, _val("--name"))
    proj = load_project(cfg, pid)
    if not proj or proj.get("status") != "running":
        return None
    proj["status"] = "cancelled" if status == "cancelled" else "failed"
    proj["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    d = project_dir(cfg, pid)
    for sub in ("frames", "masks"):
        shutil.rmtree(d / sub, ignore_errors=True)
    try:
        save_project(cfg, proj)
    except Exception:
        return None
    return pid


def human_size(n: Any) -> str:
    try:
        v = float(n or 0)
    except (TypeError, ValueError):
        v = 0.0
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if v < 1024.0 or unit == "TB":
            return ("%d %s" % (v, unit)) if unit == "B" else ("%.1f %s" % (v, unit))
        v /= 1024.0
    return "%.1f TB" % v


def _dir_stats(path: Path) -> Dict[str, Any]:
    files = 0
    total = 0
    try:
        for r, _dirs, names in os.walk(path):
            for name in names:
                try:
                    st = os.stat(os.path.join(r, name))
                except OSError:
                    continue
                files += 1
                total += st.st_size
    except OSError:
        pass
    return {"files": files, "bytes": total}


def latest_project(cfg: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    cfg = cfg if cfg is not None else cfgmod.load_config()
    meta = _read_json(latest_path(cfg))
    if not meta:
        return None
    pid = str(meta.get("project_id") or "")
    proj = load_project(cfg, pid) if pid else None
    if proj:
        proj["latest_path"] = str(latest_path(cfg))
        return proj
    # latest.json exists but project.json was removed - fall back to the pointer
    return None


def list_projects(cfg: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    cfg = cfg if cfg is not None else cfgmod.load_config()
    base = projects_dir(cfg)
    out: List[Dict[str, Any]] = []
    if not base.is_dir():
        return out
    for d in sorted(base.iterdir()):
        if not d.is_dir():
            continue
        proj = _read_json(d / "project.json")
        if not proj:
            continue
        src = proj.get("source") or {}
        outputs = proj.get("outputs") or {}
        stats = _dir_stats(d)
        objs = proj.get("objects") or outputs.get("objects") or []
        out.append({
            "id": proj.get("id") or d.name,
            "name": proj.get("name") or d.name,
            "status": proj.get("status") or "unknown",
            "updated": proj.get("updated") or "",
            "created": proj.get("created") or "",
            "source": src.get("path") or "",
            "source_name": src.get("name") or "",
            "width": src.get("width"), "height": src.get("height"),
            "fps": src.get("fps"), "duration": src.get("duration"),
            "frame_count": (proj.get("range") or {}).get("frame_count"),
            "model": proj.get("model"),
            "prompts": prompt_summary(proj.get("prompts")),
            "object_count": len(objs) if isinstance(objs, list) and objs else 1,
            "has_alpha_mov": bool((outputs.get("alpha_mov") or {}).get("exists")),
            "has_matte": bool((outputs.get("matte") or {}).get("exists")),
            "has_preview": bool((outputs.get("preview") or {}).get("exists")),
            "bytes": stats["bytes"], "bytes_human": human_size(stats["bytes"]),
            "files": stats["files"],
            "dir": str(d),
        })
    out.sort(key=lambda x: x.get("updated") or "", reverse=True)
    return out


def output_file(cfg: Optional[Dict[str, Any]], project_id: str, rel: str) -> Optional[Path]:
    """Resolve a safe media path inside a project's output folder (no traversal)."""
    if not project_id or "/" in project_id or "\\" in project_id or project_id.startswith("."):
        return None
    rel = str(rel or "").replace("\\", "/")
    if not rel or rel.startswith("/") or ".." in rel.split("/"):
        return None
    if Path(rel).suffix.lower() not in (".mp4", ".mov", ".png", ".jpg", ".json"):
        return None
    base = (project_dir(cfg, project_id) / "output").resolve()
    target = (base / rel).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        return None
    return target if target.is_file() else None


def media_url(project_id: str, filename: str) -> str:
    return "/api/roto/media/%s/%s" % (project_id, filename)


# --------------------------------------------------------------------------
# Resolve handoff (used by scripts/kit_14_rotoscope.py)
# --------------------------------------------------------------------------

def _norm_path_str(p: Any) -> str:
    try:
        return os.path.normcase(os.path.normpath(str(p or "").strip()))
    except Exception:
        return str(p or "").strip().lower()


def _clip_file_path(item: Any) -> str:
    """Best-effort media file path of a timeline item / media pool item."""
    for getter in ("GetMediaPoolItem",):
        try:
            mpi = getattr(item, getter, None)
            mpi = mpi() if callable(mpi) else None
            if mpi is None:
                continue
            for prop in ("File Path", "FilePath"):
                try:
                    fp = mpi.GetClipProperty(prop)
                    if fp:
                        return str(fp)
                except Exception:
                    pass
            try:
                fp = mpi.GetClipProperty()
                if isinstance(fp, dict):
                    for key in ("File Path", "FilePath"):
                        if fp.get(key):
                            return str(fp[key])
            except Exception:
                pass
        except Exception:
            continue
    return ""


def _pick_roto_anchor(timeline: Any, source_path: str) -> Any:
    """Pick the clip the roto result belongs to: selected V1 clip, same-source V1 clip, or first V1 clip."""
    try:
        selected = timeline.GetSelectedClips() or []
    except Exception:
        selected = []
    want = _norm_path_str(source_path)
    try:
        v1 = list(timeline.GetItemListInTrack("video", 1) or [])
    except Exception:
        v1 = []
    candidates = [it for it in selected if it is not None] + v1
    if want:
        for it in candidates:
            fp = _clip_file_path(it)
            if fp and _norm_path_str(fp) == want:
                return it
    # fall back to the clip under the playhead, then the first clip on V1
    try:
        cur = timeline.GetCurrentVideoItem()
        if cur is not None:
            return cur
    except Exception:
        pass
    if v1:
        return v1[0]
    return selected[0] if selected else None


def apply_project_to_timeline(timeline: Any, project: Any, roto_project: Dict[str, Any],
                              resolve: Any = None) -> Dict[str, Any]:
    """Bring a finished Rotoscope project into the open Resolve timeline.  Never raises.

    * imports the RGBA alpha cutout MOV and the luma matte MP4 into the Media Pool
    * lays the cutout on V2 above the source clip (or the selected clip) on V1,
      aligned to the clip's start + the tracked range start
    * adds a Teal ROTO marker at the placed frame
    """
    out: Dict[str, Any] = {"ok": False, "imported": [], "placed": None, "marker": False,
                           "notes": [], "clip": None, "record_frame": None, "frames": 0}
    proj = roto_project if isinstance(roto_project, dict) else {}
    outputs = proj.get("outputs") or {}
    alpha = outputs.get("alpha_mov") or {}
    matte = outputs.get("matte") or {}
    alpha_path = str(alpha.get("path") or "")
    matte_path = str(matte.get("path") or "")
    alpha_ok = bool(alpha.get("exists")) and Path(alpha_path).is_file()
    matte_ok = bool(matte.get("exists")) and Path(matte_path).is_file()
    if not alpha_ok and not matte_ok:
        out["notes"].append("No Rotoscope outputs found (alpha MOV / matte missing) - run tracking in Rotoscope first.")
        return out

    mp = None
    try:
        mp = project.GetMediaPool()
    except Exception as exc:
        out["notes"].append("Could not access Media Pool: %s" % exc)
    if mp is None:
        out["notes"].append("Could not access Media Pool.")
        return out

    # 1) import the cutout + matte into the Master bin
    to_import = [p for p, ok in ((alpha_path, alpha_ok), (matte_path, matte_ok)) if ok]
    imported = []
    try:
        try:
            mp.SetCurrentFolder(mp.GetRootFolder())
        except Exception:
            pass
        imported = list(mp.ImportMedia(to_import) or [])
    except Exception as exc:
        out["notes"].append("ImportMedia failed: %s" % exc)
    by_name: Dict[str, Any] = {}
    for it in imported:
        try:
            by_name[str(it.GetName() or "").lower()] = it
        except Exception:
            pass
    for p in to_import:
        out["imported"].append(Path(p).name)
    alpha_item = by_name.get(Path(alpha_path).name.lower()) if alpha_ok else None
    if alpha_ok and alpha_item is None and imported:
        # single import or renamed item - fall back to the first imported item
        alpha_item = imported[0]

    # 2) place the RGBA cutout on V2 above the anchor clip
    if alpha_item is None:
        if not alpha_ok:
            out["notes"].append("Alpha cutout MOV is missing - only the luma matte was imported.")
        else:
            out["notes"].append("Resolve did not return a Media Pool item for the alpha cutout.")
        out["ok"] = bool(imported)
        return out

    anchor = _pick_roto_anchor(timeline, str((proj.get("source") or {}).get("path") or ""))
    if anchor is None:
        out["notes"].append("No clip on V1 / nothing selected - the cutout is in the Media Pool, drop it on V2 yourself.")
        out["ok"] = bool(imported)
        return out
    try:
        out["clip"] = str(anchor.GetName() or "clip")
    except Exception:
        out["clip"] = "clip"
    try:
        fps = float(project.GetTimelineFrameRate() or 0) or 24.0
    except Exception:
        fps = 24.0
    try:
        from . import resolve_api as _rapi
        fps = float(_rapi.timeline_fps(timeline, project) or fps)
    except Exception:
        pass
    try:
        anchor_start = int(anchor.GetStart() or 0)
        anchor_dur = int(anchor.GetDuration() or 0)
        left_off = int(anchor.GetLeftOffset() or 0)
    except Exception:
        anchor_start, anchor_dur, left_off = 0, 0, 0
    rng = proj.get("range") or {}
    start_sec = float(rng.get("start") or 0.0)
    frames = int(rng.get("frame_count") or 0)
    if frames <= 0:
        frames = int(round(max(0.0, float(rng.get("end") or 0.0) - start_sec) * fps))
    if frames <= 0:
        out["notes"].append("Project has no tracked frames.")
        return out
    rel = int(round(start_sec * fps)) - left_off
    if rel < 0:
        rel = 0
    if anchor_dur > 0 and rel >= anchor_dur:
        out["notes"].append("The tracked range starts after this clip ends - placing at the clip start instead.")
        rel = 0
    if anchor_dur > 0 and rel + frames > anchor_dur:
        frames = max(1, anchor_dur - rel)
        out["notes"].append("Cutout trimmed to the end of the clip on V1.")
    record_frame = anchor_start + rel
    out["frames"] = frames
    out["record_frame"] = record_frame

    # make sure a V2 track exists
    try:
        if int(timeline.GetTrackCount("video") or 0) < 2:
            timeline.AddTrack("video")
    except Exception as exc:
        out["notes"].append("Could not add a V2 track: %s" % exc)

    clip_info = {
        "mediaPoolItem": alpha_item,
        "startFrame": 0,
        "endFrame": max(0, frames - 1),
        "recordFrame": int(record_frame),
        "trackIndex": 2,
        "mediaType": 1,
    }
    placed = None
    try:
        placed = mp.AppendToTimeline([clip_info])
    except Exception as exc:
        out["notes"].append("AppendToTimeline failed: %s" % exc)
    if placed:
        out["placed"] = {"track": 2, "record_frame": int(record_frame), "frames": int(frames)}
    else:
        out["notes"].append("Resolve did not place the cutout on V2 - drag it from the Media Pool onto V2 at frame %d." % record_frame)

    # 3) a Teal ROTO marker at the placed frame
    try:
        objs = outputs.get("objects") or proj.get("objects") or []
        n_obj = len(objs) if isinstance(objs, list) and objs else 1
        note = "Alpha cutout on V2 · %d frames · %s%s" % (
            int(frames), ("%d objects · " % n_obj) if n_obj > 1 else "", proj.get("model") or "")
        if timeline.AddMarker(int(record_frame), "Teal", "ROTO", note.strip(" ·"), 1):
            out["marker"] = True
    except Exception:
        pass
    out["ok"] = bool(imported)
    return out


# --------------------------------------------------------------------------
# Media probing (stdlib ffprobe - safe for the app server)
# --------------------------------------------------------------------------

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _ffprobe() -> str:
    return shutil.which("ffprobe") or "ffprobe"


def probe_video(path: Any) -> Dict[str, Any]:
    """Detailed ffprobe: width, height, fps (float + rational string), duration, audio, frames."""
    p = Path(str(path))
    if not p.is_file():
        raise FileNotFoundError("Video not found: %s" % p)
    r = subprocess.run(
        [_ffprobe(), "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate,nb_frames,duration:format=duration",
         "-of", "json", str(p)],
        capture_output=True, text=True, timeout=60, creationflags=CREATE_NO_WINDOW,
    )
    if r.returncode != 0:
        raise RuntimeError("ffprobe failed: %s" % (r.stderr or "").strip()[-300:])
    data = json.loads(r.stdout or "{}")
    streams = data.get("streams") or []
    if not streams:
        raise RuntimeError("No video stream found in %s" % p.name)
    st = streams[0]
    width = int(st.get("width") or 0)
    height = int(st.get("height") or 0)
    fps_str = "30"
    fps = 30.0
    for key in ("avg_frame_rate", "r_frame_rate"):
        raw = str(st.get(key) or "")
        if raw and raw not in ("0/0", "0/1"):
            try:
                from fractions import Fraction
                frac = Fraction(raw)
                if frac > 0:
                    fps = float(frac)
                    fps_str = ("%d/%d" % (frac.numerator, frac.denominator)) if frac.denominator != 1 else str(frac.numerator)
                    break
            except Exception:
                continue
    dur = 0.0
    for src in (st.get("duration"), (data.get("format") or {}).get("duration")):
        try:
            if src and float(src) > 0:
                dur = float(src)
                break
        except (TypeError, ValueError):
            continue
    try:
        nb = int(st.get("nb_frames") or 0)
    except (TypeError, ValueError):
        nb = 0
    if nb <= 0 and dur > 0:
        nb = int(round(dur * fps))
    ra = subprocess.run(
        [_ffprobe(), "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type",
         "-of", "csv=p=0", str(p)],
        capture_output=True, text=True, timeout=30, creationflags=CREATE_NO_WINDOW,
    )
    has_audio = "audio" in (ra.stdout or "")
    return {
        "path": str(p), "name": p.name, "width": width, "height": height,
        "fps": round(fps, 4), "fps_str": fps_str, "duration": round(dur, 3),
        "nb_frames": nb, "has_audio": has_audio,
    }


def grab_frame(video: Any, t: float = 0.0, max_w: int = 1280, cfg: Optional[Dict[str, Any]] = None) -> bytes:
    """Extract one JPEG frame at time t (seconds) via ffmpeg - codec independent, disk cached.

    Used by the Rotoscope frame picker so the UI works with any source codec (HEVC, ProRes, 4K).
    """
    vp = Path(str(video))
    if not vp.is_file():
        raise FileNotFoundError("Video not found: %s" % vp)
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    t = max(0.0, float(t or 0.0))
    max_w = max(320, min(1920, int(max_w or 1280)))
    try:
        stamp = vp.stat().st_mtime_ns
    except OSError:
        stamp = 0
    key = hashlib.sha1(("%s|%d|%.4f|%d" % (str(vp).lower(), stamp, t, max_w)).encode("utf-8")).hexdigest()[:24]
    cache_dir = roto_dir(cfg) / "cache" / "frames"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cached = cache_dir / (key + ".jpg")
    if cached.is_file() and cached.stat().st_size > 0:
        return cached.read_bytes()
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-ss", "%.4f" % t, "-i", str(vp), "-frames:v", "1", "-an",
        "-vf", "scale='min(%d,iw)':-2" % max_w, "-q:v", "3",
        "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1",
    ]
    r = subprocess.run(cmd, capture_output=True, timeout=120, creationflags=CREATE_NO_WINDOW)
    data = r.stdout or b""
    if r.returncode != 0 or len(data) < 100:
        raise RuntimeError("Could not read a frame at %.2fs: %s" % (t, (r.stderr or b"").decode("utf-8", "replace").strip()[-200:]))
    tmp = cache_dir / (key + ".tmp")
    try:
        tmp.write_bytes(data)
        os.replace(str(tmp), str(cached))
    except OSError:
        pass
    return data


def project_payload(cfg: Optional[Dict[str, Any]], project: Dict[str, Any]) -> Dict[str, Any]:
    """Project record + ready-to-use media URLs for the UI."""
    cfg = cfg if cfg is not None else cfgmod.load_config()
    pid = str(project.get("id") or "")
    out = dict(project)
    urls: Dict[str, str] = {}
    outs = project.get("outputs") or {}
    for key, fname in (("alpha_mov", "alpha_mov"), ("matte", "matte"), ("preview", "preview")):
        ent = outs.get(key) or {}
        if ent.get("exists") and ent.get("file"):
            urls[key] = media_url(pid, ent["file"])
    for o in (outs.get("objects") or []):
        if not isinstance(o, dict):
            continue
        idx = int(o.get("index") or 0)
        for kind in ("alpha_mov", "matte", "preview"):
            ent = o.get(kind) or {}
            if ent.get("exists") and ent.get("file"):
                urls["obj%d_%s" % (idx, kind)] = media_url(pid, ent["file"])
    out["urls"] = urls
    src = (project.get("source") or {}).get("path") or ""
    if src:
        from urllib.parse import quote
        out["source_url"] = "/api/roto/source?path=" + quote(str(src), safe="")
    stats = _dir_stats(project_dir(cfg, pid)) if pid and project_dir(cfg, pid).is_dir() else {"files": 0, "bytes": 0}
    out["bytes"] = stats["bytes"]
    out["bytes_human"] = human_size(stats["bytes"])
    out["file_count"] = stats["files"]
    return out


# --------------------------------------------------------------------------
# Engine probe (fast, no torch import)
# --------------------------------------------------------------------------

def _gpu_info() -> Dict[str, Any]:
    info: Dict[str, Any] = {"name": "", "vram_total_mb": 0, "vram_free_mb": 0, "vram_used_mb": 0, "busy": []}
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,memory.free,memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=6, creationflags=CREATE_NO_WINDOW,
        )
        line = (r.stdout or "").strip().splitlines()[0] if (r.stdout or "").strip() else ""
        parts = [x.strip() for x in line.split(",")]
        if len(parts) >= 4:
            info.update(name=parts[0], vram_total_mb=int(float(parts[1])),
                        vram_free_mb=int(float(parts[2])), vram_used_mb=int(float(parts[3])))
    except Exception:
        pass
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=6, creationflags=CREATE_NO_WINDOW,
        )
        for line in (r.stdout or "").strip().splitlines():
            parts = [x.strip() for x in line.split(",")]
            if len(parts) >= 3:
                try:
                    info["busy"].append({"pid": int(parts[0]), "name": Path(parts[1]).name, "mb": int(float(parts[2]))})
                except Exception:
                    pass
    except Exception:
        pass
    return info


def engine_info(cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Fast engine status for the UI (does not import torch)."""
    cfg = cfg if cfg is not None else cfgmod.load_config()
    torch_ok = importlib.util.find_spec("torch") is not None
    sam2_ok = importlib.util.find_spec("sam2") is not None
    models = []
    for m in MODELS:
        p = models_dir(cfg) / m["ckpt"]
        ok = model_downloaded(cfg, m["id"])
        models.append({
            "id": m["id"], "name": m["name"], "label": m["label"], "vram": m["vram"],
            "note": m["note"], "downloaded": ok,
            "size_mb": round(p.stat().st_size / 1048576) if ok else m["size_mb"],
        })
    gpu = _gpu_info()
    projects = list_projects(cfg)
    cache = cache_stats(cfg)
    data_root = _dir_stats(roto_dir(cfg))
    ready = bool(torch_ok and sam2_ok and any(m["downloaded"] for m in models))
    missing = []
    if not torch_ok:
        missing.append("torch (CUDA)")
    if not sam2_ok:
        missing.append("sam2")
    if not any(m["downloaded"] for m in models):
        missing.append("SAM 2.1 checkpoint")
    return {
        "dir": str(roto_dir(cfg)),
        "models_dir": str(models_dir(cfg)),
        "projects_dir": str(projects_dir(cfg)),
        "cache_dir": str(roto_cache_dir(cfg)),
        "cache_bytes": cache["bytes"],
        "cache_human": human_size(cache["bytes"]),
        "cache_files": cache["files"],
        "projects_bytes": sum(int(p.get("bytes") or 0) for p in projects),
        "projects_human": human_size(sum(int(p.get("bytes") or 0) for p in projects)),
        "data_bytes": data_root["bytes"],
        "data_human": human_size(data_root["bytes"]),
        "torch_installed": torch_ok,
        "sam2_installed": sam2_ok,
        "ready": ready,
        "missing": missing,
        "models": models,
        "default_model": default_model(cfg),
        "default_refine": default_refine(cfg),
        "default_preview_bg": default_preview_bg(cfg),
        "gpu": gpu,
        "latest": latest_project(cfg),
        "projects": projects,
    }


def detail_status(cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Detailed status including torch/CUDA (imports torch; used by cli --status)."""
    info = engine_info(cfg)
    info["torch_version"] = ""
    info["cuda_available"] = False
    info["cuda_version"] = ""
    info["device_name"] = ""
    info["sam2_version"] = ""
    try:
        import torch  # noqa: F401
        info["torch_version"] = getattr(torch, "__version__", "")
        info["cuda_available"] = bool(torch.cuda.is_available())
        info["cuda_version"] = str(getattr(torch.version, "cuda", "") or "")
        if info["cuda_available"]:
            info["device_name"] = torch.cuda.get_device_name(0)
    except Exception as exc:
        info["torch_error"] = str(exc)
    try:
        import sam2  # noqa: F401
        info["sam2_version"] = str(getattr(sam2, "__version__", "installed"))
    except Exception as exc:
        info["sam2_error"] = str(exc)
    return info
