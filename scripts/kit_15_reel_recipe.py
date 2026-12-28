"""resolve-kit: bring the latest Reel Recipe into DaVinci Resolve.

Reads state/recipes/latest.json (written by the Reel Recipe page / cli
reelrecipe.py), imports the rebuilt draft.mp4 (or the original source reel if no
draft was rendered) into the Media Pool, adds a new timeline with it, and drops
coloured markers for every cut, b-roll / talking-head shot, sound-effect hit,
speed ramp and caption cue.  When captions.srt exists it is placed on subtitle
track 1 (ST1) so the recipe can be rebuilt shot by shot.

Resolve free has no scriptable EDL import / LUT assignment, so those stay
manual (the guide.md in the recipe folder walks through them).  Never crashes
the Resolve console.
"""

import os
import sys
from pathlib import Path


def _kit_root():
    """Find the suite root without relying on __file__ (Resolve exec's menu scripts)."""
    here_candidates = []
    try:
        here_candidates.append(Path(__file__).resolve().parent)
    except NameError:
        pass
    try:
        if sys.argv and sys.argv[0] and sys.argv[0] not in ("-c", "-"):
            here_candidates.append(Path(sys.argv[0]).resolve().parent)
    except Exception:
        pass
    appdata = os.environ.get("APPDATA")
    if appdata:
        here_candidates.append(Path(appdata) / "Blackmagic Design" / "DaVinci Resolve"
                               / "Support" / "Fusion" / "Scripts" / "Edit")
    programdata = os.environ.get("PROGRAMDATA")
    if programdata:
        here_candidates.append(Path(programdata) / "Blackmagic Design" / "DaVinci Resolve"
                               / "Support" / "Fusion" / "Scripts" / "Edit")
    for here in here_candidates:
        marker = here / "_resolve_kit_root.txt"
        if marker.exists():
            try:
                root = Path(marker.read_text(encoding="utf-8-sig").strip())
                if (root / "lib" / "resolve_api.py").exists():
                    return root
            except Exception:
                pass
        if (here.parent / "lib" / "resolve_api.py").exists():
            return here.parent
    cwd = Path.cwd()
    if (cwd / "lib" / "resolve_api.py").exists():
        return cwd
    raise SystemExit("resolve-kit root not found - run install.ps1")


sys.path.insert(0, str(_kit_root()))

from lib import config, resolve_api  # noqa: E402


def _recipes_root(cfg):
    """state/recipes without importing the heavy analysis modules into Resolve's Python."""
    try:
        return Path(config.state_subdir(cfg, "recipes"))
    except Exception:
        return Path(config.state_dir(cfg)) / "recipes"


