"""Audio cleanup CLI: denoise+loudnorm, ducking, beat markers.

  python cli/audiofx.py --input video.mp4 --clean
  python cli/audiofx.py --input video.mp4 --beats
  python cli/audiofx.py --input video.mp4 --beats --markers
  python cli/audiofx.py --duck-voice voice.wav --music music.mp3 --out mixed.wav
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import config as cfgmod  # noqa: E402
from lib import audio_fx, resolve_api  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="resolve-kit audio FX")
    ap.add_argument("--input", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--clean", action="store_true", help="denoise + loudnorm")
    ap.add_argument("--denoise", default=None, choices=["afftdn", "arnndn"])
    ap.add_argument("--beats", action="store_true")
    ap.add_argument("--markers", action="store_true")
    ap.add_argument("--duck-voice", default=None)
    ap.add_argument("--music", default=None)
    args = ap.parse_args()

    cfg = cfgmod.load_config()
    outdir = cfgmod.state_subdir(cfg, "audio")

    if args.duck_voice and args.music:
        out = Path(args.out) if args.out else outdir / "ducked_mix.m4a"
        audio_fx.duck_music(args.duck_voice, args.music, out, cfg=cfg)
        print("[kit] Ducked mix: %s" % out)
        return 0

    if not args.input:
        ap.error("provide --input (or --duck-voice + --music)")

    if args.clean:
        out = Path(args.out) if args.out else outdir / ("%s_clean.mp4" % Path(args.input).stem)
        audio_fx.clean_voice(args.input, out, cfg=cfg, denoise=args.denoise)
        print("[kit] Cleaned: %s" % out)
        return 0

    if args.beats:
        times = audio_fx.beat_times(args.input, cfg=cfg)
        print("[kit] %d beat(s) detected." % len(times))
        csv = outdir / ("%s_beats.csv" % Path(args.input).stem)
        csv.write_text("\n".join("%.3f" % t for t in times), encoding="ascii")
        print("[kit] Beats CSV: %s" % csv)
        if args.markers:
            res, project, timeline = resolve_api.get_context(cfg=cfg)
            if timeline is None:
                print("[kit] No timeline open - markers skipped.")
            else:
                n = resolve_api.add_markers(timeline, project, times, color="Purple",
                                            name_prefix="BEAT", note="music beat",
                                            limit=int(cfg.get("beats", {}).get("max_markers", 500)))
                print("[kit] Added %d beat marker(s)." % n)
        return 0

    ap.error("choose --clean, --beats or --duck-voice/--music")


if __name__ == "__main__":
    raise SystemExit(main())
