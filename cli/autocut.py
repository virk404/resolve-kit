"""Silence autocut CLI: detect dead air -> EDL keep-list (+ optional markers/import).

Examples:
  python cli/autocut.py --input video.mp4
  python cli/autocut.py --input video.mp4 --import      (needs Resolve open, media in pool)
  python cli/autocut.py --input video.mp4 --markers
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import config as cfgmod  # noqa: E402
from lib import audio, silence, resolve_api  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="resolve-kit silence autocut")
    ap.add_argument("--input", required=True)
    ap.add_argument("--noise-db", type=float, default=None)
    ap.add_argument("--min-silence", type=float, default=None)
    ap.add_argument("--pad", type=float, default=None)
    ap.add_argument("--min-keep", type=float, default=None)
    ap.add_argument("--out", default=None, help="EDL output path")
    ap.add_argument("--import", dest="do_import", action="store_true",
                    help="import the EDL as a new timeline via the Resolve API")
    ap.add_argument("--markers", action="store_true",
                    help="add markers at silence midpoints on the current timeline")
    args = ap.parse_args()

    cfg = cfgmod.load_config()
    sc = cfg.setdefault("silence", {})
    if args.noise_db is not None:
        sc["noise_db"] = args.noise_db
    if args.min_silence is not None:
        sc["min_silence_sec"] = args.min_silence
    if args.pad is not None:
        sc["pad_sec"] = args.pad
    if args.min_keep is not None:
        sc["min_keep_sec"] = args.min_keep

    src = Path(args.input)
    result = silence.autocut(src, cfg, out_edl=Path(args.out) if args.out else None)
    print("[kit] Total %.1fs -> keep %.1fs (remove %.1fs), %d silence(s), %d keep segment(s)"
          % (result["total_dur"], result["kept_dur"], result["removed_dur"],
             result["silence_count"], result["keep_count"]))
    print("[kit] EDL: %s" % result["edl"])

    if args.do_import:
        res, project, timeline = resolve_api.get_context(cfg=cfg)
        if project is None:
            print("[kit] Resolve not reachable - import the EDL manually (File > Import > Timeline).")
        else:
            try:
                resolve_api.import_media(project, [src])
            except Exception:
                pass
            tl = resolve_api.import_edl_as_timeline(project, result["edl"])
            print("[kit] Imported timeline: %s" % (tl.GetName() if tl else "FAILED"))

    if args.markers:
        silences = audio.detect_silences(
            src,
            noise_db=float(sc.get("noise_db", -35.0)),
            min_dur=float(sc.get("min_silence_sec", 0.35)),
        )
        res, project, timeline = resolve_api.get_context(cfg=cfg)
        if timeline is None:
            print("[kit] No timeline open - markers skipped.")
        else:
            n = resolve_api.add_markers(
                timeline, project,
                silence.silence_marker_times(silences),
                color="Blue", name_prefix="SILENCE", note="dead air midpoint",
            )
            print("[kit] Added %d silence marker(s)." % n)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
