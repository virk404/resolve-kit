"""resolve-kit: mark dead air on the first V1 clip's source file."""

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

from lib import audio, config, resolve_api  # noqa: E402


def main():
    cfg = config.load_config()
    res, project, timeline = resolve_api.get_context(globals(), cfg)
    if timeline is None:
        return
    items = timeline.GetItemListInTrack("video", 1) or []
    if not items:
        print("[kit] Track V1 is empty.")
        return
    item = sorted(items, key=lambda i: int(i.GetStart() or 0))[0]
    mpi = item.GetMediaPoolItem()
    path = str(mpi.GetClipProperty("File Path") or "") if mpi else ""
    if not path or not Path(path).exists():
        print("[kit] First V1 clip has no readable source file.")
        return
    fps = resolve_api.timeline_fps(timeline, project)
    start_sec = (int(item.GetStart() or 0) - int(timeline.GetStartFrame() or 0)) / fps
    dur = int(item.GetDuration() or 0) / fps
    sc = cfg.get("silence", {})
    silences = audio.detect_silences(
        path,
        noise_db=float(sc.get("noise_db", -35.0)),
        min_dur=float(sc.get("min_silence_sec", 0.35)),
    )
    times = []
    for s, e in silences:
        mid = (s + e) / 2.0
        if mid < dur - 0.1:
            times.append(start_sec + mid)
    n = resolve_api.add_markers(timeline, project, times, "Blue",
                                "SILENCE", "dead air midpoint")
    print("[kit] %d silence marker(s) from %s" % (n, Path(path).name))


main()
