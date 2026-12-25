"""Auto-reframe CLI: face-tracked 9:16 / 1:1 renders.

  python cli/reframe.py --input video.mp4
  python cli/reframe.py --input video.mp4 --aspect 1:1 --out square.mp4
  python cli/reframe.py --input gameplay.mp4 --pip facecam.mp4
  python cli/reframe.py --input video.mp4 --safe
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import config as cfgmod  # noqa: E402
from lib import reframe  # noqa: E402


def parse_aspect(text):
    a, b = text.replace("x", ":").split(":")
    return int(a), int(b)


def main():
    ap = argparse.ArgumentParser(description="resolve-kit auto-reframe")
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--aspect", default="9:16")
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--no-detect", action="store_true", help="center crop, skip face tracking")
    ap.add_argument("--pip", default=None, help="facecam file for gameplay PiP layout")
    ap.add_argument("--safe", action="store_true", help="render a 10s safe-area guide preview")
    args = ap.parse_args()

    cfg = cfgmod.load_config()
    src = Path(args.input)
    outdir = cfgmod.state_subdir(cfg, "variants")

    if args.safe:
        out = reframe.safe_area_preview(src, outdir / ("%s_safearea.mp4" % src.stem))
        print("[kit] Safe-area preview: %s" % out)
        return 0

    if args.pip:
        out = Path(args.out) if args.out else outdir / ("%s_pip_9x16.mp4" % src.stem)
        reframe.render_pip(src, Path(args.pip), out, pip_width=int(cfg["reframe"].get("pip_width", 400)))
        print("[kit] PiP vertical: %s" % out)
        return 0

    aspect = parse_aspect(args.aspect)
    out = Path(args.out) if args.out else outdir / ("%s_%dx%d.mp4" % (src.stem, aspect[0], aspect[1]))
    if args.no_detect:
        cfg["reframe"]["detect"] = False
    reframe.render_vertical(src, out, aspect=aspect, out_w=args.width, cfg=cfg)
    print("[kit] Reframed: %s" % out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
