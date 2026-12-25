"""Scene detection CLI.

  python cli/scenes.py --input video.mp4                 (list scene times)
  python cli/scenes.py --input video.mp4 --markers       (markers on current timeline)
  python cli/scenes.py --input video.mp4 --split         (EDL that cuts at scenes)
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import config as cfgmod  # noqa: E402
from lib import scenes, resolve_api  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="resolve-kit scene detection")
    ap.add_argument("--input", required=True)
    ap.add_argument("--threshold", type=float, default=None)
    ap.add_argument("--markers", action="store_true")
    ap.add_argument("--split", action="store_true")
    args = ap.parse_args()

    cfg = cfgmod.load_config()
    sc = cfg.setdefault("scenes", {})
    if args.threshold is not None:
        sc["threshold"] = args.threshold

    if args.split:
        result = scenes.split_on_scenes(Path(args.input), cfg)
        print("[kit] %d scene(s), %d segment(s) -> %s"
              % (result["scene_count"], result["segment_count"], result["edl"]))
        return 0

    times = scenes.detect_scenes(
        args.input,
        threshold=float(sc.get("threshold", 0.35)),
        min_interval=float(sc.get("min_interval_sec", 0.8)),
    )
    print("[kit] %d scene change(s):" % len(times))
    for t in times[:40]:
        print("   %8.2fs" % t)

    if args.markers:
        res, project, timeline = resolve_api.get_context(cfg=cfg)
        if timeline is None:
            print("[kit] No timeline open - markers skipped.")
            return 0
        n = resolve_api.add_markers(timeline, project, times, color="Cyan",
                                    name_prefix="SCENE", note="scene change",
                                    limit=int(sc.get("max_markers", 400)))
        print("[kit] Added %d scene marker(s)." % n)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
