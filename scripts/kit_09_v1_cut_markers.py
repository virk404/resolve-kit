"""resolve-kit: drop Yellow markers at every V1 cut boundary."""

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

from lib import config, resolve_api  # noqa: E402


def main():
    cfg = config.load_config()
    res, project, timeline = resolve_api.get_context(globals(), cfg)
    if timeline is None:
        return
    clips = timeline.GetItemListInTrack("video", 1) or []
    if not clips:
        print("[kit] Track V1 has no clips.")
        return
    tl_start = int(timeline.GetStartFrame() or 0)
    fps = resolve_api.timeline_fps(timeline, project)
    boundaries = set()
    for clip in clips:
        rel = int(clip.GetStart() or 0) - tl_start
        if rel > 0:
            boundaries.add(rel)
    added = 0
    for idx, frame in enumerate(sorted(boundaries), start=1):
        if timeline.AddMarker(frame, "Yellow", "CUT %d" % idx,
                              "V1 cut boundary (%.2fs)" % (frame / fps), 1):
            added += 1
    print("[kit] Marked %d/%d V1 cut boundaries." % (added, len(boundaries)))


main()
