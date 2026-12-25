"""resolve-kit: create the standard bins under the Master bin."""

import os
import sys
from pathlib import Path


def _kit_root():
    """Find the suite root without relying on __file__ (Resolve exec's menu scripts)."""
    here_candidates = []
    try:
        here_candidates.append(Path(__file__).resolve().parent)
    except NameError:
        pass
    try:
        if sys.argv and sys.argv[0] and sys.argv[0] not in ("-c", "-"):
            here_candidates.append(Path(sys.argv[0]).resolve().parent)
    except Exception:
        pass
    appdata = os.environ.get("APPDATA")
    if appdata:
        here_candidates.append(Path(appdata) / "Blackmagic Design" / "DaVinci Resolve"
                               / "Support" / "Fusion" / "Scripts" / "Edit")
    programdata = os.environ.get("PROGRAMDATA")
    if programdata:
        here_candidates.append(Path(programdata) / "Blackmagic Design" / "DaVinci Resolve"
                               / "Fusion" / "Scripts" / "Edit")
    for here in here_candidates:
        marker = here / "_resolve_kit_root.txt"
        if marker.exists():
            try:
                root = Path(marker.read_text(encoding="utf-8-sig").strip())
                if (root / "lib" / "resolve_api.py").exists():
                    return root
            except Exception:
                pass
        if (here.parent / "lib" / "resolve_api.py").exists():
            return here.parent
    cwd = Path.cwd()
    if (cwd / "lib" / "resolve_api.py").exists():
        return cwd
    raise SystemExit("resolve-kit root not found - run install.ps1")


sys.path.insert(0, str(_kit_root()))

from lib import config, resolve_api  # noqa: E402


def main():
    cfg = config.load_config()
    res, project, timeline = resolve_api.get_context(globals(), cfg)
    if project is None:
        return
    info = resolve_api.init_bins(project, cfg.get("bins", []))
    print("[kit] Bins: created %d, skipped %d -> %s"
          % (info["created"], info["skipped"], ", ".join(info["names_created"]) or "none"))


main()
