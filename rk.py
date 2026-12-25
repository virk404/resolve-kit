"""resolve-kit launcher: run any CLI tool from the suite folder.

Usage:
  python rk.py                 list available tools
  python rk.py captions --help
  python rk.py clean --all --dry-run
  (or from cmd.exe / Explorer:  rk.cmd captions --input video.mp4 --mode hinglish)
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CLI = ROOT / "cli"


def available():
    return sorted(p for p in CLI.glob("*.py") if not p.name.startswith("_"))


def describe(p: Path) -> str:
    try:
        text = p.read_text(encoding="utf-8-sig")
    except OSError:
        return ""
    for line in text.splitlines():
        s = line.strip().strip('"').strip("'")
        if s:
            if s.startswith("resolve-kit"):
                s = s[len("resolve-kit"):].strip(" :-")
            return s[:70]
    return ""


def usage():
    print("resolve-kit tools (run: rk.cmd <tool> [args]   or   python rk.py <tool> [args])")
    print("=" * 72)
    for p in available():
        print("  %-12s %s" % (p.stem, describe(p)))
    print("-" * 72)
    print("Each tool supports --help, e.g.:  rk.cmd captions --help")
    print("Full examples: README.md")


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("help", "list", "--help", "-h"):
        usage()
        return 0
    name = args[0]
    if name.endswith(".py"):
        name = name[:-3]
    script = CLI / (name + ".py")
    if not script.is_file():
        print("Unknown tool: %s" % args[0])
        print()
        usage()
        return 2
    return subprocess.call([sys.executable, str(script)] + args[1:])


if __name__ == "__main__":
    raise SystemExit(main())
