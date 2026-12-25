"""resolve-kit Rotoscope - track a subject through a clip (SAM 2.1) and export mattes.

Examples
--------
  python cli/roto.py --status
  python cli/roto.py --probe "C:\\path\\clip.mp4"
  python cli/roto.py --video clip.mp4 --prompts "{\\"frame\\":0,\\"points\\":[[0.5,0.45,1]],\\"box\\":[0.3,0.2,0.7,0.9]}"
  python cli/roto.py --video clip.mp4 --prompts @prompts.json --model large --start 2 --end 8

Writes the project under ``<roto.dir>/projects/<id>/`` (frames, masks, output,
project.json) and updates ``<roto.dir>/latest.json`` for
``scripts/kit_14_rotoscope.py``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import config as cfgmod  # noqa: E402
from lib import roto as R  # noqa: E402


def _parse_prompts(raw):
    if not raw:
        return None
    text = str(raw).strip()
    if text.startswith("@"):
        text = Path(text[1:]).read_text(encoding="utf-8-sig")
    elif text.lower().endswith(".json") and Path(text).is_file():
        text = Path(text).read_text(encoding="utf-8-sig")
    return json.loads(text)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Track a subject through a clip and export roto mattes (SAM 2.1)")
    ap.add_argument("--video", default="", help="Source video clip")
    ap.add_argument("--prompts", default="", help="Prompts JSON (string or @file.json): frame, points [[x,y,1|0]...], box [x0,y0,x1,y1]")
    ap.add_argument("--model", default="", choices=["", *R.MODEL_IDS], help="SAM 2.1 model (default from config)")
    ap.add_argument("--name", default="", help="Project name (default: clip file name)")
    ap.add_argument("--start", type=float, default=0.0, help="Range start in seconds")
    ap.add_argument("--end", type=float, default=0.0, help="Range end in seconds (0 = end of clip)")
    ap.add_argument("--refine", dest="refine", action="store_true", default=None,
                    help="Edge refinement (guided filter) - on by default")
    ap.add_argument("--no-refine", dest="refine", action="store_false", help="Raw SAM 2.1 masks, no edge refinement")
    ap.add_argument("--alpha-mov", dest="alpha_mov", action="store_true", default=True,
                    help="Write RGBA cutout MOV (default on)")
    ap.add_argument("--no-alpha-mov", dest="alpha_mov", action="store_false", help="Skip the RGBA cutout MOV")
    ap.add_argument("--matte", dest="matte", action="store_true", default=True, help="Write luma matte MP4 (default on)")
    ap.add_argument("--no-matte", dest="matte", action="store_false", help="Skip the luma matte MP4")
    ap.add_argument("--preview", dest="preview", action="store_true", default=True, help="Write preview MP4 (default on)")
    ap.add_argument("--no-preview", dest="preview", action="store_false", help="Skip the preview MP4")
    ap.add_argument("--png-seq", action="store_true", help="Also write an RGBA PNG sequence (output/alpha_png)")
    ap.add_argument("--preview-bg", default="", help="Preview background colour (#RRGGBB)")
    ap.add_argument("--crf", type=int, default=18, help="x264 CRF for the preview / matte (lower = better)")
    ap.add_argument("--device", default="", choices=["", "cuda", "cpu"], help="Force cuda or cpu")
    ap.add_argument("--status", action="store_true", help="Print engine status JSON (torch / CUDA / models) and exit")
    ap.add_argument("--probe", nargs="?", const="", default=None, metavar="VIDEO",
                    help="Print video probe JSON for --video (or the path given right after --probe) and exit")
    args = ap.parse_args(argv)

    cfg = cfgmod.load_config()
    if args.status:
        info = R.detail_status(cfg)
        print(json.dumps(info, indent=2, ensure_ascii=False))
        return 0
    if args.probe is not None:
        probe_video = args.probe or args.video
        if not probe_video:
            print("[kit] --probe needs a video path")
            return 2
        try:
            from lib import roto_engine as RE
            print(json.dumps(RE.probe_video(probe_video), indent=2, ensure_ascii=False))
            return 0
        except Exception as exc:
            print("[kit] Probe failed: %s" % exc)
            return 2

    if not args.video:
        ap.error("--video is required (or use --status / --probe)")
    try:
        prompts = _parse_prompts(args.prompts)
    except Exception as exc:
        print("[kit] Could not read --prompts: %s" % exc)
        return 2

    try:
        from lib import roto_engine as RE
        project = RE.run(
            args.video, prompts, model=args.model or None, name=args.name or None,
            start=args.start, end=args.end, refine=args.refine,
            alpha_mov=args.alpha_mov, matte=args.matte, preview=args.preview, png_seq=args.png_seq,
            preview_bg=args.preview_bg or None, crf=args.crf, cfg=cfg,
            progress=lambda s: print(s, flush=True), device=args.device or None,
        )
    except FileNotFoundError as exc:
        print("[kit] %s" % exc)
        return 2
    except ValueError as exc:
        print("[kit] %s" % exc)
        return 2
    except Exception as exc:
        print("[kit] Rotoscope failed: %s" % exc)
        return 1

    stats = project.get("stats") or {}
    outs = project.get("outputs") or {}
    print("[kit] Done · %s · %d frames · %.1fs%s" % (
        project.get("name"), int(stats.get("frames") or 0), float(stats.get("seconds") or 0),
        " · avg coverage %d%%" % int(round(100 * float(stats.get("coverage_avg") or 0)))))
    for key, label in (("alpha_mov", "Alpha cutout"), ("matte", "Luma matte"), ("preview", "Preview")):
        ent = outs.get(key) or {}
        if ent.get("exists"):
            print("[kit] %-12s %s" % (label + ":", ent.get("path")))
    if (outs.get("png_seq") or {}).get("exists"):
        print("[kit] PNG sequence: %s (%d frames)" % (outs["png_seq"].get("path"), outs["png_seq"].get("frames") or 0))
    for o in (outs.get("objects") or []):
        nm = str(o.get("name") or ("Subject %d" % (int(o.get("index") or 0) + 1)))
        for key, label in (("alpha_mov", "Alpha"), ("matte", "Matte"), ("preview", "Preview")):
            ent = o.get(key) or {}
            if ent.get("exists"):
                print("[kit] %-18s %s" % (label + " (%s):" % nm, ent.get("path")))
    print("[kit] Project: %s" % (project.get("files") or {}).get("project"))
    print("[kit] In Resolve run Workspace > Scripts > kit_14 Rotoscope.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
