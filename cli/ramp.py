"""resolve-kit Edit Machine - bake a speed-ramped clip offline (ffmpeg setpts).

Writes the baked MP4 (audio kept and retimed to the ramp when the source has
sound; `--no-audio` forces a video-only file) + plan JSON + CMX3600 EDL under
state/ramps and updates state/ramps/latest.json so `kit_13_speed_ramp.py` can
read it in Resolve.  `--snap-anchors` moves interior keyframes onto nearby
beat / cut anchors before baking or saving the plan.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import ramps  # noqa: E402


def _parse_keys(raw):
    if not raw:
        return None
    text = str(raw).strip()
    if text.startswith("@"):
        p = Path(text[1:])
        text = p.read_text(encoding="utf-8-sig")
    elif text.lower().endswith(".json") and Path(text).is_file():
        text = Path(text).read_text(encoding="utf-8-sig")
    data = json.loads(text)
    if isinstance(data, dict):
        data = data.get("keys")
    return data


def main(argv=None):
    ap = argparse.ArgumentParser(description="Bake a speed-ramped clip (Edit Machine)")
    ap.add_argument("--video", required=True, help="Source video clip")
    ap.add_argument("--preset", default=ramps.DEFAULT_PRESET, help="Ramp preset id")
    ap.add_argument("--kf", type=int, default=3, help="Keyframe count (3, 4 or 5)")
    ap.add_argument("--duration", type=float, default=0.0, help="Source seconds to use (0 = whole clip)")
    ap.add_argument("--fps", type=float, default=0.0, help="Output fps (0 = source fps)")
    ap.add_argument("--smooth", action="store_true", help="Optical-flow interpolation (minterpolate)")
    ap.add_argument("--keys", default="", help="Custom keyframes as JSON (or @file.json)")
    ap.add_argument("--ease", default="", choices=["", "smooth", "linear"], help="Interpolation between keys")
    ap.add_argument("--ratio", default="16:9", choices=["16:9", "9:16"],
                    help="Canvas: 16:9 long-form (source size) or 9:16 reels (centre-cropped 720x1280 / 1080x1920)")
    ap.add_argument("--no-audio", action="store_true",
                    help="Force a video-only bake (default keeps + retimes source audio when present)")
    ap.add_argument("--snap-anchors", action="store_true",
                    help="Snap interior keyframes to nearby beat/cut anchors before baking or saving the plan")
    ap.add_argument("--snap-mode", default="all", choices=list(ramps.ANCHOR_MODES),
                    help="Anchors used by --snap-anchors: all, beats or cuts")
    ap.add_argument("--snap-tol", type=float, default=ramps.SNAP_TOL,
                    help="Snap tolerance in output seconds (default %.2f)" % ramps.SNAP_TOL)
    ap.add_argument("--crf", type=int, default=20, help="x264 CRF (lower = better quality)")
    ap.add_argument("--title", default="", help="Title for the EDL")
    ap.add_argument("--save-plan", action="store_true", help="Only write the plan JSON + EDL for Resolve (no bake)")
    args = ap.parse_args(argv)

    try:
        keys = _parse_keys(args.keys)
    except Exception as exc:
        print("[kit] Could not read --keys: %s" % exc)
        return 2
    ease = args.ease or None
    title = args.title or None
    ratio = ramps.norm_ratio(args.ratio)
    include_audio = not args.no_audio

    if args.snap_anchors:
        try:
            cur_keys = ramps.keys_for(args.preset, args.kf, keys)
            anc = ramps.anchors_for(args.video, duration=args.duration, fps=args.fps,
                                    include_beats=(args.snap_mode in ("all", "beats")),
                                    include_cuts=(args.snap_mode in ("all", "cuts")))
            grid = anc["beats"] if args.snap_mode == "beats" else (
                anc["cuts"] if args.snap_mode == "cuts" else anc["anchors"])
            ez = ease or (ramps.PRESET_BY_ID.get(args.preset) or {}).get("ease", "smooth")
            snap = ramps.snap_keys_to_anchors(cur_keys, grid, anc["duration"], ease=ez,
                                              tol=max(0.01, float(args.snap_tol or ramps.SNAP_TOL)))
            print("[kit] Anchors: %d beat(s) + %d cut(s) -> %d keyframe(s) snapped within %.2fs" % (
                len(anc["beats"]), len(anc["cuts"]), snap["snapped"], snap["tol"]))
            for ln in anc.get("notes") or []:
                print("[kit] %s" % ln)
            if snap["snapped"]:
                keys = snap["keys"]
        except FileNotFoundError as exc:
            print("[kit] %s" % exc)
            return 2
        except Exception as exc:
            print("[kit] Anchor snapping skipped: %s" % exc)

    try:
        if args.save_plan:
            out = ramps.save_plan(
                args.video, args.preset, args.kf, args.duration, args.fps, args.smooth,
                keys=keys, ease=ease, ratio=ratio, include_audio=include_audio, title=title,
            )
            plan = out["plan"]
            print("[kit] Speed ramp plan '%s' · %d KF · %s · %.2fs -> %.2fs (avg %.2fx) · %s" % (
                plan["preset"]["name"], plan["kf"], plan.get("ratio", ratio), plan["duration"],
                plan["out_duration"], plan["avg_speed"],
                "audio kept when baked" if plan.get("audio_kept") else "video-only"))
            print("[kit] Plan written: %s" % out["files"]["json_path"])
            print("[kit] EDL written:  %s" % out["files"]["edl_path"])
            print("[kit] In Resolve run Workspace > Scripts > kit_13 Speed ramp.")
            return 0
        out = ramps.bake_ramp(
            args.video, args.preset, args.kf, args.duration, args.fps, args.smooth,
            keys=keys, ease=ease, ratio=ratio, include_audio=include_audio, title=title,
            progress=lambda s: print(s, flush=True),
            crf=max(10, min(35, int(args.crf or 20))),
        )
        plan = out["plan"]
        res = plan.get("result") or {}
        print("[kit] Done · %s · %.2fs -> %.2fs at %.2f fps · avg %.2fx" % (
            plan["files"]["mp4"], plan["duration"], plan["out_duration"], plan["fps"], plan["avg_speed"]))
        if res:
            print("[kit] Verified output: %sx%s · %.2fs · %.2f fps · %s" % (
                res.get("width"), res.get("height"), res.get("duration") or 0, res.get("fps") or 0,
                "with audio" if res.get("has_audio") else "video-only"))
        print("[kit] JSON: %s" % out["json"])
        print("[kit] EDL:  %s" % out["edl"])
        return 0
    except FileNotFoundError as exc:
        print("[kit] %s" % exc)
        return 2
    except Exception as exc:
        print("[kit] Speed ramp failed: %s" % exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
