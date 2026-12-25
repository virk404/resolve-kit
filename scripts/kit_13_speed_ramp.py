"""resolve-kit: apply the latest Edit Machine speed ramp inside Resolve.

Reads state/ramps/latest.json (written by the Edit Machine / cli ramp.py), drops
Orange keyframe markers on the open timeline at every ramp key and best-effort
retimes the selected clip (or V1 clip) to the ramp's average speed.  On Resolve
free builds without a native speed setter it still adds the markers and points
you at the baked clip + EDL - it never crashes the console.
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

from lib import config, ramps, resolve_api  # noqa: E402


def main():
    cfg = config.load_config()
    plan = ramps.latest_plan(cfg)
    res, project, timeline = resolve_api.get_context(globals(), cfg)
    if timeline is None:
        return
    if not plan:
        print("[kit] No speed ramp plan found - open Edit Machine in ResolveKit Studio and press")
        print("[kit] 'Bake ramped clip' (or 'Save plan') first, then run this script again.")
        return
    preset = (plan.get("preset") or {}).get("name") or "Ramp"
    print("[kit] Applying speed ramp '%s' · %d KF · avg %.2fx · %.2fs -> %.2fs" % (
        preset, int(plan.get("kf") or len(plan.get("keys") or [])), float(plan.get("avg_speed") or 1.0),
        float(plan.get("duration") or 0), float(plan.get("out_duration") or 0)))
    result = ramps.apply_plan_to_timeline(timeline, project, plan, resolve=res)
    if result.get("clip"):
        print("[kit] Target clip: %s" % result["clip"])
    if result.get("retimed"):
        print("[kit] Native retime applied via %s (average speed %.2fx)." % (
            result.get("method"), float(plan.get("avg_speed") or 1.0)))
    else:
        print("[kit] Native speed setter is not available on this Resolve build - nothing was changed on the clip.")
    if result.get("markers"):
        print("[kit] Added %d Orange ramp marker(s) at the keyframe times." % result["markers"])
    for note in result.get("notes") or []:
        print("[kit] Note: %s" % note)
    files = plan.get("files") or {}
    if files.get("mp4"):
        state = "ready" if files.get("mp4_exists") else "missing"
        print("[kit] Baked ramp clip (%s): %s" % (state, files.get("mp4_path") or files.get("mp4")))
    if files.get("edl_path"):
        print("[kit] EDL for the baked clip: %s" % files.get("edl_path"))
    print("[kit] Tip: to see the exact curve in Resolve, import the baked MP4 (or its EDL) and place it on V1.")


try:
    main()
except Exception as exc:  # never crash the Resolve console
    print("[kit] Speed ramp stopped: %s" % exc)
