"""Reel Recipe - break a reference Instagram Reel down into a rebuildable recipe.

Local-only: reads a video file the user already has (never downloads anything),
measures shots, motion, audio, stems, speech, colour, on-screen text and caption
style, then writes a recipe (JSON + Markdown), a step-by-step Resolve guide, a
rebuilt draft MP4 and a CMX 3600 EDL into ``state/recipes/<slug>/``.

Every section degrades gracefully: missing optional packages (Demucs, RapidOCR),
no speech model, no audio track, or a failed draft render each produce a plain
note instead of stopping the rest of the recipe.
"""

from __future__ import annotations

import datetime as _dt
import json
import re
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import color as color_mod
from . import config
from . import recipe_audio
from . import recipe_build
from . import recipe_color
from . import recipe_docs
from . import recipe_media as rm
from . import recipe_text
from . import recipe_video

RECIPE_VERSION = 1
_GENERATED = ("recipe.json", "recipe.md", "guide.md", "draft.mp4", "draft.edl", "captions.srt", "storyboard.jpg")
_GENERATED_DIRS = ("thumbs", "stems", ".work")

LOOK_IDS = [str(l.get("id")) for l in color_mod.LOOKS]


# --------------------------------------------------------------------------
# Paths + helpers
# --------------------------------------------------------------------------

def recipes_root(cfg: Optional[Dict[str, Any]] = None) -> Path:
    cfg = cfg if cfg is not None else config.load_config()
    return config.state_subdir(cfg, "recipes")


def slugify(text: Any) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")
    s = re.sub(r"-{2,}", "-", s)
    return s[:48].strip("-") or "recipe"


def pretty_name(text: Any) -> str:
    s = re.sub(r"[_\-]+", " ", str(text or "")).strip()
    s = re.sub(r"\s+", " ", s)
    return " ".join(w if w.isupper() and len(w) <= 4 else (w[:1].upper() + w[1:]) for w in s.split()) or "Reel"


def _now() -> tuple:
    now = _dt.datetime.now()
    return now.isoformat(timespec="seconds"), now.strftime("%d %b %Y, %H:%M")


def _clean_previous(out_dir: Path) -> None:
    for name in _GENERATED:
        p = out_dir / name
        try:
            if p.is_file():
                p.unlink()
        except OSError:
            pass
    for name in _GENERATED_DIRS:
        p = out_dir / name
        try:
            if p.is_dir():
                shutil.rmtree(p)
        except OSError:
            pass


def _validate_look(look: Any) -> str:
    val = str(look or "auto").strip()
    if val in ("auto", "none", ""):
        return val or "auto"
    if val not in LOOK_IDS:
        raise ValueError("Unknown Look '%s'. Use auto, none, or one of: %s" % (val, ", ".join(LOOK_IDS)))
    return val


def _friendly_probe_error(exc: Exception, media: Path) -> str:
    low = str(exc).lower()
    if isinstance(exc, FileNotFoundError):
        if "ffprobe" in low or "ffmpeg" in low:
            return "ffmpeg was not found on this PC. Open Setup & Help to install it, then run Reel Recipe again."
        return "File not found: %s. Pick the reel again - it may have been moved or renamed." % media
    if "no video stream" in low:
        return "%s does not contain a video track Reel Recipe can read. Use an MP4 or MOV reel." % media.name
    return "Could not read %s as a video (%s)." % (media.name, str(exc)[:140])


# --------------------------------------------------------------------------
# Optional dependency status + saved recipe lookup
# --------------------------------------------------------------------------

