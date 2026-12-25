"""resolve-kit disk cleaner: report or delete generated files.

Examples:
  python cli/clean.py                          # report sizes, delete nothing
  python cli/clean.py --tmp --yes              # leftover temp audio only
  python cli/clean.py --roto --yes             # Rotoscope frame-picker cache (safe)
  python cli/clean.py --renders --variants     # pick categories (asks first)
  python cli/clean.py --state --yes            # everything under state/
  python cli/clean.py --all --yes              # state/ + tests/media (keeps models)
  python cli/clean.py --all --older-than 7 -y  # only files older than 7 days
  python cli/clean.py --models --yes           # cached Whisper models (big!)
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import cleaner  # noqa: E402
from lib import config as cfgmod  # noqa: E402


def print_report(cfg):
    cats = cleaner.get_categories(cfg)
    print("resolve-kit disk usage")
    print("=" * 68)
    print("%-12s %7s %10s  %-34s" % ("category", "files", "size", "what"))
    total_bytes = 0
    total_files = 0
    for cat in cats:
        info = cleaner.scan_category(cat)
        total_bytes += info["bytes"]
        total_files += info["files"]
        flag = "--" + cat["key"]
        print("%-12s %7d %10s  %s" % (flag, info["files"], cleaner.human_size(info["bytes"]), cat["label"]))
    print("-" * 68)
    print("%-12s %7d %10s  suite outputs (state/ + tests/media + Rotoscope cache)" % ("TOTAL", total_files, cleaner.human_size(total_bytes)))
    models = cleaner.whisper_models()
    if models:
        mbytes = sum(m["bytes"] for m in models)
        print("\nWhisper model cache (%s) - NOT included in --all:" % cleaner.hf_hub_dir())
        for m in models:
            print("  %-44s %10s" % (m["name"], cleaner.human_size(m["bytes"])))
        print("  %-44s %10s  (clean with --models)" % ("MODELS TOTAL", cleaner.human_size(mbytes)))
    else:
        print("\nWhisper model cache: none found (%s)" % cleaner.hf_hub_dir())


def main():
    cats_def = list(cleaner.STATE_CATEGORY_DEFS) + [cleaner.ROTO_CATEGORY]
    ap = argparse.ArgumentParser(
        description="resolve-kit disk cleaner - report or delete generated files",
        epilog="With no category flag it only prints the disk-usage report.",
    )
    ap.add_argument("--all", action="store_true", help="select all suite outputs (state/ + tests/media + Rotoscope cache), NOT Whisper models")
    ap.add_argument("--state", action="store_true", help="select every state/ output category")
    ap.add_argument("--tests", action="store_true", help="select tests/media (generated test clips + outputs)")
    ap.add_argument("--models", action="store_true", help="select cached Whisper models (re-downloaded next time)")
    for key, label, hint in cats_def:
        ap.add_argument("--" + key, action="store_true", help="%s - %s" % (label, hint))
    ap.add_argument("--older-than", type=float, metavar="DAYS", default=None,
                    help="only delete files older than DAYS days")
    ap.add_argument("--dry-run", "-n", action="store_true", help="show what would be deleted, delete nothing")
    ap.add_argument("--yes", "-y", action="store_true", help="do not ask for confirmation")
    args = ap.parse_args()

    cfg = cfgmod.load_config()
    cats = cleaner.get_categories(cfg)
    by_key = {c["key"]: c for c in cats}

    selected = []
    for key, _label, _hint in cats_def:
        if getattr(args, key):
            selected.append(key)
    if args.all:
        selected.extend(c["key"] for c in cats)
    if args.state:
        selected.extend(c["key"] for c in cats if c["group"] == "state")
    if args.tests:
        selected.append("tests")
    if args.models:
        selected.append("__models__")
    selected = list(dict.fromkeys(selected))

    if not selected:
        print_report(cfg)
        print("\nAdd flags to delete, e.g.  python cli\\clean.py --tmp --yes   or   --all   or   --models")
        print("Use --dry-run to preview, --older-than N to keep recent files.")
        return 0

    # Build the deletion plan.
    plan = []          # list of (cat, [files], bytes)
    model_plan = []
    for key in selected:
        if key == "__models__":
            model_plan = cleaner.select_models(args.older_than)
            continue
        cat = by_key[key]
        if args.older_than is not None:
            files = [Path(p) for p in cleaner.list_delete_files(cat, args.older_than)]
        else:
            files = [Path(p) for p in cleaner.list_delete_files(cat)]
        if files:
            size = 0
            for p in files:
                try:
                    size += p.stat().st_size
                except OSError:
                    pass
            plan.append((cat, files, size))

    total_files = sum(len(f) for _c, f, _s in plan) + sum(m["files"] for m in model_plan)
    total_bytes = sum(s for _c, _f, s in plan) + sum(m["bytes"] for m in model_plan)

    if total_files == 0:
        print("Nothing to clean for the selected categories%s."
              % ((" older than %g day(s)" % args.older_than) if args.older_than is not None else ""))
        return 0

    print("resolve-kit cleaner")
    print("=" * 68)
    for cat, files, size in plan:
        print("  %-10s %5d file(s) %10s  %s" % (cat["key"], len(files), cleaner.human_size(size), cat["label"]))
    for m in model_plan:
        print("  %-10s %5d file(s) %10s  cached Whisper model %s" % ("models", m["files"], cleaner.human_size(m["bytes"]), m["name"]))
    print("-" * 68)
    print("Total: %d file(s), %s" % (total_files, cleaner.human_size(total_bytes)))
    if args.older_than is not None:
        print("Filter: only files older than %g day(s)" % args.older_than)
    if model_plan:
        print("Note: deleting a Whisper model means it will be downloaded again on next use.")

    if args.dry_run:
        print("\nDry run - nothing deleted.")
        return 0
    if not args.yes:
        try:
            ans = input("\nDelete these files? [y/N] ").strip().lower()
        except EOFError:
            ans = ""
        if ans not in ("y", "yes"):
            print("Cancelled - nothing deleted.")
            return 0

    removed_files = 0
    freed_bytes = 0
    errors = []
    for cat, files, _size in plan:
        res = cleaner.delete_files(files, cat)
        removed_files += res["files"]
        freed_bytes += res["bytes"]
        errors.extend(res["errors"])
    for m in model_plan:
        res = cleaner.delete_model(m["dir"])
        if res["ok"]:
            removed_files += m["files"]
            freed_bytes += res["bytes"]
        errors.extend(res["errors"])

    print("\nDeleted %d file(s), freed %s." % (removed_files, cleaner.human_size(freed_bytes)))
    for err in errors:
        print("  [warn] %s" % err)
    if errors:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
