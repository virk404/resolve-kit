"""resolve-kit: bring the latest Rotoscope result into Resolve.

Reads <roto.dir>/latest.json (written by the Rotoscope page / cli roto.py),
imports the RGBA alpha cutout MOV + luma matte MP4 into the Media Pool and lays
the cutout on V2 above the matching source clip on V1, aligned to the tracked
range.  Resolve free composites the cutout's alpha over V1, so swap or disable
the V1 clip to replace the background.  Never crashes the Resolve console.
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
                               / "Fusion" / "Scripts" / "Edit")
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

from lib import config, resolve_api, roto  # noqa: E402


def main():
    cfg = config.load_config()
    res, project, timeline = resolve_api.get_context(globals(), cfg)
    if timeline is None:
        return
    proj = roto.latest_project(cfg)
    if not proj:
        print("[kit] No Rotoscope project found - open Rotoscope in ResolveKit Studio, track a")
        print("[kit] subject and let the job finish, then run this script again.")
        return
    outputs = proj.get("outputs") or {}
    print("[kit] Rotoscope project '%s' · %s · %s frame(s)" % (
        proj.get("name") or proj.get("id"), roto.prompt_summary(proj.get("prompts")),
        (proj.get("range") or {}).get("frame_count") or 0))
    result = roto.apply_project_to_timeline(timeline, project, proj, resolve=res)
    if result.get("imported"):
        print("[kit] Imported into the Media Pool: %s" % ", ".join(result["imported"]))
    if result.get("clip"):
        print("[kit] Anchor clip on V1: %s" % result["clip"])
    if result.get("placed"):
        pl = result["placed"]
        print("[kit] Placed the RGBA cutout on V%d at frame %d (%d frames)." % (
            int(pl.get("track") or 2), int(pl.get("record_frame") or 0), int(pl.get("frames") or 0)))
        print("[kit] V2 now holds the cutout with alpha - Resolve composites it over V1.")
        print("[kit] Swap, disable or grade the V1 clip to change what shows behind the subject.")
    if result.get("marker"):
        print("[kit] Added a Teal ROTO marker at the placed frame.")
    if (outputs.get("matte") or {}).get("exists"):
        print("[kit] Luma matte is in the Media Pool: %s" % ((outputs.get("matte") or {}).get("file") or "matte"))
        print("[kit] Fusion: MediaIn (matte) -> MatteControl / AlphaMask to cut anything with the same shape.")
    for note in result.get("notes") or []:
        print("[kit] Note: %s" % note)
    if not result.get("ok"):
        print("[kit] Nothing was placed. Track a subject in Rotoscope first, then run this script again.")
    else:
        print("[kit] Done. Tip: right-click the cutout on V2 > 'Open in Fusion' or add a grade/effect to the cutout layer only.")


try:
    main()
except Exception as exc:  # never crash the Resolve console
    print("[kit] Rotoscope handoff stopped: %s" % exc)
