"""Render CLI: platform presets, silence-cut renders, styled caption burns, timeline snapshots.

  python cli/render.py --input video.mp4 --preset youtube
  python cli/render.py --input video.mp4 --autocut          (detect + render the cut)
  python cli/render.py --input video.mp4 --style viral-glow-word --out out.mp4
  python cli/render.py --input video.mp4 --style yellow-pop-caps --text "demo line" --duration 6
  python cli/render.py --input video.mp4 --subs captions.viral-glow-word.ass --out out.mp4
  python cli/render.py --version --note "before grade"      (Resolve snapshot)
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import config as cfgmod  # noqa: E402
from lib import silence, deliver, resolve_api  # noqa: E402


def _style_opts(args):
    opts = {}
    if args.style_position:
        opts["position"] = args.style_position
    if args.style_scale:
        opts["scale"] = args.style_scale
    if args.style_highlight:
        opts["highlight"] = args.style_highlight
    if args.style_base:
        opts["base"] = args.style_base
    if args.style_font:
        opts["font"] = args.style_font
    return opts or None


def main():
    ap = argparse.ArgumentParser(description="resolve-kit render")
    ap.add_argument("--input", default=None)
    ap.add_argument("--preset", default="youtube", choices=["youtube", "shorts", "review"])
    ap.add_argument("--out", default=None)
    ap.add_argument("--autocut", action="store_true", help="detect silences and render only kept parts")
    ap.add_argument("--version", action="store_true", help="snapshot the current Resolve timeline")
    ap.add_argument("--note", default="")
    # --- styled caption burn-in (Caption Style Studio) ---
    ap.add_argument("--style", default=None, help="Caption Style Studio preset id to burn into the video")
    ap.add_argument("--subs", default=None, help="existing .ass file to burn into the video")
    ap.add_argument("--text", default=None, help="demo caption text when there is no transcript")
    ap.add_argument("--words", default=None, help="explicit words JSON (defaults to latest transcript)")
    ap.add_argument("--srt", default=None, help="explicit SRT (defaults to latest transcript)")
    ap.add_argument("--start", type=float, default=0.0, help="start time in seconds for the burn")
    ap.add_argument("--duration", type=float, default=None, help="seconds to render (default: whole clip)")
    ap.add_argument("--height", type=int, default=None, help="output height (default: keep/source)")
    ap.add_argument("--crf", type=int, default=20, help="x264 quality (lower = better)")
    ap.add_argument("--ratio", default="16:9", choices=["16:9", "9:16"], help="canvas: 16:9 long-form or 9:16 reels")
    ap.add_argument("--style-position", default="", choices=["", "lower", "center", "upper"])
    ap.add_argument("--style-scale", type=float, default=None)
    ap.add_argument("--style-highlight", default=None)
    ap.add_argument("--style-base", default=None)
    ap.add_argument("--style-font", default=None)
    args = ap.parse_args()

    cfg = cfgmod.load_config()
    outdir = cfgmod.state_subdir(cfg, "renders")

    if args.version:
        res, project, timeline = resolve_api.get_context(cfg=cfg)
        if timeline is None:
            print("[kit] No timeline open - nothing to snapshot.")
            return 1
        info = deliver.version_snapshot(timeline, project, cfg, note=args.note)
        print("[kit] Snapshot v%02d -> %s" % (info["version"], info["dir"]))
        return 0

    if not args.input:
        ap.error("provide --input (or --version)")

    src = Path(args.input)
    if not src.is_file():
        print("[kit] Input not found: %s" % src)
        return 1

    if args.style or args.subs:
        from lib import caption_preview as cp

        if args.subs:
            ass_path = Path(args.subs)
            if not ass_path.is_file():
                print("[kit] Subtitle file not found: %s" % ass_path)
                return 1
            out = Path(args.out) if args.out else outdir / ("%s_subs.mp4" % src.stem)
            print("[kit] Burning %s into %s ..." % (ass_path.name, src.name))
            cp.burn_video(src, ass_path, out, start=args.start or 0.0,
                          duration=args.duration, height=int(args.height or (1280 if args.ratio == "9:16" else 1080)),
                          crf=int(args.crf), timeout=3600, ratio=args.ratio)
            print("[kit] Rendered file: %s  (burned captions, not editable in Resolve)" % out)
            return 0

        if not args.text and not args.words and not args.srt:
            # No explicit transcript: rely on the latest captions run (demo fallback if none).
            pass
        out = Path(args.out) if args.out else outdir / (
            "%s_%s.mp4" % (src.stem, str(args.style).replace("_", "-")))
        info = cp.render_full_video(
            src, args.style, out, opts=_style_opts(args),
            words=args.words, srt=args.srt, text=args.text,
            start=args.start or 0.0, duration=args.duration,
            height=int(args.height or (1280 if args.ratio == "9:16" else 1080)), crf=int(args.crf), cfg=cfg,
            progress=lambda m: print(m), ratio=args.ratio,
        )
        print("[kit] Style: %s  |  cues: %d  |  source: %s" % (
            info["style_name"], info["cues"], info["source"]))
        print("[kit] Rendered file: %s  (burned captions, not editable in Resolve)" % info["out"])
        return 0

    if args.autocut:
        ac = silence.autocut(src, cfg)
        out = Path(args.out) if args.out else outdir / ("%s_cut_%s.mp4" % (src.stem, args.preset))
        deliver.render_cut(src, ac["keeps"], out, cfg=cfg)
        print("[kit] Cut render: %s (%.1fs)" % (out, ac["kept_dur"]))
        return 0

    out = Path(args.out) if args.out else outdir / ("%s_%s.mp4" % (src.stem, args.preset))
    deliver.render_preset(src, out, preset=args.preset, cfg=cfg)
    print("[kit] Render: %s" % out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
