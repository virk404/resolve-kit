"""Wizard: one folder in -> organized, captioned, cut, variant, QC'd deliverables.

Stages (any combination, order fixed):
  ingest    - contact sheets + proxies (+ Resolve bins/import if Resolve is open)
  captions  - transcribe each video + SRT/ASS
  autocut   - silence keep-list EDL per video
  variants  - 9:16 vertical render per video (face-tracked crop)
  qc        - loudness/black/freeze/captions audit per video
  render    - loudness-normalized youtube-preset render per video

Everything degrades gracefully when Resolve is closed (Resolve parts skipped).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional

from . import config as cfgmod
from . import audio as audio_mod, prep, silence, transcribe, reframe, qc as qc_mod, deliver

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".m4v", ".webm", ".avi"}

ALL_STAGES = ["ingest", "captions", "autocut", "variants", "qc", "render"]


def _videos_in(folder: Path) -> List[Path]:
    return sorted(p for p in folder.iterdir()
                  if p.is_file() and p.suffix.lower() in VIDEO_EXTS and not p.stem.endswith("_proxy"))


def run(folder, stages: Optional[List[str]] = None, cfg: Optional[Dict] = None,
        project_name: Optional[str] = None, model_override: Optional[str] = None,
        mode: str = "auto", dry_run: bool = False) -> Dict:
    cfg = cfg or cfgmod.load_config()
    stages = stages or ALL_STAGES
    for s in stages:
        if s not in ALL_STAGES:
            raise ValueError("Unknown stage '%s' (valid: %s)" % (s, ALL_STAGES))
    folder = Path(folder)
    videos = _videos_in(folder)
    if not videos:
        raise FileNotFoundError("No videos found in %s" % folder)

    # Resolve connection (optional)
    from . import resolve_api
    project = None
    res = resolve_api.connect(cfg=cfg)
    if res is not None:
        pm = res.GetProjectManager()
        project = pm.GetCurrentProject() if pm else None
        if project is None and project_name:
            project = resolve_api.create_project(project_name, cfg)
        if project is not None and "ingest" in stages:
            try:
                resolve_api.init_bins(project, cfg.get("bins", []))
            except Exception as exc:
                print("[wizard] bins skipped: %s" % exc)

    out_root = cfgmod.state_subdir(cfg, "wizard") / (project_name or folder.name)
    out_root.mkdir(parents=True, exist_ok=True)

    summary = {"folder": str(folder), "files": [str(v) for v in videos],
               "stages": stages, "dry_run": dry_run, "results": {}}
    print("[wizard] %d video(s) | stages: %s" % (len(videos), ", ".join(stages)))

    for vid in videos:
        stem = vid.stem
        r: Dict[str, object] = {}
        print("\n=== %s ===" % vid.name)

        if dry_run:
            print("  [dry-run] would run: %s" % ", ".join(stages))
            continue

        if "ingest" in stages:
            try:
                info = prep.prep_media(vid, cfg, outdir=out_root / stem, project=project)
                r["ingest"] = info
                print("  ingest: sheet+proxy ok%s" % (" (proxy attached)" if info["proxy_attached"] else ""))
            except Exception as exc:
                r["ingest"] = {"error": str(exc)}
                print("  ingest FAILED: %s" % exc)

        words = None
        wav = None
        if "captions" in stages:
            try:
                wav = out_root / stem / ("%s_16k.wav" % stem)
                audio_mod.extract_wav16k(vid, wav)
                tr = transcribe.transcribe(wav, cfg, mode=mode, model_override=model_override)
                words = tr["words"]
                caps = transcribe.generate_captions(words, cfg, stem=stem,
                                                    outdir=out_root / stem, mode=mode)
                r["captions"] = {"words": len(words), "cues": caps["cue_count"],
                                "srt": str(caps["srt"]) if caps["srt"] else None,
                                "language": tr["language"]}
                print("  captions: %d words, %d cues (%s)" % (len(words), caps["cue_count"], tr["language"]))
            except Exception as exc:
                r["captions"] = {"error": str(exc)}
                print("  captions FAILED: %s" % exc)

        if "autocut" in stages:
            try:
                ac = silence.autocut(vid, cfg,
                                     out_edl=out_root / stem / ("%s_autocut.edl" % stem))
                r["autocut"] = {"edl": ac["edl"], "kept": ac["kept_dur"],
                                "removed": ac["removed_dur"]}
                print("  autocut: keeps %.1fs (removes %.1fs) -> %s"
                      % (ac["kept_dur"], ac["removed_dur"], Path(ac["edl"]).name))
            except Exception as exc:
                r["autocut"] = {"error": str(exc)}
                print("  autocut FAILED: %s" % exc)

        if "variants" in stages:
            try:
                vert = reframe.render_vertical(
                    vid, out_root / stem / ("%s_9x16.mp4" % stem),
                    aspect=(9, 16), cfg=cfg,
                )
                r["variants"] = {"vertical": str(vert)}
                print("  variants: 9:16 -> %s" % vert.name)
            except Exception as exc:
                r["variants"] = {"error": str(exc)}
                print("  variants FAILED: %s" % exc)

        if "qc" in stages:
            try:
                srt = None
                caps = r.get("captions") or {}
                if isinstance(caps, dict) and caps.get("srt"):
                    srt = caps["srt"]
                report = qc_mod.audit(vid, srt=srt, cfg=cfg, write_report=False)
                r["qc"] = {"verdict": report["verdict"],
                           "lufs": report["loudness"].get("lufs"),
                           "black": len(report.get("black_frames") or []),
                           "freeze": len(report.get("freeze_frames") or [])}
                print("  qc: %s" % report["verdict"])
            except Exception as exc:
                r["qc"] = {"error": str(exc)}
                print("  qc FAILED: %s" % exc)

        if "render" in stages:
            try:
                final = deliver.render_preset(
                    vid, out_root / stem / ("%s_youtube.mp4" % stem),
                    preset="youtube", cfg=cfg,
                )
                r["render"] = {"final": str(final)}
                print("  render: %s" % final.name)
            except Exception as exc:
                r["render"] = {"error": str(exc)}
                print("  render FAILED: %s" % exc)

        summary["results"][stem] = r

    # cleanup temp wavs
    for vid in videos:
        w = out_root / vid.stem / ("%s_16k.wav" % vid.stem)
        if w.exists():
            w.unlink()

    import json as _json
    (out_root / "wizard_summary.json").write_text(
        _json.dumps(summary, indent=2, default=str), encoding="utf-8"
    )
    print("\n[wizard] done. Summary: %s" % (out_root / "wizard_summary.json"))
    return summary
