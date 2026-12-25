"""Color CLI: exposure stats + batch LUT bake.

  python cli/color.py --input video.mp4 --stats
  python cli/color.py --input video.mp4 --lut look.cube --out graded.mp4
  python cli/color.py --batch C:\\footage --lut look.cube
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import config as cfgmod  # noqa: E402
from lib import color  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="resolve-kit color tools")
    ap.add_argument("--input", default=None)
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--lut", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--batch", default=None, help="folder of clips to grade")
    args = ap.parse_args()

    cfg = cfgmod.load_config()
    outdir = cfgmod.state_subdir(cfg, "color")

    if args.batch:
        if not args.lut:
            ap.error("--batch needs --lut")
        files = [p for p in Path(args.batch).iterdir()
                 if p.suffix.lower() in {".mp4", ".mov", ".mkv", ".m4v"}]
        outs = color.batch_apply_lut(files, args.lut, outdir / "graded")
        print("[kit] Graded %d clip(s) -> %s" % (len(outs), outdir / "graded"))
        return 0

    if not args.input:
        ap.error("provide --input (or --batch)")

    if args.stats:
        stats = color.clip_stats(args.input)
        stats["suggested_gamma_offset"] = color.suggest_exposure(stats)
        path = outdir / ("%s_stats.json" % Path(args.input).stem)
        path.write_text(json.dumps(stats, indent=2), encoding="utf-8")
        print("[kit] mean luma %.1f (min %.1f, max %.1f)"
              % (stats["mean_yavg"], stats["min_yavg"], stats["max_yavg"]))
        print("[kit] Stats: %s" % path)
        return 0

    if args.lut:
        out = Path(args.out) if args.out else outdir / ("%s_graded.mp4" % Path(args.input).stem)
        color.apply_lut(args.input, args.lut, out)
        print("[kit] Graded: %s" % out)
        return 0

    ap.error("choose --stats or --lut")


if __name__ == "__main__":
    raise SystemExit(main())
