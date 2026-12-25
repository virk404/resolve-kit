"""B-roll CLI: keyword matching against a local library + lower-thirds.

  python cli/broll.py --words state/captions/x.words.json --library D:\\Broll
  python cli/broll.py --words ... --library ... --sheets
  python cli/broll.py --lower-third "virk404::Editor" --png lower.png
  python cli/broll.py --burn video.mp4 --png lower.png --start 2 --end 7 --out out.mp4
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import config as cfgmod  # noqa: E402
from lib import broll, prep, transcribe  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="resolve-kit b-roll + lower thirds")
    ap.add_argument("--words", default=None)
    ap.add_argument("--library", default=None)
    ap.add_argument("--max", type=int, default=4)
    ap.add_argument("--sheets", action="store_true", help="contact sheet per top candidate")
    ap.add_argument("--lower-third", default=None, help='title::subtitle')
    ap.add_argument("--png", default=None)
    ap.add_argument("--burn", default=None, help="video to overlay the PNG on")
    ap.add_argument("--start", type=float, default=1.0)
    ap.add_argument("--end", type=float, default=6.0)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    cfg = cfgmod.load_config()
    outdir = cfgmod.state_subdir(cfg, "broll")

    if args.lower_third:
        title, _, subtitle = args.lower_third.partition("::")
        png = Path(args.png) if args.png else outdir / "lower_third.png"
        out_png = broll.lower_third_png(title.strip(), subtitle.strip(), png, cfg=cfg)
        print("[kit] Lower third: %s" % out_png)
        if args.burn:
            if not args.out:
                ap.error("--burn needs --out")
            broll.burn_lower_third(args.burn, out_png, args.out, args.start, args.end)
            print("[kit] Burned: %s" % args.out)
        return 0

    if not args.words or not args.library:
        ap.error("provide --words and --library (or --lower-third)")

    words = transcribe.load_words(Path(args.words))
    keywords = broll.extract_keywords(words, top_n=20)
    library = broll.index_library(args.library)
    matches = broll.match_candidates(keywords, library, max_candidates=args.max)

    print("[kit] %d asset(s) indexed, %d keyword(s) matched" % (len(library), len(matches)))
    for kw in keywords:
        word = kw["keyword"]
        cands = matches.get(word, [])
        if cands:
            print("  %-14s x%-3d -> %s" % (word, kw["count"], cands[0]["name"]))
    report = {"keywords": keywords, "matches": matches}
    path = outdir / (Path(args.words).stem + "_broll.json")
    path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print("[kit] Report: %s" % path)

    if args.sheets:
        sheet_dir = outdir / "sheets"
        made = 0
        for word, cands in list(matches.items())[:12]:
            if cands:
                prep.contact_sheet(Path(cands[0]["path"]),
                                   sheet_dir / ("%s.png" % word),
                                   cfg=cfg, interval_sec=2.0, cols=3, rows=3, thumb_w=280)
                made += 1
        print("[kit] %d candidate sheet(s) -> %s" % (made, sheet_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
