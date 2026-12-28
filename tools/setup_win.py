"""One-time Windows setup helper called by Setup.cmd.

What it does, in plain words:
  1. Installs the Python packages ResolveKit needs (nothing leaves this PC).
  2. Creates config.json from config.example.json if it is missing.
  3. Looks for DaVinci Resolve in the usual install folders and remembers where it is.
  4. Copies the ResolveKit menu scripts into DaVinci Resolve.
  5. Prints a short, plain readiness check.

Run it directly with:  python tools\\setup_win.py
Options: --no-pip (skip package install), --no-scripts (skip menu script copy), --check (status only)
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PACKAGES = [
    ("faster_whisper", "Subtitles (faster-whisper)", True),
    ("cv2", "Video previews (opencv-python)", True),
    ("librosa", "Audio & beat tools (librosa)", True),
    ("PIL", "Image tools (pillow)", True),
    ("numpy", "Numbers & previews (numpy)", True),
    ("soundfile", "Audio read/write (soundfile)", False),
]

RESOLVE_SUBPATH = Path("Blackmagic Design") / "DaVinci Resolve"
SCRIPTS_DIR = Path(os.environ.get("APPDATA", "")) / "Blackmagic Design" / "DaVinci Resolve" / "Support" / "Fusion" / "Scripts" / "Edit"


def say(msg: str = "") -> None:
    print(msg, flush=True)


def step(n: int, msg: str) -> None:
    say("")
    say("[%d/5] %s" % (n, msg))


def ok(msg: str) -> None:
    say("   OK    " + msg)


def warn(msg: str) -> None:
    say("   NOTE  " + msg)


def bad(msg: str) -> None:
    say("   TO DO " + msg)


def _winget_ffmpeg() -> str:
    """ffmpeg installed by winget may not be on this window's PATH yet."""
    links = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe"
    return str(links) if links.is_file() else ""


def find_ffmpeg() -> str:
    return shutil.which("ffmpeg") or _winget_ffmpeg()


def resolve_candidates():
    cands = []
    env = os.environ.get("RESOLVE_INSTALL_DIR")
    if env:
        cands.append(Path(env))
    for var in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(var)
        if base:
            cands.append(Path(base) / RESOLVE_SUBPATH)
            cands.append(Path(base) / RESOLVE_SUBPATH / "Resolve")
    for letter in "CDEFGH":
        drive = Path(letter + ":\\")
        try:
            if drive.exists():
                cands.append(drive / "Program Files" / RESOLVE_SUBPATH)
        except OSError:
            pass
    return cands


def valid_resolve_dir(p) -> bool:
    try:
        p = Path(p)
        return p.is_dir() and ((p / "Resolve.exe").is_file() or (p / "fusionscript.dll").is_file())
    except OSError:
        return False


def detect_resolve() -> str:
    for cand in resolve_candidates():
        if valid_resolve_dir(cand):
            return str(cand)
    return ""


def load_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def step_pip() -> None:
    req = ROOT / "requirements.txt"
    if not req.is_file():
        warn("requirements.txt was not found next to the suite folder; skipping packages.")
        return
    say("   Installing the Python packages ResolveKit needs. This can take a few minutes the first time.")
    base = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-r", str(req)]
    r = subprocess.run(base, cwd=str(ROOT))
    if r.returncode != 0:
        say("   First attempt failed - trying a per-user install instead...")
        r = subprocess.run(base + ["--user"], cwd=str(ROOT))
    if r.returncode == 0:
        ok("Python packages are installed.")
    else:
        bad("Some Python packages could not be installed. Check your internet connection, then run Setup.cmd again.")


def step_config() -> dict:
    cfg_path = ROOT / "config.json"
    example = ROOT / "config.example.json"
    if not cfg_path.is_file() and example.is_file():
        cfg_path.write_text(example.read_text(encoding="utf-8-sig"), encoding="utf-8")
        ok("Created config.json from the example.")
    cfg = load_json(cfg_path) if cfg_path.is_file() else {}
    if not isinstance(cfg, dict):
        cfg = {}
    resolve_cfg = cfg.get("resolve")
    if not isinstance(resolve_cfg, dict):
        resolve_cfg = {}
    changed = False
    if not str(resolve_cfg.get("python_exe") or "").strip():
        resolve_cfg["python_exe"] = sys.executable
        changed = True
    say("   Looking for DaVinci Resolve on this PC...")
    found = detect_resolve()
    if found and not valid_resolve_dir(resolve_cfg.get("install_dir") or ""):
        resolve_cfg["install_dir"] = found
        changed = True
    cfg["resolve"] = resolve_cfg
    if changed:
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        ok("Saved your settings in config.json.")
    if found or valid_resolve_dir(resolve_cfg.get("install_dir") or ""):
        ok("Found DaVinci Resolve: %s" % (found or resolve_cfg.get("install_dir")))
    else:
        warn("DaVinci Resolve was not found yet. Open the studio later and press 'Find Resolve on this PC' in Setup & Help.")
    return cfg


