"""Caption generator CLI (local faster-whisper).

Examples:
  python cli/captions.py --input video.mp4 --mode english
  python cli/captions.py --input video.mp4 --mode hinglish --model large-v3
  python cli/captions.py --map state/maps/tl.json --mode punjabi --place
"""

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import config as cfgmod  # noqa: E402
from lib import audio, transcribe, resolve_api  # noqa: E402


def safe_stem(name):
    return re.sub(r'[<>:"/\\|?*]+', "_", str(name)).strip(" ._") or "captions"


def main():
    ap = argparse.ArgumentParser(description="resolve-kit captions")
    ap.add_argument("--input", help="single video/audio file")
    ap.add_argument("--map", dest="map_path", help="timeline V1 map JSON (timeline mode)")
    ap.add_argument("--mode", default=None, choices=["english", "hinglish", "punjabi", "auto"])
    ap.add_argument("--model", default=None, help="whisper model override (tiny/base/small/medium/large-v3)")
    ap.add_argument("--words-per-cue", type=int, default=None)
    ap.add_argument("--outdir", default=None)
    ap.add_argument("--label", default=None)
    ap.add_argument("--place", action="store_true", help="place SRT on ST1 of the current timeline")
    ap.add_argument("--no-ass", action="store_true")
    ap.add_argument("--style", default=None, help="Caption Style Studio preset id (e.g. viral-glow-word) for an extra styled ASS")
    ap.add_argument("--style-position", default="", choices=["", "lower", "center", "upper"])
    ap.add_argument("--style-scale", type=float, default=None)
    ap.add_argument("--style-highlight", default=None)
    ap.add_argument("--style-base", default=None)
    ap.add_argument("--style-font", default=None)
    ap.add_argument("--snap-beats", action="store_true",
                    help="snap caption cue boundaries to the nearest musical beat (librosa)")
    ap.add_argument("--shorts", action="store_true",
                    help="also write a YouTube Shorts pack: short cues, 9:16 ASS + VTT/SRT zip")
    ap.add_argument("--shorts-style", default=None,
                    help="Caption Style preset for the Shorts ASS (default: --style or viral-glow-word)")
    ap.add_argument("--shorts-words", type=int, default=3,
                    help="max words per Shorts cue (default 3)")
    args = ap.parse_args()

    style_opts = {}
    if args.style_position:
        style_opts["position"] = args.style_position
    if args.style_scale:
        style_opts["scale"] = args.style_scale
    if args.style_highlight:
        style_opts["highlight"] = args.style_highlight
    if args.style_base:
        style_opts["base"] = args.style_base
    if args.style_font:
        style_opts["font"] = args.style_font

    if not args.input and not args.map_path:
        ap.error("provide --input or --map")

    cfg = cfgmod.load_config()
    mode = args.mode or cfg.get("captions", {}).get("mode", "english")
    if args.words_per_cue:
        cfg["captions"]["words_per_cue"] = args.words_per_cue

    tmp = cfgmod.state_subdir(cfg, "tmp")
    wav = None
    try:
        if args.map_path:
            tl_map = json.loads(Path(args.map_path).read_text(encoding="utf-8-sig"))
            stem = safe_stem(args.label or tl_map.get("timeline_name") or "timeline")
            wav = tmp / ("%s_stitched.wav" % stem)
            print("[kit] Stitching timeline audio from %s" % args.map_path)
            _, total = audio.stitch_timeline_wav(tl_map, wav, progress=print)
        else:
            src = Path(args.input)
            stem = safe_stem(args.label or src.stem)
            wav = tmp / ("%s_16k.wav" % stem)
            print("[kit] Extracting audio from %s" % src.name)
            _, total = audio.extract_wav16k(src, wav, progress=print)
        print("[kit] Audio duration: %.2fs" % total)

        tr = transcribe.transcribe(wav, cfg, mode=mode, model_override=args.model, progress=print)
        beats = []
        if args.snap_beats:
            from lib import beatsync
            beats = beatsync.detect_beats(wav, cfg=cfg, progress=print)
            if beats:
                print("[kit] Beat grid: %d beats found - snapping cue boundaries." % len(beats))
            else:
                print("[kit] No beat grid available - captions keep their original timing.")
        outdir = Path(args.outdir) if args.outdir else cfgmod.state_subdir(cfg, "captions")
        caps = transcribe.generate_captions(tr["words"], cfg, stem=stem, outdir=outdir,
                                            mode=mode, write_ass=not args.no_ass,
                                            style=args.style, style_opts=style_opts or None,
                                            snap_beats=bool(args.snap_beats and beats), beats=beats,
                                            shorts=bool(args.shorts),
                                            shorts_style=args.shorts_style,
                                            shorts_max_words=max(1, min(6, int(args.shorts_words))))
    finally:
        # Always remove the intermediate WAV (success, error, or Ctrl+C).
        if wav is not None:
            try:
                wav.unlink()
            except OSError:
                pass

    if caps["cue_count"] == 0:
        print("[kit] No speech detected - nothing to caption.")
        return 1

    meta = {
        "srt_path": str(Path(caps["srt"]).resolve()),
        "srt_name": Path(caps["srt"]).name,
        "vtt_path": str(Path(caps["vtt"]).resolve()) if caps.get("vtt") else None,
        "ass_path": str(Path(caps["ass"]).resolve()) if caps["ass"] else None,
        "shorts_zip": (caps.get("shorts") or {}).get("zip"),
        "shorts_style": (caps.get("shorts") or {}).get("style"),
        "beats_used": caps.get("beats_used", 0),
        "beats_snapped": caps.get("beats_snapped", 0),
        "style_ass_path": str(Path(caps["style_ass"]).resolve()) if caps.get("style_ass") else None,
        "style": caps.get("style"),
        "style_opts": style_opts or None,
        "words_path": str(Path(caps["words"]).resolve()),
        "label": stem,
        "mode": mode,
        "language": tr["language"],
        "word_count": len(tr["words"]),
        "cue_count": caps["cue_count"],
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    latest = cfgmod.state_dir(cfg) / "latest_captions.json"
    latest.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    print("[kit] %d cues / %d words (%s)" % (caps["cue_count"], len(tr["words"]), tr["language"]))
    if caps.get("beats_used"):
        print("[kit] Beats  : %d snapped cue boundaries against %d beats"
              % (caps.get("beats_snapped", 0), caps["beats_used"]))
    print("[kit] SRT    : %s  (Editable in Resolve)" % caps["srt"])
    if caps.get("vtt"):
        print("[kit] VTT    : %s  (Editable in Resolve / YouTube)" % caps["vtt"])
    if caps["ass"]:
        print("[kit] ASS    : %s  (Rendered file)" % caps["ass"])
    if caps.get("style_ass"):
        print("[kit] Styled : %s  (Rendered file, style=%s)" % (caps["style_ass"], caps["style"]))
    if caps.get("shorts"):
        sh = caps["shorts"]
        print("[kit] Shorts : %s  (Rendered zip, style=%s, %d cues, 1080x1920)"
              % (sh["zip"], sh["style"], sh["cue_count"]))
    print("[kit] Words  : %s" % caps["words"])

    if args.place:
        res, project, timeline = resolve_api.get_context(cfg=cfg)
        if timeline is None:
            print("[kit] Resolve API not reachable from the CLI (external scripting is Studio-only).")
            print("[kit] SRT is saved. If Resolve is open, run kit_06_import_latest_srt.py")
            print("[kit] from Workspace > Scripts to place it on ST1.")
            return 0
        n = resolve_api.place_srt_on_st1(project, timeline, caps["srt"])
        print("[kit] Placed %d subtitle item(s) on ST1." % n)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