def _marker_times(recipe):
    """Collect (times, colour, prefix, note) groups from the recipe timeline."""
    groups = []
    shots = recipe.get("shots") or []
    broll = [float(s.get("start") or 0.0) for s in shots[1:] if s.get("is_broll")]
    talk = [float(s.get("start") or 0.0) for s in shots[1:] if s.get("is_talking")]
    if broll:
        groups.append((broll, "Yellow", "BROLL", "B-roll shot"))
    if talk:
        groups.append((talk, "Green", "TALK", "Talking-head / presenter shot"))
    trans = recipe.get("transitions") or {}
    cuts = [float(t) for t in (trans.get("cut_times") or []) if float(t) > 0.05]
    if cuts:
        groups.append((cuts, "Cyan", "CUT", "Cut"))
    for d in (trans.get("dissolves") or []):
        try:
            groups.append(([float(d.get("t") or d.get("time") or 0.0)], "Lilac", "DISSOLVE",
                           "%.2fs dissolve" % float(d.get("dur") or d.get("duration") or 0.5)))
        except (TypeError, ValueError):
            pass
    ramps = recipe.get("ramps") or []
    ramp_times = []
    notes = []
    for rp in ramps:
        for key in ("t_fast", "t_slow"):
            try:
                v = float(rp.get(key))
            except (TypeError, ValueError):
                continue
            if v > 0.05:
                ramp_times.append(v)
                notes.append(str(rp.get("label") or "Speed ramp"))
    if ramp_times:
        groups.append((ramp_times, "Orange", "RAMP", "; ".join(dict.fromkeys(notes)) or "Speed ramp"))
    sfx = (recipe.get("audio") or {}).get("sfx") or []
    sfx_times = []
    for s in sfx:
        try:
            sfx_times.append(float(s.get("t")))
        except (TypeError, ValueError):
            pass
    if sfx_times:
        groups.append((sfx_times, "Red", "SFX?", "Possible sound effect (guess - listen first)"))
    text = (recipe.get("text") or {}).get("tracks") or []
    cap_starts = []
    for tr in text:
        role = str(tr.get("role") or "")
        if role in ("captions", "caption_word", "top_captions", "subtitle", "lower_text"):
            try:
                cap_starts.append(float(tr.get("start") or 0.0))
            except (TypeError, ValueError):
                pass
    if cap_starts:
        groups.append((cap_starts, "Pink", "TEXT", "On-screen caption / text"))
    speech = (recipe.get("audio") or {}).get("speech") or {}
    if not cap_starts and speech.get("status") == "done":
        seg_times = []
        for seg in (speech.get("segments") or [])[:40]:
            try:
                seg_times.append(float(seg.get("start") or 0.0))
            except (TypeError, ValueError):
                pass
        if seg_times:
            groups.append((seg_times, "Pink", "SPEECH", "Spoken line"))
    return groups


def _recipe_folder(cfg):
    import json
    meta = {}
    root = _recipes_root(cfg)
    try:
        lp = root / "latest.json"
        if lp.is_file():
            meta = json.loads(lp.read_text(encoding="utf-8"))
    except Exception:
        meta = {}
    slug = str(meta.get("slug") or "").strip()
    if not slug or "/" in slug or "\\" in slug or ".." in slug or slug.startswith("."):
        return None, None, meta
    d = root / slug
    if not d.is_dir():
        return None, None, meta
    return slug, d, meta


def _import_timeline(project, draft_path, source_path, name):
    """Import the draft (or source), make a timeline. Returns (timeline, imported_path, note)."""
    for path, is_draft in ((draft_path, True), (source_path, False)):
        if not path or not Path(path).is_file():
            continue
        items = resolve_api.import_media(project, [path])
        if not items:
            return None, path, "Resolve could not import %s into the Media Pool." % Path(path).name
        tl = resolve_api.create_timeline_from_clip(project, name, items[0])
        if tl is not None:
            try:
                project.SetCurrentTimeline(tl)
            except Exception:
                pass
            return tl, path, ""
        return None, path, "Imported %s but could not create a timeline from it." % Path(path).name
    return None, "", "Neither the draft nor the source file could be found on disk."


