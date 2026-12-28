"""resolve-kit Reel Recipe - break a reference Reel down into a rebuildable recipe.

Examples
--------
  python cli/reelrecipe.py --status
  python cli/reelrecipe.py -i "C:\\path\\reel.mp4"
  python cli/reelrecipe.py -i reel.mp4 --name "Beach walk" --tighten
  python cli/reelrecipe.py -i reel.mp4 --look golden_hour --no-stems --no-ocr --ocr-fps 1

Reads a video file you already have (nothing is downloaded or uploaded) and
writes ``state/recipes/<slug>/`` with recipe.json, recipe.md, guide.md, a
rebuilt draft.mp4 + draft.edl, captions.srt, storyboard.jpg, per-shot thumbs and
optional Demucs stems. Updates ``state/recipes/latest.json`` for
``scripts/kit_15_reel_recipe.py``.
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
from lib import reelrecipe as R  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description="Break a reference Reel into a rebuildable recipe, guide, draft MP4 and EDL")
    ap.add_argument("-i", "--input", default="", help="Source reel video file (MP4/MOV/MKV/WebM)")
    ap.add_argument("--name", default="", help="Recipe name (default: the file name)")
    ap.add_argument("--no-rebuild", dest="rebuild", action="store_false", default=True,
                    help="Skip rendering draft.mp4 + draft.edl (recipe and guide only)")
    ap.add_argument("--no-ocr", dest="ocr", action="store_false", default=True,
                    help="Skip reading on-screen text (RapidOCR)")
    ap.add_argument("--no-stems", dest="stems", action="store_false", default=True,
                    help="Skip splitting audio into stems (Demucs)")
    ap.add_argument("--no-speech", dest="speech", action="store_false", default=True,
                    help="Skip speech transcription (uses an already-cached Whisper model)")
    ap.add_argument("--tighten", action="store_true", default=False,
                    help="Trim long silent gaps in the rebuilt draft (and EDL)")
    ap.add_argument("--no-lut", dest="lut", action="store_false", default=True,
                    help="Do not bake the matched built-in Look LUT into the draft")
    ap.add_argument("--look", default="auto",
                    help="Look to bake into the draft: auto (match), none, or a built-in id (%s)" % ", ".join(R.LOOK_IDS))
    ap.add_argument("--ocr-fps", type=float, default=2.0, help="Frames per second sampled for text detection (0.25-8, default 2)")
    ap.add_argument("--status", action="store_true", help="Print optional-dependency status JSON and exit")
    ap.add_argument("--latest", action="store_true", help="Print the latest saved recipe summary JSON and exit")
    args = ap.parse_args(argv)

    cfg = cfgmod.load_config()
    if args.status:
        print(json.dumps(R.optional_status(cfg), indent=2, ensure_ascii=False))
        return 0
    if args.latest:
        rec = R.load_latest(cfg)
        if not rec:
            print("[kit] No Reel Recipe has been saved yet.")
            return 0
        print(json.dumps({"slug": rec.get("slug"), "name": rec.get("name"), "dir": rec.get("dir"),
                          "summary": rec.get("summary"), "files": rec.get("files")}, indent=2, ensure_ascii=False))
        return 0
    if not str(args.input or "").strip():
        ap.error("--input is required (or use --status / --latest)")

    try:
        recipe = R.analyze(
            args.input, name=args.name, rebuild=args.rebuild, ocr=args.ocr, stems=args.stems,
            speech=args.speech, tighten=args.tighten, lut=args.lut, look=args.look, ocr_fps=args.ocr_fps,
            progress=lambda s: print(s, flush=True), cfg=cfg,
        )
    except FileNotFoundError as exc:
        print("[kit] %s" % exc)
        return 2
    except ValueError as exc:
        print("[kit] %s" % exc)
        return 2
    except Exception as exc:
        print("[kit] Reel Recipe failed: %s" % exc)
        return 1

    out_dir = Path(recipe.get("dir") or (R.recipes_root(cfg) / str(recipe.get("slug") or "recipe")))
    files = recipe.get("files") or {}
    summary = recipe.get("summary") or {}
    audio = recipe.get("audio") or {}
    draft = recipe.get("draft") or {}
    print("[kit] Done - %s (%d shot%s, %.1fs, %s)" % (
        recipe.get("name"), int(summary.get("shots") or 0), "" if int(summary.get("shots") or 0) == 1 else "s",
        float(recipe.get("duration") or 0), "%s x %s" % (summary.get("resolution"), summary.get("aspect"))))
    print("[kit] Recipe   : %s" % (out_dir / "recipe.md"))
    print("[kit] Guide    : %s" % (out_dir / "guide.md"))
    if draft.get("ok"):
        print("[kit] Draft    : %s  (%.1fs%s)" % (out_dir / "draft.mp4", float(draft.get("duration") or 0),
                                                   ", Look: %s" % draft.get("look_name") if draft.get("look_name") else ""))
        print("[kit] EDL      : %s  (%d event%s)" % (out_dir / "draft.edl", len(draft.get("segments") or []),
                                                      "" if len(draft.get("segments") or []) == 1 else "s"))
    else:
        print("[kit] Draft    : not rebuilt - %s" % (draft.get("note") or "skipped"))
    if summary.get("look_id"):
        print("[kit] Look     : %s (%s%% match, %s)" % (summary.get("look_name"), summary.get("look_pct"), summary.get("look_confidence")))
    if summary.get("caption_style"):
        print("[kit] Captions : style %s (%s%% match)" % (summary.get("caption_style"), summary.get("caption_pct")))
    if files.get("srt"):
        print("[kit] SRT      : %s  (%d cues from %s)" % (out_dir / "captions.srt", int((recipe.get("captions_file") or {}).get("cues") or 0),
                                                           (recipe.get("captions_file") or {}).get("source")))
    if files.get("storyboard"):
        print("[kit] Board    : %s" % (out_dir / "storyboard.jpg"))
    if audio.get("has_audio"):
        bits = []
        if summary.get("bpm"):
            bits.append("%.0f BPM (%s)" % (float(summary["bpm"]), summary.get("tempo_label") or "steady"))
        if summary.get("lufs") is not None:
            bits.append("%.1f LUFS" % float(summary["lufs"]))
        if summary.get("speech_status") == "done":
            bits.append("%d speech word%s" % (int(summary.get("speech_words") or 0), "" if int(summary.get("speech_words") or 0) == 1 else "s"))
        bits.append("stems: %s" % (summary.get("stems_status") or "skipped"))
        print("[kit] Audio    : %s" % " | ".join(bits))
    else:
        print("[kit] Audio    : no audio track (audio sections skipped)")
    if summary.get("text_tracks"):
        print("[kit] Text     : %d on-screen text track%s (%s)" % (int(summary["text_tracks"]), "" if int(summary["text_tracks"]) == 1 else "s", summary.get("ocr_status")))
    else:
        print("[kit] Text     : %s" % (summary.get("ocr_status") or "skipped"))
    for n in recipe.get("notes") or []:
        print("[kit] Note     : %s" % n)
    print("[kit] In Resolve run Workspace > Scripts > Reel Recipe (kit_15).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
