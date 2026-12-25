"""Regenerate the built-in Looks LUTs in luts\\ (procedural .cube files, no downloads).

Run from the suite root:  python tools\\make_luts.py [--force]
lib\\color.py also writes any missing .cube automatically on first use, so this
helper is only needed to force a clean rebuild after editing LOOKS in lib\\color.py.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import color  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Rebuild ResolveKit's built-in Looks LUTs (luts\\*.cube)")
    ap.add_argument("--force", action="store_true", help="rewrite every .cube even if it already exists")
    args = ap.parse_args()
    t0 = time.time()
    paths = color.ensure_looks(force=args.force)
    print("[looks] %d built-in Looks in %s" % (len(paths), color.looks_dir()))
    for look, p in zip(color.LOOKS, paths):
        print("  %-15s %-16s %6.1f KB  %s" % (look["id"], look["name"], p.stat().st_size / 1024.0, p.name))
    print("[looks] done in %.2fs (LUT_3D_SIZE %d, no internet needed)" % (time.time() - t0, color.LUT_SIZE))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