def step_scripts() -> None:
    ps = shutil.which("powershell") or shutil.which("pwsh")
    script = ROOT / "install.ps1"
    if not script.is_file() or not ps:
        warn("The menu script installer (install.ps1) was not found; skipping.")
        return
    r = subprocess.run([ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)], cwd=str(ROOT))
    if r.returncode == 0:
        ok("ResolveKit menu scripts are installed in DaVinci Resolve.")
    else:
        warn("The menu scripts could not be copied. You can retry later from Setup & Help inside the studio.")


def health(check_ffmpeg: bool = True) -> bool:
    say("")
    say("Readiness check")
    say("---------------")
    core_ok = True
    say("   OK    Python %s" % sys.version.split()[0])
    ff = find_ffmpeg()
    if ff:
        ok("Video engine (ffmpeg): %s" % ff)
    else:
        bad("Video engine (ffmpeg) is missing. Run Setup.cmd again and answer yes to install it.")
        core_ok = False if check_ffmpeg else core_ok
    missing = []
    for mod, label, required in PACKAGES:
        try:
            present = importlib.util.find_spec(mod) is not None
        except Exception:
            present = False
        if present:
            ok(label)
        elif required:
            bad("%s is not installed yet." % label)
            missing.append(mod)
        else:
            warn("%s is optional and not installed." % label)
    if missing:
        core_ok = False
    cfg_path = ROOT / "config.json"
    if cfg_path.is_file():
        ok("Settings file (config.json)")
    else:
        bad("config.json is missing - run Setup.cmd again.")
        core_ok = False
    cfg = load_json(cfg_path)
    install_dir = str((cfg.get("resolve") or {}).get("install_dir") or "")
    if valid_resolve_dir(install_dir):
        ok("DaVinci Resolve found")
    else:
        warn("DaVinci Resolve folder not set yet - you can do this later from Setup & Help in the studio.")
    scripts = sorted((ROOT / "scripts").glob("kit_*.py"))
    installed = 0
    if SCRIPTS_DIR.is_dir():
        installed = sum(1 for s in scripts if (SCRIPTS_DIR / s.name).is_file())
    if scripts and installed >= len(scripts):
        ok("Resolve menu scripts: all %d installed" % installed)
    elif installed:
        warn("Resolve menu scripts: %d of %d installed - open Setup & Help in the studio to finish." % (installed, len(scripts)))
    else:
        warn("Resolve menu scripts are not installed yet - open Setup & Help in the studio and press Install menu scripts.")
    say("")
    if core_ok:
        say("Everything essential is ready. The speech model for subtitles downloads once (about 3 GB)")
        say("from Home > Download speech model now, or automatically the first time you use Captions.")
    else:
        say("A few essentials still need attention - see the TO DO lines above, then run Setup.cmd again.")
    return core_ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ResolveKit one-time Windows setup")
    ap.add_argument("--no-pip", action="store_true", help="skip installing Python packages")
    ap.add_argument("--no-scripts", action="store_true", help="skip copying the Resolve menu scripts")
    ap.add_argument("--check", action="store_true", help="only print the readiness check")
    args = ap.parse_args(argv)

    say("ResolveKit setup helper")
    if args.check:
        return 0 if health() else 1

    step(1, "Installing Python packages")
    if args.no_pip:
        warn("Skipped (--no-pip).")
    else:
        step_pip()

    step(2, "Checking your settings and DaVinci Resolve")
    step_config()

    step(3, "Copying the ResolveKit menu scripts into DaVinci Resolve")
    if args.no_scripts:
        warn("Skipped (--no-scripts).")
    else:
        step_scripts()

    step(4, "Checking the video engine")
    if find_ffmpeg():
        ok("ffmpeg is ready.")
    else:
        bad("ffmpeg is still missing. Run Setup.cmd again and answer yes when it offers to install it.")

    step(5, "Final readiness check")
    return 0 if health() else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        say("")
        say("Setup cancelled.")
        sys.exit(130)