def optional_status(cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = cfg if cfg is not None else config.load_config()
    st = recipe_audio.optional_status(cfg)
    st["ocr_available"] = recipe_text.ocr_available()
    return st


def _summary_row(r: Dict[str, Any]) -> Dict[str, Any]:
    info = r.get("input") or {}
    draft = r.get("draft") or {}
    files = r.get("files") or {}
    color = r.get("color") or {}
    audio = r.get("audio") or {}
    caps = ((r.get("text") or {}).get("captions") or {})
    return {
        "slug": r.get("slug"), "name": r.get("name"), "created": r.get("created"),
        "created_local": r.get("created_local"), "duration": info.get("duration"),
        "width": info.get("width"), "height": info.get("height"), "orient": info.get("orientation"),
        "fps": info.get("fps"), "shots": len(r.get("shots") or []),
        "has_audio": bool(info.get("has_audio")), "draft_ok": bool(draft.get("ok")),
        "storyboard": "storyboard.jpg" if files.get("storyboard") else "",
        "look_name": color.get("look_name") or "", "look_id": color.get("look_id") or "",
        "caption_style": caps.get("style_name") or "", "source_name": info.get("name") or "",
        "has_srt": bool(files.get("srt")), "has_stems": bool(files.get("stems")),
    }


def list_saved(cfg: Optional[Dict[str, Any]] = None, limit: int = 30) -> List[Dict[str, Any]]:
    root = recipes_root(cfg)
    rows: List[Dict[str, Any]] = []
    try:
        for child in root.iterdir():
            if not child.is_dir():
                continue
            rj = child / "recipe.json"
            if not rj.is_file():
                continue
            try:
                data = json.loads(rj.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(data, dict):
                rows.append(_summary_row(data))
    except OSError:
        return []
    rows.sort(key=lambda r: str(r.get("created") or ""), reverse=True)
    return rows[: max(1, int(limit))]


def load_latest(cfg: Optional[Dict[str, Any]] = None, slug: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Load a saved recipe: the given slug, or the most recent one."""
    root = recipes_root(cfg)
    if slug:
        d = root / slugify(slug)
        rj = d / "recipe.json"
        if rj.is_file():
            try:
                return json.loads(rj.read_text(encoding="utf-8"))
            except Exception:
                return None
        return None
    lp = root / "latest.json"
    if not lp.is_file():
        return None
    try:
        meta = json.loads(lp.read_text(encoding="utf-8"))
        d = root / str(meta.get("slug") or "")
        rj = d / "recipe.json"
        if not rj.is_file():
            return None
        return json.loads(rj.read_text(encoding="utf-8"))
    except Exception:
        return None


def recipe_dir(slug: str, cfg: Optional[Dict[str, Any]] = None) -> Path:
    return recipes_root(cfg) / slugify(slug)


MEDIA_TYPES = {
    ".mp4": "video/mp4", ".mov": "video/quicktime", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".png": "image/png", ".wav": "audio/wav", ".srt": "text/plain; charset=utf-8",
    ".edl": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8", ".json": "application/json",
}


def media_file(cfg: Optional[Dict[str, Any]], slug: str, relpath: str) -> Optional[Path]:
    """Resolve a file inside state/recipes/<slug>/ for serving; None if unsafe or missing."""
    root = recipes_root(cfg).resolve()
    base = (root / slugify(slug)).resolve()
    try:
        base.relative_to(root)
    except ValueError:
        return None
    rel = str(relpath or "").replace("\\", "/").strip().strip("/")
    if not rel:
        return None
    parts = rel.split("/")
    if any(p in ("", ".", "..") or p.startswith(".") for p in parts):
        return None
    target = (base / rel).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        return None
    if not target.is_file() or target.suffix.lower() not in MEDIA_TYPES:
        return None
    return target


def delete_recipe(slug: str, cfg: Optional[Dict[str, Any]] = None) -> bool:
    """Delete one saved recipe folder; clears latest.json if it pointed there."""
    s = slugify(slug)
    root = recipes_root(cfg).resolve()
    d = (root / s).resolve()
    try:
        d.relative_to(root)
    except ValueError:
        return False
    if not d.is_dir() or d == root:
        return False
    shutil.rmtree(d, ignore_errors=True)
    lp = root / "latest.json"
    try:
        if lp.is_file():
            meta = json.loads(lp.read_text(encoding="utf-8"))
            if str(meta.get("slug") or "") == s:
                lp.unlink()
    except Exception:
        pass
    return not d.exists()


# --------------------------------------------------------------------------
# Main entry point
# --------------------------------------------------------------------------

def analyze(input_path: Any, *, name: str = "", rebuild: bool = True, ocr: bool = True,
            stems: bool = True, speech: bool = True, tighten: bool = False, lut: bool = True,
            look: str = "auto", ocr_fps: float = 2.0,
            progress: Optional[Callable[[str], None]] = None,
            cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Run the full Reel Recipe analysis and write all outputs. Returns the recipe dict."""
    def say(msg: str) -> None:
        if progress:
            try:
                progress(msg)
            except Exception:
                pass

    media = Path(str(input_path or "")).expanduser()
    if not str(input_path or "").strip():
        raise ValueError("No reel file was given. Choose the MP4/MOV you want to break down.")
    if not media.is_file():
        raise ValueError("File not found: %s. Pick the reel again - it may have been moved or renamed." % media)
    look = _validate_look(look)
    try:
        ocr_fps = float(ocr_fps)
    except (TypeError, ValueError):
        ocr_fps = 2.0
    ocr_fps = max(0.25, min(8.0, ocr_fps))
    cfg = cfg if cfg is not None else config.load_config()
    try:
        info = rm.probe(media)
    except Exception as exc:
        raise ValueError(_friendly_probe_error(exc, media))
    duration = float(info.get("duration") or 0.0)
    if duration <= 0.05:
        raise ValueError("%s has no readable duration. Re-export the reel and try again." % media.name)
    fps = float(info.get("fps") or 30.0)

    display = str(name or "").strip() or pretty_name(media.stem)
    slug = slugify(name or media.stem)
    root = recipes_root(cfg)
    out_dir = root / slug
    out_dir.mkdir(parents=True, exist_ok=True)
    _clean_previous(out_dir)
    work = out_dir / ".work"
    work.mkdir(parents=True, exist_ok=True)
    created_iso, created_local = _now()
    say("[reel recipe] Reading %s (%sx%s, %.1fs, %s fps)..." % (media.name, info["width"], info["height"], duration, info["fps"]))

    notes: List[str] = []
    # 1) Picture -----------------------------------------------------------------
    video, vextra = recipe_video.analyze(media, info, progress=progress, work_dir=out_dir)
    shots = video.get("shots") or []
    if video.get("note"):
        notes.append(str(video["note"]))
    say("[reel recipe] Found %d shot%s." % (len(shots), "" if len(shots) == 1 else "s"))

    # 2) Sound -------------------------------------------------------------------
    audio, _aextra = recipe_audio.analyze(media, duration, cfg, work, want_stems=stems,
                                          want_speech=speech, progress=progress)
    # Move stems from .work/stems to the recipe folder and make paths relative.
    moved_stems: List[str] = []
    try:
        st_src = work / "stems"
        if st_src.is_dir():
            st_dst = out_dir / "stems"
            if st_dst.exists():
                shutil.rmtree(st_dst, ignore_errors=True)
            shutil.move(str(st_src), str(st_dst))
            for tr in (audio.get("stems") or {}).get("tracks") or []:
                p = Path(str(tr.get("path") or ""))
                rel = "stems/%s.wav" % str(tr.get("id") or p.stem)
                if (out_dir / rel).is_file():
                    tr["file"] = rel
                    tr["path"] = rel
                    moved_stems.append(rel)
                elif p.is_file():
                    # Fall back to whatever file Demucs actually wrote.
                    rel2 = "stems/" + p.name
                    if (out_dir / rel2).is_file():
                        tr["file"] = rel2
                        tr["path"] = rel2
                        moved_stems.append(rel2)
            if not moved_stems:
                shutil.rmtree(st_dst, ignore_errors=True)
            else:
                tmp_left = out_dir / "stems" / ".tmp"
                if tmp_left.is_dir():
                    shutil.rmtree(tmp_left, ignore_errors=True)
    except Exception as exc:
        notes.append("Stems could not be moved into the recipe folder (%s)." % str(exc)[:100])
    stems_block = audio.get("stems") or {}
    if stems and stems_block.get("status") not in ("done", None) and stems_block.get("note"):
        if stems_block.get("status") in ("unavailable", "failed"):
            notes.append(str(stems_block.get("note")))
    speech_block = audio.get("speech") or {}
    if speech and speech_block.get("status") in ("unavailable", "failed") and speech_block.get("note"):
        notes.append(str(speech_block["note"]))

    # 3) Shots: talking head vs b-roll (uses speech timing) ------------------------
    try:
        recipe_video.classify(shots, speech_block.get("segments") or [])
    except Exception as exc:
        notes.append("Shot types could not be classified (%s)." % str(exc)[:100])
    try:
        recipe_audio.apply_beat_sync(audio, [s["start"] for s in shots[1:]])
    except Exception:
        pass

    # 4) Colour --------------------------------------------------------------------
    color = recipe_color.analyze(vextra.get("color_frames") or [], duration)
    if color.get("ok"):
        say("[reel recipe] Colour: closest built-in Look is %s (%s%%)." % (color.get("look_name"), color.get("match_pct")))
    else:
        notes.append(str(color.get("note") or "Colour analysis was skipped."))

    # 5) On-screen text + caption style --------------------------------------------
    text_block, _tmeta = recipe_text.analyze(media, duration, fps=fps, ocr_fps=ocr_fps,
                                             progress=progress, skip=not ocr)
    if ocr and text_block.get("ocr_status") in ("unavailable", "failed") and text_block.get("note"):
        notes.append(str(text_block["note"]))
    say("[reel recipe] Text: %d on-screen text track%s." % (len(text_block.get("tracks") or []), "" if len(text_block.get("tracks") or []) == 1 else "s"))

    # 6) Caption file (OCR captions first, else speech transcript) -------------------
    cues: List[Dict[str, Any]] = []
    cue_source = "none"
    try:
        if text_block.get("ocr_status") == "done":
            cues = recipe_text.cues_from_tracks(text_block.get("tracks") or [], duration)
            if cues:
                cue_source = "ocr"
        if not cues and speech_block.get("status") == "done" and (speech_block.get("segments") or []):
            cues = recipe_text.cues_from_segments(speech_block.get("segments") or [], duration)
            if cues:
                cue_source = "speech"
        if cues:
            recipe_text.write_srt(cues, out_dir / "captions.srt")
    except Exception as exc:
        notes.append("The caption file could not be written (%s)." % str(exc)[:100])
        cues, cue_source = [], "none"
    captions_file = {"file": "captions.srt" if cues else "", "source": cue_source, "cues": len(cues)}

    # 7) Draft rebuild + EDL -----------------------------------------------------------
    draft: Dict[str, Any] = {}
    eff_look: Optional[str] = None
    if rebuild:
        if lut and look != "none":
            if look == "auto":
                if color.get("look_id") and int(color.get("match_pct") or 0) >= 50:
                    eff_look = str(color["look_id"])
                else:
                    notes.append("No bundled Look was close enough to bake into the draft (best: %s at %s%%); the draft keeps the reel's original grade. Pass --look <id> to force one." % (
                        color.get("look_name") or "none", color.get("match_pct") or 0))
            else:
                eff_look = look
        silences: List[Any] = []
        if tighten and audio.get("has_audio"):
            try:
                silences = recipe_audio.silent_gaps(media, noise_db=-34.0, min_dur=0.7)
            except Exception:
                silences = []
        try:
            draft = recipe_build.build_draft(
                media, info, shots, out_dir, name=display, look_id=eff_look, tighten=tighten,
                silences=silences, fade_in=float(video.get("fade_in") or 0),
                fade_out=float(video.get("fade_out") or 0), progress=progress)
        except Exception as exc:
            draft = {"ok": False, "note": "The draft could not be rendered (%s). The recipe files were still saved." % str(exc)[:160]}
        if not draft.get("ok") and draft.get("note"):
            notes.append(str(draft["note"]))
    else:
        draft = {"ok": False, "note": "Draft rebuild was turned off for this run (recipe and guide only)."}
        notes.append(str(draft["note"]))
    if not lut:
        notes.append("The Look LUT was not baked into the draft.")
    if look == "none":
        notes.append("Look baking was turned off for the draft.")

    # 8) Assemble the recipe -------------------------------------------------------------
    fps_disp = round(fps, 2)
    inp = {
        "path": str(media.resolve()), "name": media.name, "bytes": int(info.get("bytes") or 0),
        "size_mb": round(float(info.get("bytes") or 0) / 1048576.0, 2),
        "width": info.get("width"), "height": info.get("height"), "fps": fps_disp, "fps_rational": info.get("fps_rational"),
        "duration": round(duration, 2), "aspect": info.get("aspect"), "orientation": info.get("orientation"),
        "has_audio": bool(info.get("has_audio")), "audio_channels": info.get("audio_channels"),
        "audio_codec": info.get("audio_codec"), "video_codec": info.get("video_codec"),
        "bitrate_kbps": info.get("bitrate_kbps"), "resolution": "%s x %s" % (info.get("width"), info.get("height")),
    }
    # Stems block: relative paths only.
    clean_stems = {k: v for k, v in (audio.get("stems") or {}).items() if k not in ("paths",)}
    for tr in clean_stems.get("tracks") or []:
        if not tr.get("file"):
            tr.pop("path", None)
    audio["stems"] = clean_stems
    # Speech: cap what is stored (already capped) and keep only summary fields.
    speech_clean = {k: v for k, v in (audio.get("speech") or {}).items() if k not in ("word_list",)}
    audio["speech"] = speech_clean
    # Draft: strip absolute paths + heavy event list.
    draft_clean = {k: v for k, v in draft.items() if k not in ("path", "edl_path", "events")}
    if draft_clean.get("ok"):
        draft_clean["file"] = "draft.mp4"
        if draft_clean.get("edl_path") or draft_clean.get("edl"):
            draft_clean["edl"] = "draft.edl"
    draft_clean.pop("edl_path", None)

    # Make sure every shot has no leftover private keys and carries its thumb.
    for s in shots:
        s.setdefault("ramp", None)
        s.setdefault("speech_cover", 0.0)

    storyboard = "storyboard.jpg" if video.get("storyboard") else ""
    has_srt = bool(captions_file["file"])
    files = {
        "dir": str(out_dir), "recipe_json": "recipe.json", "recipe_md": "recipe.md", "guide_md": "guide.md",
        "storyboard": storyboard,
        "draft": "draft.mp4" if draft_clean.get("ok") else "",
        "edl": "draft.edl" if (out_dir / "draft.edl").is_file() else "",
        "srt": "captions.srt" if has_srt else "",
        "stems": moved_stems, "stems_dir": "stems" if moved_stems else "",
        "thumbs": "thumbs" if any(s.get("thumb") for s in shots) else "",
    }
    transitions = {
        "cuts": max(0, len(shots) - 1),
        "cut_times": [s["start"] for s in shots[1:]],
        "dissolves": video.get("dissolves") or [],
        "fade_in": float(video.get("fade_in") or 0.0), "fade_out": float(video.get("fade_out") or 0.0),
        "fade_throughs": video.get("fade_throughs") or [],
        "cut_on_beat": (audio.get("beat_sync") or {}).get("cut_on_beat") or [],
        "cut_on_beat_pct": (audio.get("beat_sync") or {}).get("cut_on_beat_pct"),
    }
    opts = {"rebuild": bool(rebuild), "ocr": bool(ocr), "stems": bool(stems), "speech": bool(speech),
            "tighten": bool(tighten), "lut": bool(lut), "look": look, "ocr_fps": ocr_fps}
    recipe: Dict[str, Any] = {
        "version": RECIPE_VERSION,
        "slug": slug, "name": display, "created": created_iso, "created_local": created_local,
        "dir": str(out_dir), "source": inp["path"], "fps": fps_disp, "duration": round(duration, 2),
        "input": inp,
        "shots": shots,
        "transitions": transitions,
        "ramps": video.get("ramp_candidates") or [],
        "audio": audio,
        "color": color,
        "text": text_block,
        "captions_file": captions_file,
        "draft": draft_clean,
        "files": files,
        "options": opts,
        "optional": optional_status(cfg),
        "storyboard": storyboard,
        "notes": notes,
        "highlights": [],
        "summary": {},
    }
    # Trim internal heavy bits.
    if isinstance(recipe.get("text"), dict):
        recipe["text"].pop("_meta", None)
    recipe["highlights"] = recipe_docs.highlights(recipe)
    recipe["summary"] = _build_summary(recipe)

    # 9) Write outputs -------------------------------------------------------------------
    try:
        (out_dir / "recipe.json").write_text(json.dumps(recipe, indent=1, ensure_ascii=False), encoding="utf-8")
        (out_dir / "recipe.md").write_text(recipe_docs.render_recipe_md(recipe), encoding="utf-8")
        (out_dir / "guide.md").write_text(recipe_docs.render_guide_md(recipe), encoding="utf-8")
        latest = {
            "slug": slug, "name": display, "dir": str(out_dir), "source": inp["path"],
            "fps": fps_disp, "duration": round(duration, 2),
            "draft": files["draft"], "edl": files["edl"], "recipe": "recipe.json", "guide": "guide.md",
            "storyboard": storyboard, "created": created_iso, "created_local": created_local,
            "shots": len(shots), "has_audio": inp["has_audio"], "width": inp["width"], "height": inp["height"],
        }
        (root / "latest.json").write_text(json.dumps(latest, indent=1, ensure_ascii=False), encoding="utf-8")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    recipe["_out_dir"] = str(out_dir)
    return recipe


def _build_summary(r: Dict[str, Any]) -> Dict[str, Any]:
    info = r.get("input") or {}
    shots = r.get("shots") or []
    audio = r.get("audio") or {}
    color = r.get("color") or {}
    text = r.get("text") or {}
    draft = r.get("draft") or {}
    caps = text.get("captions") or {}
    speech = audio.get("speech") or {}
    loud = audio.get("loudness") or {}
    return {
        "shots": len(shots),
        "cuts": max(0, len(shots) - 1),
        "talking_shots": sum(1 for s in shots if s.get("kind") in ("talking_head", "presenter")),
        "broll_shots": sum(1 for s in shots if s.get("is_broll")),
        "average_shot": round(float(info.get("duration") or 0) / max(1, len(shots)), 2),
        "resolution": info.get("resolution"), "aspect": info.get("aspect"), "orientation": info.get("orientation"),
        "fps": info.get("fps"), "duration": info.get("duration"), "has_audio": bool(info.get("has_audio")),
        "bpm": audio.get("bpm"), "tempo_label": audio.get("tempo_label") or "",
        "cut_on_beat_pct": (audio.get("beat_sync") or {}).get("cut_on_beat_pct"),
        "speech_words": int(speech.get("words") or 0) if speech.get("status") == "done" else 0,
        "speech_pct": speech.get("coverage_pct") if speech.get("status") == "done" else None,
        "lufs": loud.get("lufs"), "true_peak_db": loud.get("true_peak_db"),
        "look_id": color.get("look_id") or "", "look_name": color.get("look_name") or "",
        "look_pct": color.get("match_pct") if color.get("look_id") else None,
        "look_confidence": color.get("confidence") if color.get("look_id") else "",
        "caption_style_id": caps.get("style_id") if caps.get("detected") else "",
        "caption_style": caps.get("style_name") if caps.get("detected") else "",
        "caption_pct": caps.get("match_pct") if caps.get("detected") else None,
        "text_tracks": len(text.get("tracks") or []),
        "ocr_status": text.get("ocr_status") or "skipped",
        "stems_status": (audio.get("stems") or {}).get("status") or "skipped",
        "speech_status": speech.get("status") or "skipped",
        "ramps": len(r.get("ramps") or []),
        "sfx": len(audio.get("sfx") or []),
        "draft_ok": bool(draft.get("ok")), "draft_duration": draft.get("duration") if draft.get("ok") else None,
        "draft_look": draft.get("look_name") if draft.get("ok") else "",
        "fade_in": (r.get("transitions") or {}).get("fade_in") or 0.0,
        "fade_out": (r.get("transitions") or {}).get("fade_out") or 0.0,
        "dissolves": len((r.get("transitions") or {}).get("dissolves") or []),
    }


def run(input_path: Any, **kwargs: Any) -> Dict[str, Any]:
    """Alias used by the CLI + server."""
    return analyze(input_path, **kwargs)
