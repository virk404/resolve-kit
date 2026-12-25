"""QC audit CLI.

  python cli/qc.py --input video.mp4
  python cli/qc.py --input video.mp4 --srt captions.srt
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import config as cfgmod  # noqa: E402
from lib import qc  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="resolve-kit QC audit")
    ap.add_argument("--input", required=True)
    ap.add_argument("--srt", default=None)
    args = ap.parse_args()

    cfg = cfgmod.load_config()
    report = qc.audit(args.input, srt=Path(args.srt) if args.srt else None, cfg=cfg)
    print(json.dumps({k: report[k] for k in ("verdict", "duration_sec")}, indent=2))
    print("[kit] Loudness: %s" % report["loudness"])
    print("[kit] Black frames: %d | Freeze frames: %d"
          % (len(report.get("black_frames") or []), len(report.get("freeze_frames") or [])))
    if report.get("captions"):
        cap = report["captions"]
        print("[kit] Captions: %d cues, issues: %s"
              % (cap.get("cue_count", 0), "; ".join(cap.get("issues", [])) or "none"))
    print("[kit] Report saved under state/reports/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
