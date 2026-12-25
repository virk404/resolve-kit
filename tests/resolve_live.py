"""Live Resolve API smoke test: launch Resolve, exercise the API, clean up.

Run:  python tests/resolve_live.py
"""

import json
import subprocess
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

MEDIA = HERE / "media"
PROJECT_NAME = "resolve_kit_smoke"

from lib import config as cfgmod  # noqa: E402
from lib import audio, deliver, formats, resolve_api, silence  # noqa: E402

RESULTS = []


def step(name, fn):
    try:
        detail = fn() or ""
        RESULTS.append((name, "PASS", str(detail)))
        print("[PASS] %-36s %s" % (name, detail))
        return True
    except Exception as exc:
        RESULTS.append((name, "FAIL", str(exc)))
        print("[FAIL] %-36s %s" % (name, exc))
        traceback.print_exc(limit=2)
        return False


def main():
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass
    cfg = cfgmod.load_config()
    paths = cfgmod.resolve_paths(cfg)

    print("[live] connecting to Resolve...")
    res = resolve_api.connect(cfg=cfg)
    launched = False
    if res is None and resolve_api.resolve_process_running():
        print("[live] BLOCKED: Resolve.exe is running, but scriptapp('Resolve') returned None.")
        print("[live] External scripting from a terminal is a Studio feature; Resolve free refuses it.")
        print("[live] On free Resolve use the standalone CLI tools (import EDL/SRT via Resolve's UI) or")
        print("[live] run the kit_* scripts from inside Resolve via Workspace > Scripts.")
        print("\nRESULT: 0 passed, 0 failed - live API test BLOCKED by Resolve edition (free).")
        return 2
    if res is None:
        exe = paths["install_dir"] / "Resolve.exe"
        if not exe.exists():
            print("[live] Resolve.exe not found at %s" % exe)
            return 1
        print("[live] launching %s ..." % exe)
        subprocess.Popen([str(exe)])
        launched = True
        res = resolve_api.wait_for_resolve(240, cfg)
    if res is None:
        print("[live] FAIL: could not connect to the scripting API")
        return 1
    print("[live] connected: %s" % (res.GetProductName() if hasattr(res, "GetProductName") else "Resolve"))

    pm = res.GetProjectManager()
    project = None
    timeline = None

    def make_project():
        nonlocal project
        try:
            pm.DeleteProject(PROJECT_NAME)
        except Exception:
            pass
        project = pm.CreateProject(PROJECT_NAME)
        time.sleep(3)
        if project is None:
            project = pm.GetCurrentProject()
        assert project is not None, "CreateProject returned None"
        return project.GetName()

    step("create project", make_project)

    sample = MEDIA / "sample_main.mp4"
    if not sample.exists():
        print("[live] sample missing - run tests/make_sample.py first")
        return 1

    items = []

    def import_media():
        nonlocal items
        items = resolve_api.import_media(project, [sample])
        assert items, "ImportMedia returned nothing"
        return "imported %d item(s)" % len(items)

    step("import media", import_media)

    def make_timeline():
        nonlocal timeline
        timeline = resolve_api.create_timeline_from_clip(project, "smoke_tl", items[0])
        assert timeline is not None, "CreateTimelineFromClips failed"
        return timeline.GetName()

    step("create timeline", make_timeline)

    def export_map():
        out = cfgmod.state_subdir(cfg, "maps") / "smoke_tl_v1_map.json"
        payload = resolve_api.export_v1_map(timeline, project, out)
        assert payload["clip_count"] >= 1, "map has no clips"
        return "%d clip(s), %.1fs" % (payload["clip_count"], payload["total_duration_sec"])

    step("export V1 map", export_map)

    def markers():
        added = resolve_api.add_markers(timeline, project, [1.0, 2.0, 3.0],
                                        color="Yellow", name_prefix="SMOKE")
        assert added == 3, "expected 3 markers, got %d" % added
        removed = resolve_api.clear_markers(timeline)
        assert removed >= 3, "expected to clear >=3 markers, got %d" % removed
        return "add+clear ok"

    step("markers add/clear", markers)

    def srt_place():
        cues = [{"start": 0.5, "end": 2.0, "text": "smoke test caption one"},
                {"start": 2.5, "end": 4.0, "text": "smoke test caption two"}]
        srt = formats.write_srt(cues, MEDIA / "out" / "smoke.srt")
        n = resolve_api.place_srt_on_st1(project, timeline, srt)
        assert n >= 1, "no subtitle items placed"
        return "%d subtitle item(s) on ST1" % n

    step("place SRT on ST1", srt_place)

    def edl_import():
        ac = silence.autocut(sample, cfg, out_edl=MEDIA / "out" / "smoke_autocut.edl")
        before = int(project.GetTimelineCount() or 0)
        tl = resolve_api.import_edl_as_timeline(project, ac["edl"])
        after = int(project.GetTimelineCount() or 0)
        assert tl is not None, "ImportTimelineFromFile returned None"
        assert after > before, "timeline count did not increase (%d -> %d)" % (before, after)
        clips = tl.GetItemListInTrack("video", 1) or []
        assert len(clips) >= 2, "expected >=2 cut clips, got %d" % len(clips)
        return "%d clip(s) in imported timeline" % len(clips)

    step("import autocut EDL", edl_import)

    def snapshot():
        info = deliver.version_snapshot(timeline, project, cfg, note="live smoke")
        assert info["version"] >= 1
        return "v%02d -> %s" % (info["version"], Path(info["dir"]).name)

    step("version snapshot", snapshot)

    def render_job():
        outdir = cfgmod.state_subdir(cfg, "renders") / "smoke"
        outdir.mkdir(parents=True, exist_ok=True)
        job = deliver.resolve_render(project, timeline, "review", outdir)
        if job is None:
            raise RuntimeError("AddRenderJob not supported on this build")
        time.sleep(2)
        files = list(outdir.glob("*.mp4"))
        return "job %s queued (%d file(s) so far)" % (str(job)[:12], len(files))

    step("render job (review preset)", render_job)

    # ---- cleanup ----
    def cleanup():
        resolve_api.save_project(project)
        closed = resolve_api.close_project(project, cfg)
        deleted = resolve_api.delete_project(PROJECT_NAME, cfg)
        return "closed=%s deleted=%s" % (closed, deleted)

    step("cleanup project", cleanup)

    if launched:
        try:
            if hasattr(res, "Quit") and res.Quit():
                print("[live] Resolve closed.")
        except Exception:
            pass

    print("\nRESULT: %d passed, %d failed"
          % (sum(1 for r in RESULTS if r[1] == "PASS"),
             sum(1 for r in RESULTS if r[1] == "FAIL")))
    for name, status, detail in RESULTS:
        print("  %-5s %-36s %s" % (status, name, detail))
    return 1 if any(r[1] == "FAIL" for r in RESULTS) else 0


if __name__ == "__main__":
    raise SystemExit(main())
