"""One-command pipeline: footage folder -> organized, captioned, cut, variant, QC'd files.

  python cli/wizard.py --folder C:\\footage
  python cli/wizard.py --folder C:\\footage --stages captions,autocut,qc
  python cli/wizard.py --folder C:\\footage --dry-run
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import config as cfgmod  # noqa: E402
from lib import wizard  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="resolve-kit wizard")
    ap.add_argument("--folder", required=True)
    ap.add_argument("--stages", default="all",
                    help="comma list: ingest,captions,autocut,variants,qc,render (default all)")
    ap.add_argument("--project", default=None, help="Resolve project name (created if missing)")
    ap.add_argument("--model", default=None, help="whisper model override")
    ap.add_argument("--mode", default="auto", choices=["english", "hinglish", "punjabi", "auto"])
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cfg = cfgmod.load_config()
    stages = wizard.ALL_STAGES if args.stages.strip().lower() == "all" else \
        [s.strip() for s in args.stages.split(",") if s.strip()]
    wizard.run(
        Path(args.folder), stages=stages, cfg=cfg,
        project_name=args.project, model_override=args.model,
        mode=args.mode, dry_run=args.dry_run,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
