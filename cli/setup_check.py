"""Environment check for resolve-kit.

Run:  python cli/setup_check.py
"""

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import config as cfgmod  # noqa: E402


def check(label, ok, detail="", todo=False):
    mark = "OK  " if ok else ("TODO" if todo else "FAIL")
    print("  [%s] %-28s %s" % (mark, label, detail))


def main():
    print("ResolveKit setup check")
    print("=" * 60)
    cfg = cfgmod.load_config()
    paths = None
    paths_error = ""
    try:
        paths = cfgmod.resolve_paths(cfg)
    except RuntimeError as exc:
        paths_error = str(exc)

    print("\nBasics:")
    check("Python 3.11+", sys.version_info[:2] >= (3, 10), sys.version.split()[0])
    check("Video engine (ffmpeg)", shutil.which("ffmpeg") is not None,
          shutil.which("ffmpeg") or "missing - run Setup.cmd again to install it")
    check("ffprobe", shutil.which("ffprobe") is not None, shutil.which("ffprobe") or "missing")
    check("suite root", cfgmod.SUITE_ROOT.exists(), str(cfgmod.SUITE_ROOT))
    check("config.json", cfgmod.CONFIG_PATH.exists(),
          str(cfgmod.CONFIG_PATH) if cfgmod.CONFIG_PATH.exists() else "not created yet - run Setup.cmd")

    print("\nPython packages:")
    try:
        import faster_whisper  # noqa: F401
        check("faster-whisper", True, "")
    except Exception as exc:
        check("faster-whisper", False, str(exc))
    try:
        import ctranslate2
        n = ctranslate2.get_cuda_device_count()
        check("ctranslate2 CUDA", n > 0, "%d device(s)" % n)
    except Exception as exc:
        check("ctranslate2 CUDA", False, str(exc))
    for mod in ("cv2", "librosa", "PIL"):
        try:
            __import__(mod)
            check(mod, True, "")
        except Exception as exc:
            check(mod, False, "optional: %s" % exc)

    print("\nRotoscope engine (SAM 2.1):")
    try:
        from lib import roto
        rinfo = roto.engine_info(cfg)
        rmodels = rinfo.get("models") or []
        rck = [m for m in rmodels if m.get("downloaded")]
        check("PyTorch", bool(rinfo.get("torch_installed")), "installed" if rinfo.get("torch_installed") else "missing (CUDA build recommended)")
        check("SAM 2.1 package", bool(rinfo.get("sam2_installed")), "installed" if rinfo.get("sam2_installed") else "missing")
        check("SAM 2.1 checkpoints", bool(rck), "%d of %d downloaded (%s)" % (len(rck), len(rmodels), rinfo.get("models_dir") or ""))
        rgpu = rinfo.get("gpu") or {}
        gname = str(rgpu.get("name") or "")
        gfree = float(rgpu.get("vram_free_mb") or 0) / 1024.0
        check("GPU", bool(gname), ("%s - %.1f GB free VRAM" % (gname, gfree)) if gname else "not detected")
        if rinfo.get("ready"):
            check("Rotoscope engine", True, "ready - default %s - projects %s - cache %s" % (
                rinfo.get("default_model"), rinfo.get("projects_human") or "0 B", rinfo.get("cache_human") or "0 B"))
        else:
            check("Rotoscope engine", False, "missing: " + ", ".join(rinfo.get("missing") or ["unknown"]))
            print("         Install once: pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128")
            print("         pip install git+https://github.com/facebookresearch/sam2.git")
            print("         Then put a SAM 2.1 checkpoint in %s" % (rinfo.get("models_dir") or ""))
    except Exception as exc:
        check("Rotoscope engine", False, str(exc))

    print("\nDaVinci Resolve:")
    if paths is None:
        check("Resolve folder", False,
              "not set yet - open Setup & Help in Studio and press 'Find Resolve on this PC'", todo=True)
        if paths_error:
            print("         (%s)" % paths_error)
        print("         Everything else still works without it; Studio tools run on their own.")
    else:
        check("install dir", paths["install_dir"].exists(), str(paths["install_dir"]))
        check("fusionscript.dll", paths["script_dll"].exists(), str(paths["script_dll"]))
        check("script modules dir", paths["modules_dir"].exists(), str(paths["modules_dir"]))
        try:
            from lib import resolve_api
            resolve_api.ensure_script_env(cfg)
            import DaVinciResolveScript  # noqa: F401
            check("DaVinciResolveScript", True, "module imports")
            res = resolve_api.connect(cfg=cfg)
            if res is not None:
                check("Resolve scripting API", True, "connected to running Resolve")
            elif resolve_api.resolve_process_running():
                print("  [INFO] %-28s Resolve is running but refused the external API call." % "Resolve scripting API")
                print("         External CLI scripting is Studio-only. Inside Resolve free, run the")
                print("         kit_* scripts from Workspace > Scripts, or use the standalone CLI tools.")
            else:
                print("  [INFO] %-28s Resolve is not running (CLI tools work standalone)." % "Resolve scripting API")
        except Exception as exc:
            check("DaVinciResolveScript", False, str(exc))

    print("\nNote: the Whisper model '%s' downloads on first real use (~3 GB)."
          % cfg.get("whisper", {}).get("model"))
    print("Done.")


if __name__ == "__main__":
    main()
