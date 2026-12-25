"""Text-based editing CLI.

Step 1 (prepare): transcribe and write an editable transcript.
  python cli/textcut.py --prepare --input video.mp4
Step 2: open the .transcript.txt, delete words/sentences you do not want.
Step 3 (apply): rebuild the cut from your edit.
  python cli/textcut.py --apply --words state/textcut/video.words.json --txt state/textcut/video.transcript.txt
  add --import to create the new timeline in Resolve and place the new SRT on ST1.

Suggestions:
  python cli/textcut.py --suggest --words state/textcut/video.words.json
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import config as cfgmod  # noqa: E402
from lib import audio, textedit, transcribe, resolve_api  # noqa: E402


def safe_stem(name):
    return re.sub(r'[<>:"/\\|?*]+', "_", str(name)).strip(" ._") or "edit"


def cmd_prepare(args, cfg):
    src = Path(args.input)
    stem = safe_stem(args.label or src.stem)
    outdir = cfgmod.state_subdir(cfg, "textcut")
    tmp = cfgmod.state_subdir(cfg, "tmp")

    if args.map_path:
        tl_map = json.loads(Path(args.map_path).read_text(encoding="utf-8-sig"))
        wav = tmp / ("%s_stitched.wav" % stem)
        audio.stitch_timeline_wav(tl_map, wav, progress=print)
    else:
        wav = tmp / ("%s_16k.wav" % stem)
        audio.extract_wav16k(src, wav, progress=print)

    try:
        tr = transcribe.transcribe(wav, cfg, mode=args.mode or "auto",
                                   model_override=args.model, progress=print)
    finally:
        try:
            wav.unlink()
        except OSError:
            pass
    if not tr["words"]:
        print("[kit] No speech detected.")
        return 1

    words_path = transcribe.save_words(tr["words"], outdir / ("%s.words.json" % stem))
    txt_path = textedit.build_transcript(tr["words"], outdir / ("%s.transcript.txt" % stem))
    print("[kit] Words JSON : %s" % words_path)
    print("[kit] Transcript : %s" % txt_path)
    print("[kit] Edit the transcript (delete words), then run --apply.")
    return 0


def cmd_apply(args, cfg):
    result = textedit.run_textcut(
        Path(args.words), Path(args.txt), cfg,
        media=Path(args.input) if args.input else None,
        tl_map_path=Path(args.map_path) if args.map_path else None,
        tight=args.tight,
    )
    print("[kit] kept %d words, deleted %d" % (result["kept_words"], result["deleted_words"]))
    if result["added_words"]:
        print("[kit] WARNING: added words were ignored: %s" % " ".join(result["added_words"][:20]))
    print("[kit] New duration: %.1fs" % result["new_duration_sec"])
    print("[kit] EDL: %s" % result["edl"])
    if result["srt"]:
        print("[kit] SRT: %s" % result["srt"])

    if args.do_import:
        res, project, timeline = resolve_api.get_context(cfg=cfg)
        if project is None:
            print("[kit] Resolve not reachable - import the EDL manually.")
            return 0
        if args.input:
            try:
                resolve_api.import_media(project, [Path(args.input)])
            except Exception:
                pass
        tl = resolve_api.import_edl_as_timeline(project, result["edl"])
        if tl is not None:
            print("[kit] Imported timeline: %s" % tl.GetName())
            if result["srt"]:
                n = resolve_api.place_srt_on_st1(project, tl, result["srt"])
                print("[kit] Placed %d subtitle item(s) on ST1." % n)
    return 0


def cmd_suggest(args, cfg):
    words = transcribe.load_words(Path(args.words))
    fillers = textedit.filler_report(words)
    retakes = textedit.retake_suggestions(words)
    print("[kit] Filler words: %d" % len(fillers))
    for f in fillers[:25]:
        print("   %7.2fs  %s" % (f["start"], f["text"]))
    print("[kit] Possible retakes: %d" % len(retakes))
    for r in retakes[:10]:
        print("   cut %.2f-%.2fs : %s" % (r["cut_start"], r["cut_end"], r["phrase"]))
    out = cfgmod.state_subdir(cfg, "textcut") / (Path(args.words).stem + ".suggestions.json")
    out.write_text(json.dumps({"fillers": fillers, "retakes": retakes}, indent=2), encoding="utf-8")
    print("[kit] Saved: %s" % out)
    return 0


def main():
    ap = argparse.ArgumentParser(description="resolve-kit text-based editing")
    ap.add_argument("--prepare", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--suggest", action="store_true")
    ap.add_argument("--input", default=None, help="source video (file mode)")
    ap.add_argument("--map", dest="map_path", default=None, help="timeline map JSON (timeline mode)")
    ap.add_argument("--words", default=None)
    ap.add_argument("--txt", default=None)
    ap.add_argument("--model", default=None)
    ap.add_argument("--mode", default=None, choices=["english", "hinglish", "punjabi", "auto"])
    ap.add_argument("--label", default=None)
    ap.add_argument("--tight", action="store_true", help="also cut long natural pauses")
    ap.add_argument("--import", dest="do_import", action="store_true")
    args = ap.parse_args()

    cfg = cfgmod.load_config()
    if args.prepare:
        if not args.input and not args.map_path:
            ap.error("--prepare needs --input or --map")
        return cmd_prepare(args, cfg)
    if args.apply:
        if not args.words or not args.txt:
            ap.error("--apply needs --words and --txt")
        return cmd_apply(args, cfg)
    if args.suggest:
        if not args.words:
            ap.error("--suggest needs --words")
        return cmd_suggest(args, cfg)
    ap.error("choose --prepare, --apply or --suggest")


if __name__ == "__main__":
    raise SystemExit(main())
