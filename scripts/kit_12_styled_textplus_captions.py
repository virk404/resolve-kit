"""resolve-kit: styled, native Text+ caption titles on the current timeline (editable in Resolve)."""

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

from lib import config, resolve_api, textplus  # noqa: E402


def _arg(name, default=None):
    args = list(sys.argv or [])
    for i, a in enumerate(args):
        if a == name and i + 1 < len(args):
            return args[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return default


def _has_flag(name):
    return any(str(a) == name for a in (sys.argv or []))


def _timeline_size(timeline, project):
    for getter in (timeline.GetSetting, project.GetSetting):
        w = h = None
        try:
            w = float(getter("timelineResolutionWidth"))
        except Exception:
            w = None
        try:
            h = float(getter("timelineResolutionHeight"))
        except Exception:
            h = None
        if w and h and w > 0 and h > 0:
            return w, h
    return 1920.0, 1080.0


def _max_clips(cfg):
    raw = _arg("--max")
    if raw is None:
        raw = (cfg.get("captions") or {}).get("textplus_max_clips")
    try:
        return max(1, int(raw)) if raw not in (None, "") else textplus.DEFAULT_MAX_CLIPS
    except (TypeError, ValueError):
        return textplus.DEFAULT_MAX_CLIPS


def main():
    cfg = config.load_config()
    res, project, timeline = resolve_api.get_context(globals(), cfg)
    if timeline is None:
        return
    run = textplus.latest_run(cfg, style=_arg("--style"))
    if not run["cues"]:
        print("[kit] No captions found yet - run a captions tool (or generate captions in Style Studio) first.")
        return
    fps = resolve_api.timeline_fps(timeline, project)
    tl_start = int(timeline.GetStartFrame() or 0)
    width, height = _timeline_size(timeline, project)
    try:
        offset = float(_arg("--offset") or 0.0)
    except (TypeError, ValueError):
        offset = 0.0
    spec = textplus.make_spec(run["style"], run["opts"], width=width, height=height,
                              animate=not _has_flag("--static"))
    plan = textplus.plan_clips(run["cues"], spec, fps, timeline_start_frame=tl_start,
                               offset_sec=offset, max_clips=_max_clips(cfg))
    plan["warnings"] = list(run.get("warnings") or []) + list(plan.get("warnings") or [])
    if not plan["clips"]:
        print("[kit] The transcript has no cues that fit Text+ titles.")
        return
    print("[kit] Placing %d Text+ caption(s) in style '%s' at %.3f fps..." % (
        len(plan["clips"]), spec["style_name"], fps))
    result = textplus.place_clips(res, project, timeline, plan, fps)
    for line in textplus.describe_result(result, plan):
        print("[kit] %s" % line)


try:
    main()
except Exception as exc:  # never crash the Resolve console
    print("[kit] Styled Text+ captions stopped: %s" % exc)
