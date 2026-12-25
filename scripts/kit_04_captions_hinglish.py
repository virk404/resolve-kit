"""resolve-kit: Hinglish captions for the current timeline (local Whisper, new console)."""

import re
import os
import sys
from pathlib import Path

MODE = "hinglish"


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

from lib import config, resolve_api, proc  # noqa: E402


def main():
    cfg = config.load_config()
    res, project, timeline = resolve_api.get_context(globals(), cfg)
    if timeline is None:
        return
    name = re.sub(r'[<>:"/\\|?*]+', "_", timeline.GetName() or "timeline")
    out = config.state_subdir(cfg, "maps") / ("%s_v1_map.json" % name)
    resolve_api.export_v1_map(timeline, project, out)

    python_exe = config.resolve_paths(cfg)["python_exe"]
    cli = config.SUITE_ROOT / "cli" / "captions.py"
    if not python_exe.exists():
        print("[kit] python.exe not found: %s" % python_exe)
        return
    proc.spawn_detached([python_exe, str(cli), "--map", str(out),
                         "--mode", MODE, "--place", "--label", name])
    print("[kit] Captions (%s) started in a new console window." % MODE)
    print("[kit] Keep this timeline open until it finishes.")
    print("[kit] When it finishes, run kit_06_import_latest_srt.py to place the SRT on ST1.")


main()