def main():
    cfg = config.load_config()
    res, project, active_tl = resolve_api.get_context(globals(), cfg)
    if project is None:
        return
    slug, folder, meta = _recipe_folder(cfg)
    if not folder:
        print("[kit] No Reel Recipe found - open Reel Recipe in ResolveKit Studio, pick a reel and")
        print("[kit] press Break it down. Then run this script again.")
        return
    try:
        import json
        recipe = json.loads((folder / "recipe.json").read_text(encoding="utf-8"))
    except Exception as exc:
        print("[kit] Could not read the saved recipe (%s). Run Reel Recipe again." % exc)
        return

    name = str(recipe.get("name") or meta.get("name") or slug)
    files = recipe.get("files") or {}
    draft_path = folder / (files.get("draft") or "draft.mp4")
    source_path = Path(str((recipe.get("input") or {}).get("path") or ""))
    srt_path = folder / (files.get("srt") or "captions.srt")
    print("[kit] Reel Recipe '%s' - %d shot(s), %.1fs%s" % (
        name, len(recipe.get("shots") or []), float(recipe.get("duration") or 0),
        (", Look: %s" % recipe["color"]["look_name"]) if (recipe.get("color") or {}).get("look_id") else ""))

    timeline = None
    chosen = ""
    note = ""
    # If the open timeline already holds the draft, reuse it instead of duplicating.
    if active_tl is not None:
        try:
            for item in (active_tl.GetItemListInTrack("video", 1) or []):
                mp_item = item.GetMediaPoolItem()
                if mp_item is None:
                    continue
                fname = str(mp_item.GetClipProperty("File Path") or "")
                if fname and draft_path.is_file() and Path(fname).resolve() == draft_path.resolve():
                    timeline = active_tl
                    chosen = str(draft_path)
                    break
        except Exception:
            timeline = None
    if timeline is None:
        timeline, chosen, note = _import_timeline(project, draft_path, source_path, "Reel Recipe - " + name[:48])
    if timeline is None:
        print("[kit] %s" % (note or "Could not prepare a timeline."))
        print("[kit] Open the draft manually from: %s" % folder)
        return
    if active_tl is not None and timeline is active_tl:
        print("[kit] Using the open timeline - it already holds %s." % Path(chosen).name)
    elif Path(chosen) == draft_path:
        print("[kit] Draft imported into the Media Pool: %s" % draft_path.name)
        print("[kit] New timeline created: %s" % (timeline.GetName() or ("Reel Recipe - " + name)))
    else:
        print("[kit] No draft.mp4 found - imported the original reel instead: %s" % Path(chosen).name)
        print("[kit] New timeline created: %s" % (timeline.GetName() or ("Reel Recipe - " + name)))

    # Markers -------------------------------------------------------------------
    try:
        resolve_api.clear_markers(timeline, colors=["Yellow", "Green", "Cyan", "Lilac", "Orange", "Red", "Pink"])
    except Exception:
        pass
    total_markers = 0
    for times, colour, prefix, note_txt in _marker_times(recipe):
        try:
            n = resolve_api.add_markers(timeline, project, times, colour, prefix, note_txt, limit=80)
            total_markers += int(n or 0)
            if n:
                print("[kit] %s markers: %d" % (prefix, n))
        except Exception as exc:
            print("[kit] Could not add %s markers: %s" % (prefix, exc))
    if total_markers == 0:
        print("[kit] No markers were needed (single continuous shot, no text or SFX detected).")

    # Captions on ST1 ------------------------------------------------------------
    if srt_path.is_file():
        try:
            placed = resolve_api.place_srt_on_st1(project, timeline, srt_path)
            if placed:
                print("[kit] Placed %d caption cue(s) on subtitle track 1 (ST1) from %s." % (int(placed), srt_path.name))
            else:
                print("[kit] The SRT could not be placed automatically - drag %s onto ST1." % srt_path.name)
        except Exception as exc:
            print("[kit] Subtitle import skipped (%s) - drag %s onto ST1 manually." % (exc, srt_path.name))
    else:
        print("[kit] No captions.srt in this recipe (no on-screen text or speech was found).")

    # Next steps -------------------------------------------------------------------
    look = (recipe.get("color") or {})
    if look.get("look_id"):
        print("[kit] Colour: in the Colour page add a LUT / grade to match '%s' (%s%% match)." % (
            look.get("look_name"), look.get("match_pct")))
    if recipe.get("ramps"):
        print("[kit] Speed ramps: see the Orange RAMP markers and 'Speed & motion' in guide.md.")
    if (recipe.get("audio") or {}).get("stems", {}).get("status") == "done":
        print("[kit] Stems are in %s (vocals / drums / bass / other)." % (folder / "stems"))
    print("[kit] Recipe: %s" % (folder / "recipe.md"))
    print("[kit] Guide : %s" % (folder / "guide.md"))
    print("[kit] Done. Use the shot markers to rebuild the edit shot by shot in your own footage.")


try:
    main()
except Exception as exc:  # never crash the Resolve console
    print("[kit] Reel Recipe stopped: %s" % exc)
