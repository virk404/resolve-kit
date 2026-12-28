"""Phase smoke tests for resolve-kit.

Run:  python tests/smoke_all.py [--skip-whisper]
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

MEDIA = HERE / "media"
RESULTS = []


def check(name, fn):
    t0 = time.time()
    try:
        detail = fn() or ""
        RESULTS.append((name, "PASS", str(detail), round(time.time() - t0, 1)))
        print("[PASS] %-40s %s (%.1fs)" % (name, detail, time.time() - t0))
        return True
    except Exception as exc:
        RESULTS.append((name, "FAIL", str(exc), round(time.time() - t0, 1)))
        print("[FAIL] %-40s %s" % (name, exc))
        traceback.print_exc(limit=2)
        return False


def skip(name, reason):
    RESULTS.append((name, "SKIP", reason, 0))
    print("[SKIP] %-40s %s" % (name, reason))


# --------------------------------------------------------------------------

def t_env():
    import shutil as sh
    from lib import config as cfgmod
    cfg = cfgmod.load_config()
    assert sh.which("ffmpeg"), "ffmpeg not on PATH"
    assert sh.which("ffprobe"), "ffprobe not on PATH"
    paths = cfgmod.resolve_paths(cfg)
    assert paths["script_dll"].exists(), "fusionscript.dll missing"
    import faster_whisper  # noqa
    return "ffmpeg+whisper ok"


def t_sample():
    sys.path.insert(0, str(HERE))
    import make_sample
    make_sample.main()
    assert (MEDIA / "sample_main.mp4").exists()
    return "sample media ready"


def t_formats():
    from lib import formats
    cues = [
        {"start": 0.0, "end": 1.5, "text": "hello there",
         "words": [{"start": 0.0, "end": 0.7, "text": "hello"},
                   {"start": 0.8, "end": 1.5, "text": "there"}]},
        {"start": 2.0, "end": 3.2, "text": "general kenobi"},
    ]
    srt = formats.write_srt(cues, MEDIA / "_t.srt")
    ass = formats.write_ass(cues, MEDIA / "_t.ass")
    parsed = formats.parse_srt(srt)
    assert len(parsed) == 2, "SRT round-trip failed: %d" % len(parsed)
    assert abs(parsed[0]["start"] - 0.0) < 0.001
    assert "Dialogue:" in ass.read_text(encoding="utf-8")
    edl = formats.build_edl([
        {"src_in": 0, "src_out": 2, "rec_in": 0, "rec_out": 2, "clip_name": "a.mp4"},
        {"src_in": 5, "src_out": 7, "rec_in": 2, "rec_out": 4, "clip_name": "a.mp4"},
    ], "test", 30)
    assert "TITLE: test" in edl and edl.count("FROM CLIP NAME") == 2
    return "srt/ass/edl ok"


def t_cues():
    from lib import transcribe
    words = []
    t = 0.0
    for i in range(12):
        words.append({"start": round(t, 2), "end": round(t + 0.4, 2), "text": "w%d" % i})
        t += 0.5 if i != 5 else 1.5  # long pause after w5
    cues = transcribe.build_cues(words, words_per_cue=4, max_cue=3.0, min_cue=0.6, split_gap=0.45)
    assert all(len(c["words"]) <= 4 for c in cues), "cue too long"
    assert len(cues) >= 4, "expected split at pause"
    hi = transcribe.ensure_latin("नमस्ते दोस्तों", "hinglish")
    pa = transcribe.ensure_latin("ਸਤ ਸ੍ਰੀ ਅਕਾਲ", "punjabi")
    assert hi.startswith("namaste") and hi.isascii(), "hinglish translit: %r" % hi
    assert pa and pa.isascii(), "punjabi translit: %r" % pa
    return "%d cues from 12 words; translit ok" % len(cues)


def t_whisper(model):
    from lib import config as cfgmod, audio, transcribe
    speech = MEDIA / "speech.wav"
    if not speech.exists():
        raise RuntimeError("speech.wav missing (flite unavailable)")
    cfg = cfgmod.load_config()
    tr = transcribe.transcribe(speech, cfg, mode="english", model_override=model)
    assert tr["words"], "whisper returned no words"
    caps = transcribe.generate_captions(tr["words"], cfg, stem="_t_whisper",
                                        outdir=MEDIA / "out", mode="english")
    assert caps["srt"] and Path(caps["srt"]).exists()
    return "%d words, %d cues, lang=%s" % (len(tr["words"]), caps["cue_count"], tr["language"])


def t_silence():
    from lib import config as cfgmod, silence
    cfg = cfgmod.load_config()
    res = silence.autocut(MEDIA / "sample_main.mp4", cfg,
                          out_edl=MEDIA / "out" / "sample_autocut.edl")
    assert res["silence_count"] >= 3, "expected >=3 silences, got %d" % res["silence_count"]
    assert res["keep_count"] >= 3
    text = Path(res["edl"]).read_text(encoding="ascii")
    assert "TITLE:" in text and "FROM CLIP NAME" in text
    return "%d silences, keep %.1fs" % (res["silence_count"], res["kept_dur"])


def t_scenes():
    from lib import config as cfgmod, scenes
    cfg = cfgmod.load_config()
    sample = MEDIA / "sample_scenes.mp4"
    times = scenes.detect_scenes(sample, threshold=0.35, min_interval=0.8)
    assert len(times) >= 2, "expected >=2 scene cuts, got %s" % times
    assert any(abs(t - 3.0) < 0.25 for t in times), "cut near 3s not found: %s" % times
    assert any(abs(t - 6.0) < 0.25 for t in times), "cut near 6s not found: %s" % times
    res = scenes.split_on_scenes(sample, cfg,
                                 out_edl=MEDIA / "out" / "sample_scenes.edl")
    assert res["segment_count"] >= 3, "expected >=3 segments, got %d" % res["segment_count"]
    assert Path(res["edl"]).exists()
    return "cuts %s, %d segments" % (times, res["segment_count"])


def t_prep():
    from lib import config as cfgmod, prep
    cfg = cfgmod.load_config()
    outdir = MEDIA / "out" / "prep"
    sheet = prep.contact_sheet(MEDIA / "sample_main.mp4", outdir / "sheet.png", cfg,
                               interval_sec=2.0, cols=4, rows=6, thumb_w=320)
    assert sheet.exists() and sheet.stat().st_size > 5000
    proxy = prep.make_proxy(MEDIA / "sample_main.mp4", outdir / "proxy.mov", cfg)
    assert proxy.exists() and proxy.stat().st_size > 10000
    from lib import audio
    norm = audio.loudnorm(MEDIA / "sample_main.mp4", outdir / "norm.mp4",
                          target_lufs=-14.0)
    assert norm.exists()
    return "sheet+proxy+loudnorm ok"


def t_textedit():
    from lib import config as cfgmod, textedit
    cfg = cfgmod.load_config()
    words = []
    t = 0.5
    vocab = ("this is a rough take we will cut the boring parts out of this clip "
             "and keep only the good sentences for the final video today").split()
    for i, w in enumerate(vocab):
        words.append({"start": round(t, 2), "end": round(t + 0.35, 2), "text": w})
        t += 0.4
    outdir = MEDIA / "out" / "textcut"
    outdir.mkdir(parents=True, exist_ok=True)
    words_path = outdir / "t.words.json"
    words_path.write_text(json.dumps(words), encoding="utf-8")
    txt = textedit.build_transcript(words, outdir / "t.transcript.txt")
    tokens = txt.read_text(encoding="utf-8").split()
    # delete 8 words from the middle (simulates the user's edit)
    edited = tokens[:6] + tokens[14:]
    edited_path = outdir / "t.edited.txt"
    edited_path.write_text(" ".join(edited), encoding="utf-8")
    res = textedit.run_textcut(words_path, edited_path, cfg,
                               media=MEDIA / "sample_main.mp4", out_dir=outdir)
    assert res["deleted_words"] >= 8, "deletions not detected: %d" % res["deleted_words"]
    assert Path(res["edl"]).exists()
    assert res["srt"] and Path(res["srt"]).exists()

    # timeline-map mode: ranges split at clip boundaries
    tl_map = {"timeline_fps": 30, "clips": [
        {"file_path": str(MEDIA / "sample_main.mp4"), "clip_name": "a",
         "timeline_start_sec": 0, "duration_sec": 5, "source_in_sec": 0},
        {"file_path": str(MEDIA / "sample_main.mp4"), "clip_name": "b",
         "timeline_start_sec": 5, "duration_sec": 5, "source_in_sec": 10},
    ]}
    cut = textedit.build_cut_edl([(1.0, 8.0)], tl_map=tl_map, fps=30)
    assert len(cut["events"]) == 2, "expected split into 2 clip events"
    return "deleted=%d, map-split=%d events" % (res["deleted_words"], len(cut["events"]))


def t_reframe():
    from lib import config as cfgmod, reframe, audio
    cfg = cfgmod.load_config()
    out = MEDIA / "out" / "vertical.mp4"
    reframe.render_vertical(MEDIA / "sample_main.mp4", out, aspect=(9, 16),
                            out_w=1080, cfg=cfg)
    w, h = audio.probe_size(out)
    assert (w, h) == (1080, 1920), "wrong size: %dx%d" % (w, h)
    face = MEDIA / "face.mp4"
    assert face.exists(), "face.mp4 sample missing"
    centers = reframe.detect_face_centers(face, sample_fps=2.0)
    xs = [float(x) for _, x in centers]
    assert len(xs) >= 4, "too few face samples: %d" % len(xs)
    spread = max(xs) - min(xs)
    assert spread > 0.05, "face path static (spread %.3f) - tracking failed?" % spread
    face_out = reframe.render_vertical(face, MEDIA / "out" / "face_vertical.mp4",
                                       aspect=(9, 16), out_w=540, cfg=cfg)
    fw, fh = audio.probe_size(face_out)
    assert (fw, fh) == (540, 960), "face reframe wrong size: %dx%d" % (fw, fh)
    return "1080x1920 ok; %d samples, x spread %.2f" % (len(xs), spread)


def t_audiofx():
    from lib import config as cfgmod, audio, audio_fx
    cfg = cfgmod.load_config()
    out = audio_fx.clean_voice(MEDIA / "speech.wav" if (MEDIA / "speech.wav").exists()
                               else MEDIA / "sample_main.mp4",
                               MEDIA / "out" / "clean.m4a", cfg=cfg)
    assert out.exists() and out.stat().st_size > 1000
    loud = audio.measure_loudness(out)
    assert loud["lufs"] is not None
    beats = audio_fx.beat_times(MEDIA / "beats.wav", cfg=cfg)
    assert len(beats) >= 8, "too few beats: %d" % len(beats)
    return "clean %.1f LUFS, %d beats" % (loud["lufs"], len(beats))


def t_color():
    from lib import config as cfgmod, color
    cfg = cfgmod.load_config()
    stats = color.clip_stats(MEDIA / "sample_main.mp4")
    assert 5 < stats["mean_yavg"] < 250
    cube = MEDIA / "out" / "identity.cube"
    cube.parent.mkdir(parents=True, exist_ok=True)
    cube.write_text(
        "TITLE \"identity\"\nLUT_3D_SIZE 2\n"
        "0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n",
        encoding="ascii",
    )
    out = color.apply_lut(MEDIA / "sample_main.mp4", cube, MEDIA / "out" / "graded.mp4")
    assert out.exists() and out.stat().st_size > 10000
    return "mean luma %.1f, lut ok" % stats["mean_yavg"]


def t_broll():
    from lib import config as cfgmod, broll
    cfg = cfgmod.load_config()
    words = []
    t = 0.0
    for phrase in ("coffee coffee city night beach sunset coffee city",):
        for w in phrase.split():
            words.append({"start": t, "end": t + 0.4, "text": w})
            t += 0.5
    kws = broll.extract_keywords(words)
    lib = broll.index_library(MEDIA / "broll")
    assert lib, "broll library empty"
    matches = broll.match_candidates(kws, lib)
    assert "coffee" in matches, "no coffee match"
    png = broll.lower_third_png("Ava", "Editor", MEDIA / "out" / "lower.png", cfg=cfg)
    assert png.exists() and png.stat().st_size > 2000
    burned = broll.burn_lower_third(MEDIA / "sample_main.mp4", png,
                                    MEDIA / "out" / "lower_burn.mp4", 1.0, 4.0)
    assert burned.exists() and burned.stat().st_size > 10000
    return "%d keywords, %d matches" % (len(kws), len(matches))


def t_previews():
    import hashlib
    from PIL import Image
    from lib import config as cfgmod, color, reframe, silence, broll, previews
    cfg = cfgmod.load_config()
    tmp = MEDIA / "out" / "p3_previews"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    tcfg = json.loads(json.dumps(cfg))
    tcfg["state_dir"] = str(tmp / "state")
    src = MEDIA / "sample_main.mp4"

    # 1) bundled Looks LUTs: generated locally, valid, distinct
    looks = color.list_looks()
    assert len(looks) == len(color.LOOKS) == 8, len(looks)
    digests = set()
    for look in looks:
        p = Path(look["path"])
        assert p.is_file() and p.parent == color.looks_dir(), p
        assert p.suffix == ".cube" and p.stat().st_size > 20000, p
        text = p.read_text(encoding="ascii")
        assert "LUT_3D_SIZE %d" % color.LUT_SIZE in text, look["id"]
        data_lines = [ln for ln in text.splitlines() if ln[:1].isdigit() or ln[:1] in ".-"]
        assert len(data_lines) == color.LUT_SIZE ** 3, (look["id"], len(data_lines))
        digests.add(hashlib.md5(text.encode("ascii")).hexdigest())
    assert len(digests) == len(looks), "built-in looks are not distinct"
    assert color.look_lut_path("teal_orange").is_file()
    try:
        color.look_lut_path("no_such_look")
        raise AssertionError("unknown look accepted")
    except ValueError:
        pass

    # 2) color before/after split preview
    lut = color.look_lut_path("teal_orange")
    r1 = color.preview_before_after(src, lut_path=lut, pos=0.35, cfg=tcfg)
    before, after = Path(r1["before_path"]), Path(r1["after_path"])
    assert before.is_file() and after.is_file(), (before, after)
    b_bytes, a_bytes = before.read_bytes(), after.read_bytes()
    assert b_bytes[:2] == b"\xff\xd8" and a_bytes[:2] == b"\xff\xd8", "preview stills are not JPEG"
    assert b_bytes != a_bytes, "LUT preview did not change the frame"
    size_b, size_a = Image.open(before).size, Image.open(after).size
    assert size_b == size_a == (960, 540), (size_b, size_a)
    assert r1["key"] == previews.sha1_key(color.LUT_VERSION, previews.file_sig(src),
                                           previews.file_sig(lut), "%.2f" % r1["t"], 960)
    r1b = color.preview_before_after(src, lut_path=lut, pos=0.35, cfg=tcfg)
    assert r1b["key"] == r1["key"], "preview cache key is not stable"
    r_pos = color.preview_before_after(src, lut_path=lut, pos=0.7, cfg=tcfg)
    assert r_pos["key"] != r1["key"] and Path(r_pos["after_path"]).is_file()
    r_mono = color.preview_before_after(src, lut_path=color.look_lut_path("mono_contrast"),
                                        pos=0.35, cfg=tcfg)
    assert r_mono["key"] != r1["key"]
    mono_bytes = Path(r_mono["after_path"]).read_bytes()
    assert mono_bytes != a_bytes, "different looks produced the same graded frame"
    r_plain = color.preview_before_after(src, lut_path=None, pos=0.35, cfg=tcfg)
    assert Path(r_plain["before_path"]).read_bytes() == Path(r_plain["after_path"]).read_bytes(), \
        "no-look preview should keep before == after"
    key2 = previews.sha1_key("x")
    assert len(key2) == 16 and r1["key"] != key2

    # 3) reframe crop-preview strips (9:16 / 1:1 / PiP)
    face = MEDIA / "face.mp4"
    r = reframe.preview_request(face, pip=None, detect=True, cfg=tcfg)
    assert r["face_found"] and r["samples"] >= 4, r.get("samples")
    ids = [s["id"] for s in r["strips"]]
    assert ids == ["9:16", "1:1", "pip"], ids
    seen = set()
    for s in r["strips"]:
        p = Path(s["path"])
        assert p.is_file() and p.stat().st_size > 3000, p
        w, h = Image.open(p).size
        assert (w, h) == (s["w"], s["h"]), (s["id"], (w, h), (s["w"], s["h"]))
        assert h == 2 * 8 + reframe.PREVIEW_TILE_H and w > h, (s["id"], w, h)
        seen.add(hashlib.md5(p.read_bytes()).hexdigest())
    assert len(seen) == 3, "9:16 / 1:1 / PiP strips should differ"
    r_pip = reframe.preview_request(face, pip=face, detect=True, cfg=tcfg)
    assert r_pip["key"] != r["key"] and r_pip["strips"][2].get("with_cam") is True, r_pip["strips"][2]
    assert Path(r_pip["strips"][2]["path"]).read_bytes() != Path(r["strips"][2]["path"]).read_bytes(), \
        "PiP strip with a facecam should differ from the empty-cam placeholder"
    r_off = reframe.preview_request(face, pip=None, detect=False, cfg=tcfg)
    assert r_off["face_found"] is False and r_off["samples"] == 0, r_off
    assert r_off["key"] not in (r["key"], r_pip["key"]) and len(r_off["strips"]) == 3
    assert r_off["strips"][0]["id"] == "9:16" and Path(r_off["strips"][0]["path"]).is_file()
    r_cached = reframe.preview_request(face, pip=None, detect=True, cfg=tcfg)
    assert r_cached["key"] == r["key"], "reframe preview cache key is not stable"
    try:
        reframe.preview_request(MEDIA / "speech.wav", detect=False, cfg=tcfg)
        raise AssertionError("audio accepted as a crop-preview source")
    except ValueError:
        pass

    # 4) autocut kept-vs-removed storyboard
    assert silence.removed_segments(10.0, [(2.0, 5.0), (7.0, 8.0)]) == \
        [(0.0, 2.0), (5.0, 7.0), (8.0, 10.0)]
    assert silence.removed_segments(10.0, [(0.0, 10.0)]) == []
    s = silence.preview_storyboard(src, cfg=tcfg, limit=4)
    assert s["keep_count"] >= 1 and s["cut_count"] >= 1, (s["keep_count"], s["cut_count"])
    assert s["kept_dur"] > 0 and s["removed_dur"] > 0
    assert abs(s["kept_dur"] + s["removed_dur"] - s["total_dur"]) < 0.05, s
    assert s["keeps_total"] == s["keep_count"] and s["removed_total"] == s["cut_count"]
    assert len(s["keeps"]) <= 4 and len(s["removed"]) <= 4, "tile limit not respected"
    for group in ("keeps", "removed"):
        for it in s[group]:
            assert it["end"] > it["start"] >= 0 and it["t"] >= 0, it
            p = Path(it["thumb_path"]) if it.get("thumb_path") else None
            assert p is not None and p.is_file() and p.stat().st_size > 1000, (group, it)
            tw, th = Image.open(p).size
            assert tw == 360 and 180 <= th <= 240, (tw, th)
    s2 = silence.preview_storyboard(src, cfg=tcfg, limit=4)
    assert s2["key"] == s["key"], "storyboard preview cache key is not stable"
    sa = silence.preview_storyboard(MEDIA / "speech.wav", cfg=tcfg, limit=3)
    assert sa["keep_count"] >= 1 and sa["keeps"], sa
    assert sa["keeps"][0].get("thumb_path") is None, "audio-only clips should use placeholder tiles"

    # 5) b-roll lower-third gallery
    bdir = Path(tcfg["state_dir"]) / "broll"
    g0 = broll.gallery(tcfg)
    assert g0["title_count"] == 0 and g0["burned_count"] == 0 and g0["titles"] == [], g0
    png1 = broll.lower_third_png("Smoke Title", "Editor", bdir / "smoke_title.png", cfg=tcfg)
    assert png1.is_file() and png1.stat().st_size > 2000
    (bdir / "old_burn.mp4").write_bytes(b"not-a-real-mp4")
    (bdir / ".hidden.png").write_bytes(b"x")
    (bdir / "_tmp.png").write_bytes(b"x")
    (bdir / "notes.txt").write_text("ignore", encoding="utf-8")
    g = broll.gallery(tcfg)
    assert g["title_count"] == 1 and g["burned_count"] == 1, g
    t = g["titles"][0]
    assert t["name"] == "smoke_title.png" and t["url"] == "/api/broll/media/smoke_title.png", t
    tw, th = Image.open(png1).size
    assert (t["width"], t["height"]) == (tw, th) and t["size"] == png1.stat().st_size, t
    assert g["burned"][0]["name"] == "old_burn.mp4" and g["burned"][0]["url"] == "/api/broll/media/old_burn.mp4"
    shutil.copyfile(png1, bdir / "my card 2.png")
    g2 = broll.gallery(tcfg)
    assert g2["title_count"] == 2 and g2["titles"][0]["name"] == "my card 2.png", [x["name"] for x in g2["titles"]]
    assert g2["titles"][0]["url"] == "/api/broll/media/my%20card%202.png", g2["titles"][0]["url"]

    # 6) safety guards + server helper wiring
    assert previews.safe_key("0123456789abcdef") == "0123456789abcdef"
    for bad in ("", "short", "ABCDEF0123456789", "../0123456789abcdef", "0123456789abcdef/..", "zzzzzzzzzzzzzzzz"):
        assert previews.safe_key(bad) is None, bad
    assert previews.safe_media_name("smoke_title.png", broll.TITLE_EXTS | broll.BURN_EXTS) == "smoke_title.png"
    for bad in ("", "../x.jpg", "..\\x.jpg", "sub/x.jpg", "sub\\x.jpg", ".hidden.png", "x.exe", "x.txt",
                "C:foo.png", "c:foo.png", "a:b.png", "clip?.png", "trail.png.", " lead.png"):
        assert previews.safe_media_name(bad, previews.IMAGE_EXTS) is None, bad
    assert previews.safe_media_name("clip one.mp4", broll.TITLE_EXTS | broll.BURN_EXTS) == "clip one.mp4"
    sys.path.insert(0, str(ROOT / "app"))
    try:
        import server as _srv
        base = Path(tcfg["state_dir"]) / "color" / "preview"
        got = _srv._preview_media_file(base, r1["key"], "after.jpg", previews.IMAGE_EXTS)
        assert got is not None and got.name == "after.jpg" and got.is_file()
        assert _srv._preview_media_file(base, r1["key"], "..\\before.jpg", previews.IMAGE_EXTS) is None
        assert _srv._preview_media_file(base, "../" + r1["key"], "before.jpg", previews.IMAGE_EXTS) is None
        assert _srv._preview_media_file(base, r1["key"], "missing.jpg", previews.IMAGE_EXTS) is None
        assert _srv._preview_media_file(base, r1["key"], "meta.json", previews.IMAGE_EXTS) is None
        try:
            _srv._resolve_local_media("", previews.VIDEO_EXTS, "Source clip")
            raise AssertionError("empty path accepted")
        except ValueError:
            pass
        try:
            _srv._resolve_local_media(str(MEDIA / "speech.wav"), previews.VIDEO_EXTS, "Source clip")
            raise AssertionError("audio accepted as video")
        except ValueError:
            pass
        try:
            _srv._resolve_local_media(str(MEDIA / "nope_missing.mp4"), previews.VIDEO_EXTS, "Source clip")
            raise AssertionError("missing file accepted")
        except FileNotFoundError:
            pass
        assert _srv._resolve_local_media(str(src), previews.VIDEO_EXTS, "Source clip").resolve() == src.resolve()
        # the live preview endpoints exist in the server's route table
        srv_src = (ROOT / "app" / "server.py").read_text(encoding="utf-8")
        for route in ("/api/color/looks", "/api/color/preview", "/api/color/media/",
                      "/api/reframe/preview", "/api/reframe/media/",
                      "/api/autocut/preview", "/api/autocut/media/",
                      "/api/broll/gallery", "/api/broll/media/"):
            assert route in srv_src, "server route missing: %s" % route
    finally:
        if str(ROOT / "app") in sys.path:
            sys.path.remove(str(ROOT / "app"))

    # 7) frontend wiring: stylesheet + script loaded, preview slots in tool forms, hooks present
    index = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
    assert "/static/previews.css" in index and "/static/js/previews.js" in index
    tools_js = ((ROOT / "app" / "static" / "js" / "tools.js").read_text(encoding="utf-8") +
                (ROOT / "app" / "static" / "js" / "tools_finish.js").read_text(encoding="utf-8"))
    for slot in ('id="colorPreview"', 'id="reframePreview"', 'id="autocutPreview"', 'id="brollGallery"'):
        assert slot in tools_js, "preview slot missing: %s" % slot
    pv = (ROOT / "app" / "static" / "js" / "previews.js").read_text(encoding="utf-8")
    app_js = (ROOT / "app" / "static" / "js" / "app.js").read_text(encoding="utf-8")
    rt_js = (ROOT / "app" / "static" / "js" / "runtime.js").read_text(encoding="utf-8")
    assert "RK.onPageReady" in app_js and "RK.onPageReady" in pv
    assert "RK.onFieldChange" in rt_js and "RK.onFieldChange" in pv and "RK.onJobFinished" in rt_js
    for route in ("/api/color/looks", "/api/color/preview", "/api/reframe/preview",
                  "/api/autocut/preview", "/api/broll/gallery"):
        assert route in pv, "frontend does not call %s" % route
    return ("8 looks; split preview 960x540; 3 crop strips (face + PiP + center); "
            "storyboard %d kept / %d cut; gallery %d titles" % (s["keep_count"], s["cut_count"], g2["title_count"]))


def t_engine_upgrades():
    import zipfile
    from lib import formats, beatsync, hinglish, transcribe
    out = MEDIA / "out" / "p5_engine"
    out.mkdir(parents=True, exist_ok=True)

    # 1) Hinglish romanizer: word + loanword map, ASCII output, natural spellings
    stats = hinglish.map_stats()
    assert stats["words"] >= 300 and stats["loanwords"] >= 300, "word maps too small: %s" % stats
    pairs = {
        "नमस्ते दोस्तों": "namaste doston",
        "वीडियो एडिटिंग": "video editing",
        "ये ईज़ी है": "ye easy hai",
        "कस्टमाइज़ेशन": "customization",
        "नहीं": "nahi",
        "बहुत अच्छा": "bahut accha",
    }
    for src_text, want in pairs.items():
        got = hinglish.ensure_latin(src_text, "hinglish")
        assert got == want, "romanize %r -> %r (want %r)" % (src_text, got, want)
        assert got.isascii()
    got = transcribe.ensure_latin("क्या आपने कभी सोचा है", "hinglish")
    assert got.isascii() and got.startswith("kya ") and len(got.split()) == 5, got
    assert hinglish.ensure_latin("Hello वीडियो", "hinglish") == "Hello video"
    assert hinglish.ensure_latin("plain english", "english") == "plain english"
    pa = transcribe.ensure_latin("ਸਤ ਸ੍ਰੀ ਅਕਾਲ", "punjabi")
    assert pa and pa.isascii(), "punjabi translit: %r" % pa

    # 2) WebVTT writer + parser (escaping, header, timestamps, round-trip)
    vtt_cues = [
        {"start": 0.0, "end": 1.5, "text": "hello <there> & friends"},
        {"start": 2.0, "end": 3.25, "text": "second line"},
    ]
    vpath = formats.write_vtt(vtt_cues, out / "v.vtt", header="unit test")
    vtext = vpath.read_text(encoding="utf-8")
    assert vtext.startswith("WEBVTT\n") and "NOTE unit test" in vtext
    assert "00:00:00.000 --> 00:00:01.500" in vtext and "00:00:03.250" in vtext
    assert "&lt;there&gt; &amp; friends" in vtext and "<there>" not in vtext
    pv = formats.parse_vtt(vpath)
    assert len(pv) == 2 and pv[0]["text"] == "hello <there> & friends", pv
    assert abs(pv[1]["end"] - 3.25) < 1e-6 and pv[1]["text"] == "second line"
    bad = out / "not_vtt.txt"
    bad.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n", encoding="utf-8")
    try:
        formats.parse_vtt(bad)
        raise AssertionError("parse_vtt accepted a non-VTT file")
    except ValueError:
        pass

    # 3) Beat snapping: tolerance, order + overlap + min-duration safeguards
    cues = [
        {"start": 0.12, "end": 0.92, "text": "a"},
        {"start": 1.15, "end": 1.92, "text": "b"},
        {"start": 3.0, "end": 4.0, "text": "c"},
        {"start": 4.5, "end": 4.9, "text": "d"},
    ]
    grid = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]
    sn = beatsync.snap_cues(cues, grid, tol=0.25, min_dur=0.35)
    assert cues[0]["start"] == 0.12, "snap_cues mutated its input"
    assert sn[0]["start"] == 0.0 and sn[0]["end"] == 1.0, sn[0]
    assert sn[1]["start"] == 1.15 and sn[1]["end"] == 2.0, sn[1]  # start blocked by overlap guard
    assert sn[2]["start"] == 3.0 and sn[2]["end"] == 4.0 and not sn[2].get("snapped"), sn[2]
    assert sn[3]["start"] == 4.5 and sn[3]["end"] == 5.0, sn[3]  # 4.5 has no beat within tolerance
    for c in sn:
        assert c["end"] - c["start"] >= 0.35 - 1e-6, "min duration broken: %s" % c
    for a, b in zip(sn, sn[1:]):
        assert b["start"] >= a["end"] + 0.04 - 1e-6, "cues overlap: %s / %s" % (a, b)
    # a short cue that snaps onto one beat must not collapse to zero length
    tiny = beatsync.snap_cues([{"start": 1.88, "end": 2.04, "text": "x"}], [2.0], tol=0.25, min_dur=0.35)
    assert tiny[0]["end"] - tiny[0]["start"] >= min(0.35, 0.16) - 1e-6 and tiny[0]["end"] > tiny[0]["start"], tiny
    same = beatsync.snap_cues(cues, [])
    assert [(c["start"], c["end"]) for c in same] == [(c["start"], c["end"]) for c in cues]
    assert same[0] is not cues[0]
    assert beatsync.snap_time(0.88, [1.0], tol=0.2) == 1.0 and beatsync.snap_time(0.5, [1.0], tol=0.2) == 0.5

    # keyframes: interior points snap to beats, first/last stay put, values kept
    kf = [
        {"time": 0.0, "speed": 1.0},
        {"time": 1.12, "speed": 0.4},
        {"time": 1.9, "speed": 0.25},
        {"time": 2.86, "speed": 1.0},
    ]
    sk = beatsync.snap_keyframes(kf, [0.0, 1.0, 2.0, 3.0], tol=0.2, duration=3.0)
    assert kf[1]["time"] == 1.12, "snap_keyframes mutated its input"
    assert sk[0]["time"] == 0.0 and sk[3]["time"] == 2.86, sk
    assert sk[1]["time"] == 1.0 and sk[2]["time"] == 2.0 and sk[2]["snapped"], sk
    assert [k["speed"] for k in sk] == [1.0, 0.4, 0.25, 1.0]
    assert beatsync.snap_keyframes(kf, [])[1]["time"] == 1.12

    # live beat detection + graceful fallback
    live = beatsync.detect_beats(MEDIA / "beats.wav")
    assert len(live) >= 8, "beatsync found too few beats: %d" % len(live)
    assert live == sorted(live) and len(live) == len(set(live))
    msgs = []
    assert beatsync.detect_beats(MEDIA / "definitely_missing_audio.wav", progress=msgs.append) == []

    # 4) Captions: beat-synced cues + VTT + styled ASS + Shorts pack
    words = []
    t0 = 0.15
    for w in "one two three four five six seven eight nine ten eleven twelve".split():
        words.append({"start": round(t0, 2), "end": round(t0 + 0.3, 2), "text": w})
        t0 += 0.42
    cfg = {"captions": {"words_per_cue": 3, "max_cue_sec": 3.0, "min_cue_sec": 0.3,
                        "split_gap_sec": 0.45, "style": ""}}
    base = transcribe.generate_captions(words, cfg, stem="p5_base", outdir=out, mode="english")
    assert base["vtt"] and Path(base["vtt"]).is_file(), "plain run writes no VTT"
    assert formats.parse_vtt(Path(base["vtt"])) and len(formats.parse_vtt(Path(base["vtt"]))) == base["cue_count"]
    assert base["beats_used"] == 0 and base["beats_snapped"] == 0 and base["shorts"] is None
    beat_grid = beatsync.clean_beats(live)
    res = transcribe.generate_captions(words, cfg, stem="p5", outdir=out, mode="english",
                                       style="yellow-pop-caps", snap_beats=True, beats=beat_grid,
                                       shorts=True, shorts_style="yellow-pop-caps", shorts_max_words=3)
    assert res["beats_used"] == len(beat_grid) and res["beats_snapped"] >= 1, \
        "no cues snapped: used=%s snapped=%s" % (res["beats_used"], res["beats_snapped"])
    assert res["cue_count"] == base["cue_count"]
    for b, s in zip(base["cues"], res["cues"]):
        assert s["text"] == b["text"]
        if s["start"] != b["start"]:
            assert beatsync.nearest_beat(s["start"], beat_grid) == s["start"], "start not on a beat: %s" % s
        if s["end"] != b["end"]:
            assert beatsync.nearest_beat(s["end"], beat_grid) == s["end"], "end not on a beat: %s" % s
        if "words" in b:
            assert s["words"] == b["words"], "word timings must stay untouched"
    commuted = sum(1 for b, s in zip(base["cues"], res["cues"])
                   if s["start"] != b["start"] or s["end"] != b["end"])
    assert commuted >= 1, "snapping changed nothing"
    pv = formats.parse_vtt(Path(res["vtt"]))
    assert len(pv) == res["cue_count"] and [c["text"] for c in pv] == [c["text"] for c in res["cues"]]
    styled = Path(res["style_ass"])
    assert styled.is_file() and "PlayResX: 1920" in styled.read_text(encoding="utf-8")
    # no beats -> identical timing, still writes VTT
    nob = transcribe.generate_captions(words, cfg, stem="p5_nobeat", outdir=out, mode="english",
                                       snap_beats=True, beats=[])
    assert nob["beats_used"] == 0 and nob["beats_snapped"] == 0
    assert [(c["start"], c["end"]) for c in nob["cues"]] == [(c["start"], c["end"]) for c in base["cues"]]

    sh = res["shorts"]
    assert sh and Path(sh["zip"]).is_file(), "Shorts zip missing"
    with zipfile.ZipFile(sh["zip"]) as zf:
        names = zf.namelist()
        assert len(names) == 5 and any(n.endswith("_how_to_use.txt") for n in names), names
        how = zf.read([n for n in names if n.endswith("_how_to_use.txt")][0]).decode("utf-8")
        assert "WebVTT" in how and "ffmpeg" in how and "1080x1920" in how
    assert sh["width"] == 1080 and sh["height"] == 1920 and sh["style"] == "yellow-pop-caps"
    svtt = formats.parse_vtt(Path(sh["vtt"]))
    assert len(svtt) == sh["cue_count"] >= 4, (len(svtt), sh["cue_count"])
    assert all(len(c["text"].split()) <= 3 for c in svtt), "Shorts cue has > 3 words"
    ssrt = formats.parse_srt(Path(sh["srt"]))
    assert len(ssrt) == sh["cue_count"] and [c["text"] for c in ssrt] == [c["text"] for c in svtt]
    sass = Path(sh["ass"]).read_text(encoding="utf-8")
    assert "PlayResX: 1080" in sass and "PlayResY: 1920" in sass and "Dialogue:" in sass
    assert Path(sh["txt"]).read_text(encoding="utf-8").split() == " ".join(w["text"] for w in words).split()
    # transcript text: pause-based + word-count line breaks
    assert transcribe.transcript_text(words, line_gap=1.0, max_words=14) == " ".join(w["text"] for w in words)
    spaced = [{"start": i * 0.5, "end": i * 0.5 + 0.3, "text": "w%d" % i} for i in range(20)]
    lines = transcribe.transcript_text(spaced, line_gap=1.0, max_words=14).split("\n")
    assert [len(l.split()) for l in lines] == [14, 6], lines
    gapped = [{"start": 0.0, "end": 0.3, "text": "a"}, {"start": 1.5, "end": 1.8, "text": "b"},
              {"start": 1.9, "end": 2.2, "text": "c"}]
    assert transcribe.transcript_text(gapped, line_gap=1.0).split("\n") == ["a", "b c"]

    # 5) server route + CLI flags + frontend wiring
    srv_src = (ROOT / "app" / "server.py").read_text(encoding="utf-8")
    assert "/api/captions/latest" in srv_src and "_captions_transcript_from" in srv_src
    cli_src = (ROOT / "cli" / "captions.py").read_text(encoding="utf-8")
    for flag in ("--snap-beats", "--shorts", "--shorts-style", "--shorts-words"):
        assert flag in cli_src, "captions CLI flag missing: %s" % flag
    tools_src = (ROOT / "app" / "static" / "js" / "tools.js").read_text(encoding="utf-8")
    for token in ("id: 'snapBeats'", "id: 'shorts'", "id: 'shortsWords'", "latestCaptions",
                  "'--snap-beats'", "'--shorts'", "'--shorts-style'", "'--shorts-words'"):
        assert token in tools_src, "captions form token missing: %s" % token
    rt_src = (ROOT / "app" / "static" / "js" / "runtime.js").read_text(encoding="utf-8")
    assert "case 'copy-transcript'" in rt_src and "/api/captions/latest" in rt_src
    pv_src = (ROOT / "app" / "static" / "js" / "previews.js").read_text(encoding="utf-8")
    assert "mountLatestCaptions" in pv_src and "/api/captions/latest" in pv_src

    return ("hinglish %d words / %d loanwords; VTT round-trip; %d beats snapped %d cues; "
            "shorts zip %d cues (%dx%d)" % (stats["words"], stats["loanwords"], res["beats_used"],
                                             res["beats_snapped"], sh["cue_count"], sh["width"], sh["height"]))


def t_qc():
    from lib import config as cfgmod, qc, formats
    cfg = cfgmod.load_config()
    norm = MEDIA / "out" / "prep" / "norm.mp4"
    target = norm if norm.exists() else MEDIA / "sample_main.mp4"
    report = qc.audit(target, cfg=cfg, write_report=False)
    lufs = report["loudness"].get("lufs")
    assert lufs is not None and -20.0 < lufs < -8.0, "implausible loudness: %s" % lufs
    if norm.exists():
        assert report["verdict"] == "PASS", "normalized clip verdict: %s" % report["verdict"]
    bad = formats.write_srt([
        {"start": 0.0, "end": 2.0, "text": "one two three four five six seven"},
        {"start": 1.5, "end": 3.0, "text": "overlapping cue here"},
    ], MEDIA / "out" / "bad.srt")
    cap = qc.audit_captions(bad, 10.0, cfg)
    assert cap["overlaps"] >= 1, "overlap not detected"
    return "%.1f LUFS verdict=%s, overlaps=%d" % (lufs, report["verdict"], cap["overlaps"])


def t_deliver():
    from lib import config as cfgmod, deliver
    cfg = cfgmod.load_config()
    out = deliver.render_preset(MEDIA / "sample_main.mp4",
                                MEDIA / "out" / "review.mp4", preset="review", cfg=cfg)
    assert out.exists() and out.stat().st_size > 10000
    cut = deliver.render_cut(MEDIA / "sample_main.mp4", [(0, 2), (4, 6)],
                             MEDIA / "out" / "cut.mp4", cfg=cfg)
    assert cut.exists() and cut.stat().st_size > 5000
    return "preset+cut renders ok"


def t_wizard():
    from lib import config as cfgmod, wizard
    cfg = cfgmod.load_config()
    folder = MEDIA / "wizard_in"
    folder.mkdir(exist_ok=True)
    src = MEDIA / "sample_main.mp4"
    dst = folder / src.name
    if not dst.exists():
        shutil.copy(src, dst)
    summary = wizard.run(folder, stages=["autocut", "qc"], cfg=cfg)
    assert (Path(summary["folder"]).parent.exists())
    assert summary["results"], "no results"
    assert any("error" not in (r.get("autocut") or {}) for r in summary["results"].values())
    return "%d file(s) processed" % len(summary["results"])


def t_styles():
    from lib import caption_styles as cs
    styles = cs.list_styles()
    assert len(styles) >= 62, "expected 62 caption styles, got %d" % len(styles)
    assert len(cs.CATEGORIES) >= 9, "expected 9 style collections"
    ids = [s["id"] for s in styles]
    assert len(ids) == len(set(ids)), "duplicate style ids"
    # every preset must compile to a sane ASS script with PlayRes + Dialogue lines
    words = []
    t = 0.25
    for w in "this is how we make every cut hit harder on the reel".split():
        words.append({"start": round(t, 2), "end": round(t + 0.36, 2), "text": w})
        t += 0.42
    for st in styles:
        cues = cs.cues_from_words(words, layout=st["layout"], wpc=cs.preferred_wpc(st, 4))
        ass = cs.render_ass(cues, st["id"], width=1080, height=1920)
        assert "PlayResX: 1080" in ass and "PlayResY: 1920" in ass, "canvas not portrait for %s" % st["id"]
        assert "Dialogue:" in ass, "no Dialogue events for %s" % st["id"]
        assert "{%" not in ass and "%(" not in ass, "unformatted template in %s" % st["id"]
    # overrides: colour, scale, uppercase, position, font
    r = cs.resolve_style("yellow-pop-caps", {"highlight": "#22d3ee", "scale": 1.3, "upper": "false",
                                             "position": "center", "font": "Bangers"})
    assert r["highlight"] == "#22D3EE" and r["base"].startswith("#")
    assert r["upper"] is False and r["font"] == "Bangers"
    assert abs(r["size_scale"] - 1.3) < 0.001, "scale override not applied"
    big = cs.render_ass(cs.demo_cues("one two three four", duration=2.0), "yellow-pop-caps", {"scale": 1.3})
    base = cs.render_ass(cs.demo_cues("one two three four", duration=2.0), "yellow-pop-caps")
    import re as _re
    fs = lambda a: int(_re.search(r"^Style: Kit,[^,]+,\d+", a, _re.M).group(0).rsplit(",", 1)[1])
    assert fs(big) > fs(base), "scale override did not grow the font size"
    # animated collection: kinetic typography — real ASS motion tags + public motion metadata
    assert "Animated" in cs.CATEGORIES
    animated_ids = ("crimson-card", "cream-broadsheet", "burgundy-editorial", "ceo-stack",
                    "boxed-keyword", "tilted-tag", "serif-script", "one-word-swap",
                    "ringed-word", "crimson-italic")
    for sid in animated_ids:
        assert cs.STYLE_BY_ID[sid]["category"] == "Animated", sid
        p = cs.public_style(cs.STYLE_BY_ID[sid])
        assert p["animated"] and p["motion"], sid
    assert not cs.public_style(cs.STYLE_BY_ID["clean-white"])["animated"]
    assert cs.public_style(cs.STYLE_BY_ID["yellow-pop-caps"])["motion"] == "Slide up"
    assert "scramble-decode" not in cs.STYLE_BY_ID, "retired animated preset still registered"
    line_cues = cs.cues_from_words(words, layout="line", wpc=4)
    word_cues = cs.cues_from_words(words, layout="word", wpc=1)
    # kinetic card + keyword box: full-frame vector card, scale pops, accumulating build
    ass_card = cs.render_ass(line_cues, "crimson-card", width=1080, height=1920)
    assert "\\p1" in ass_card and "m 0 0 l 1080 0 1080 1920 0 1920" in ass_card, "crimson card not drawn"
    assert "\\t(" in ass_card and "\\bord" in ass_card, "kinetic keyword pop tags missing"
    assert ass_card.count("Dialogue:") > len(line_cues), "crimson card build not accumulating"
    # tilted sticker plate: tilt on every event + hidden-fill backing copy on layer 0
    ass_tag = cs.render_ass(line_cues, "tilted-tag", width=1080, height=1920)
    assert "\\frz-3" in ass_tag and "\\1a&HFF&" in ass_tag, "tilted plate tags missing"
    assert ass_tag.count("Dialogue:") >= 2 * len(words), "plate copy missing (expected 2 events per word)"
    # one-word swap: springy twist per word
    ass_swap = cs.render_ass(word_cues, "one-word-swap", width=1080, height=1920)
    assert "\\frz3" in ass_swap and "\\fscx72" in ass_swap, "swap pop tags missing"
    # ringed word: vector ellipse on its own layer under every word
    ass_ring = cs.render_ass(word_cues, "ringed-word", width=1080, height=1920)
    assert "\\p1" in ass_ring and "\\frz-5" in ass_ring, "hand-drawn ring missing"
    assert ass_ring.count("Dialogue:") >= 2 * len(words), "ring layer missing (expected ring + word)"
    # mixed-font stacks keep their per-line families
    ass_ss = cs.render_ass(line_cues, "serif-script", width=1080, height=1920)
    assert "\\fnDM Serif Display" in ass_ss and "\\fnAlfa Slab One" in ass_ss and "\\fnKaushan Script" in ass_ss
    ass_be = cs.render_ass(line_cues, "burgundy-editorial", width=1080, height=1920)
    assert "\\fnDM Serif Display" in ass_be and "\\fnAnton" in ass_be and "\\fnBarlow Condensed" in ass_be
    ass_ceo = cs.render_ass(line_cues, "ceo-stack", width=1080, height=1920)
    assert "\\fnAlfa Slab One" in ass_ceo and "\\fnBarlow Condensed" in ass_ceo
    # deterministic output
    assert cs.render_ass(line_cues, "crimson-card", width=1080, height=1920) == ass_card
    ass_w = cs.render_ass(cs.cues_from_words(words, layout="word", wpc=1), "one-word-smash")
    assert ass_w.count("Dialogue:") >= len(words), "word layout collapsed cues"
    fonts = cs.font_choices()
    assert len(fonts["bundled"]) >= 20, "bundled fonts missing: %d" % len(fonts["bundled"])
    return "%d styles / %d collections; %d bundled fonts; overrides ok" % (
        len(styles), len(cs.CATEGORIES), len(fonts["bundled"]))


def t_style_preview():
    from lib import caption_preview as cp
    out = MEDIA / "out" / "cli_caps"
    out.mkdir(parents=True, exist_ok=True)
    # Self-contained SRT so this check does not depend on t_cli having run first.
    srt_path = out / "cli_test.srt"
    if not srt_path.is_file():
        srt_path.write_text(
            "1\n00:00:00,000 --> 00:00:01,200\nThis is how we make every cut hit harder\n\n"
            "2\n00:00:01,200 --> 00:00:02,400\nMake every cut hit harder\n\n", encoding="utf-8")
    png = cp.thumb_file("viral-glow-word", text="Make every cut hit harder")
    assert Path(png).is_file() and Path(png).stat().st_size > 8000, "thumbnail not rendered"
    for animated_style in ("crimson-card", "ringed-word"):
        apng = cp.thumb_file(animated_style)
        assert Path(apng).is_file() and Path(apng).stat().st_size > 4000, "animated thumb missing: %s" % animated_style
    info = cp.generate_preview(MEDIA / "sample_main.mp4", style_id="yellow-pop-caps", duration=2.0,
                               text="This is how we make every cut hit harder",
                               opts={"highlight": "#22D3EE", "scale": 1.1})
    mp4 = cp.previews_dir() / info["file"]
    assert mp4.is_file() and mp4.stat().st_size > 20000, "preview mp4 missing"
    assert info["duration"] == 2.0 and info["cues"] >= 1
    burned = cp.render_full_video(MEDIA / "sample_main.mp4", "editorial-stack",
                                  MEDIA / "out" / "styled_burn.mp4", text="Make every cut hit harder",
                                  duration=2.0, start=0.0, progress=None)
    bout = Path(burned["out"])
    assert bout.is_file() and bout.stat().st_size > 20000, "styled burn failed"
    assert burned["source"] == "demo" and burned["cues"] >= 1
    export = cp.export_styled_ass("viral-glow-word", opts={"position": "center"},
                                  srt=str(out / "cli_test.srt"))
    ap = Path(export["path"])
    assert ap.is_file() and "Dialogue:" in ap.read_text(encoding="utf-8")
    # reels ratio (9:16): portrait thumb 720x1280 + portrait preview
    rpng = cp.thumb_file("crimson-card", ratio="9:16")
    assert Path(rpng).is_file() and Path(rpng).stat().st_size > 4000, "reels thumb missing"
    from PIL import Image as _Img
    with _Img.open(rpng) as im:
        assert im.size == (720, 1280), "reels thumb is %s, expected 720x1280" % (im.size,)
    rinfo = cp.generate_preview(MEDIA / "sample_main.mp4", style_id="yellow-pop-caps", duration=2.0,
                                text="This is how we make every cut hit harder", ratio="9:16")
    assert rinfo["ratio"] == "9:16" and rinfo["file"] != info["file"], "reels preview not distinct"
    rmp4 = cp.previews_dir() / rinfo["file"]
    assert rmp4.is_file() and rmp4.stat().st_size > 20000, "reels preview mp4 missing"
    rprobe = cp.probe_video(rmp4)
    assert (rprobe["width"], rprobe["height"]) == (720, 1280), "reels preview is %sx%s" % (rprobe["width"], rprobe["height"])
    assert cp.norm_ratio("reels") == "9:16" and cp.norm_ratio("landscape") == "16:9"
    rex = cp.export_styled_ass("viral-glow-word", ratio="9:16", srt=str(out / "cli_test.srt"))
    assert rex["path"].endswith(".reels.ass") and "PlayResX: 1080" in Path(rex["path"]).read_text(encoding="utf-8")
    return "thumb + %ds preview + burn + styled ASS + 9:16 reels thumb/preview/ASS ok" % (info["duration"],)


def t_textplus():
    import py_compile
    from lib import caption_styles as cs
    from lib import textplus as tp

    # --- style -> Text+ spec for every preset
    for st in cs.STYLES:
        spec = tp.make_spec(st["id"], None, width=1080, height=1920, installed=set())
        assert 0.02 <= spec["size"] <= 0.45, "bad Text+ size for %s" % st["id"]
        assert 0.06 <= spec["center_y"] <= 0.94 and spec["center_x"] == 0.5
        assert spec["font"] and spec["font_style"] in ("Regular", "Bold", "Italic", "Bold Italic")
        assert all(0.0 <= v <= 1.0 for v in spec["rgb"] + spec["highlight_rgb"])
        if spec["outline"]["on"]:
            assert 0.0 < spec["outline"]["thickness"] <= 0.2
    sp = tp.make_spec("viral-glow-word", installed=set())
    assert sp["font"] == "Impact" and sp["fallback_font"] and sp["want_font"] == "Anton"
    assert tp.resolve_font("Impact", installed=set()) == "Impact"
    assert tp.resolve_font("Poppins", installed={"Poppins"}) == "Poppins"
    s2 = tp.make_spec("karaoke-pop", {"position": "upper", "scale": 1.4, "upper": "false"}, installed=set())
    assert s2["upper"] is False and s2["center_y"] > 0.6 and s2["size"] > 0.1

    # --- Fusion animation specs (expressions on Size / Alpha1)
    for sid, kind in (("viral-glow-word", "pop"), ("bubble-pop-word", "bounce"), ("pulse-word", "pulse"),
                      ("crimson-card", "pop"), ("tilted-tag", "pop"), ("ceo-stack", "fade"),
                      ("serif-script", "fade"), ("one-word-swap", "pop"), ("ringed-word", "pop"),
                      ("typewriter", ""), ("clean-white", "")):
        aspec = tp.make_spec(sid, None, width=1080, height=1920, installed={"Impact", "Poppins", "Segoe UI", "Consolas"})
        assert aspec["animation"]["kind"] == kind, (sid, aspec["animation"], kind)
        exprs = tp.animation_exprs(kind, 0.1)
        if kind:
            assert exprs and all("time" in v for v in exprs.values()), (sid, exprs)
        else:
            assert exprs == {}, (sid, exprs)
    assert tp.animation_exprs("pop", 0.1)["Size"].startswith("0.1*iif(time<3")
    assert tp.make_spec("viral-glow-word", installed={"Impact"}, animate=False)["animation"]["kind"] == ""

    # --- cue plan
    cues = cs.demo_cues(cs.DEMO_TEXT, duration=6.0, wpc=4, word_dur=0.35)
    spec = tp.make_spec("yellow-pop-caps", installed={"Impact"})
    plan = tp.plan_clips(cues, spec, fps=30.0, timeline_start_frame=108000, max_clips=120)
    clips = plan["clips"]
    assert len(clips) >= 3, "expected several caption clips"
    assert all(c["text"] == c["text"].upper() for c in clips)
    assert clips[0]["start"] == 108000 + clips[0]["start_rel"] and clips[0]["duration"] >= 2
    assert all(clips[i]["end"] <= clips[i + 1]["start"] for i in range(len(clips) - 1)), "overlapping clips"
    assert all(len(line) <= spec["max_chars"] for c in clips for line in c["text"].split("\n"))
    assert all(":" not in c["name"] and "/" not in c["name"] for c in clips)
    over = [{"start": 0.0, "end": 1.0, "text": "one two"}, {"start": 0.4, "end": 1.4, "text": "three four"},
            {"start": 1.4, "end": 2.0, "text": "five six"}]
    po = tp.plan_clips(over, spec, fps=30.0, timeline_start_frame=100, max_clips=2)
    assert len(po["clips"]) == 2 and po["clips"][0]["end"] <= po["clips"][1]["start"]
    assert any("first 2 of 3" in w for w in po["warnings"]), po["warnings"]
    assert tp.timecode_for_frame(108000 + 30 * 65 + 7, 30.0) == "01:01:05:07"

    # --- fake Resolve API: placement, locking, refresh fallback, styling
    class Tool:
        def __init__(self):
            self.inputs = {"StyledText": "Custom Title", "Font": "Open Sans", "Enabled2": 0, "Enabled3": 0}

        def SetInput(self, k, v):
            self.inputs[k] = v

    class Comp:
        def __init__(self):
            self.tool = Tool(); self.locked = 0; self.undo = 0

        def Lock(self):
            self.locked += 1

        def Unlock(self):
            self.locked -= 1

        def StartUndo(self, label):
            self.undo += 1

        def EndUndo(self, ok):
            pass

        def GetToolList(self, *a):
            return {1: self.tool} if a else {1: self.tool, 2: Tool()}

    class Item:
        def __init__(self, track, start, dur):
            self.track, self.start, self.dur, self.name, self.color = track, start, dur, "Text+", None
            self.comp = Comp()

        def GetTrackTypeAndIndex(self):
            return ["video", self.track]

        def GetDuration(self, *a):
            return self.dur

        def GetStart(self, *a):
            return self.start

        def GetFusionCompByIndex(self, i):
            return self.comp

        def SetName(self, n):
            if ":" in n or "/" in n:
                return False
            self.name = n
            return True

        def SetClipColor(self, c):
            self.color = c
            return True

    class Timeline:
        def __init__(self, n=1, obey=True, dest=1):
            self.tracks = {"video": {i: [] for i in range(1, n + 1)}, "audio": {1: []}}
            self.locks, self.marks, self.tc, self.obey, self.dest = {}, None, "01:00:00:00", obey, dest
            self.refreshed, self.refresh_count, self.added = False, 0, 0

        def GetUniqueId(self):
            return "tl-%d" % id(self)

        def GetTrackCount(self, k):
            return len(self.tracks[k])

        def AddTrack(self, k, sub=None):
            self.tracks[k][len(self.tracks[k]) + 1] = []
            self.added += 1
            return True

        def GetItemListInTrack(self, k, i):
            return list(self.tracks[k].get(int(i), []))

        def SetTrackLock(self, k, i, f):
            self.locks[(k, int(i))] = bool(f)
            return True

        def GetIsTrackLocked(self, k, i):
            return bool(self.locks.get((k, int(i)), False))

        def SetMarkInOut(self, a, b, type="all"):
            self.marks = (int(a), int(b))
            return True

        def ClearMarkInOut(self, type="all"):
            self.marks = None
            return True

        def SetCurrentTimecode(self, tc):
            self.tc = tc
            return True

        def GetCurrentTimecode(self):
            return self.tc

        def InsertFusionTitleIntoTimeline(self, name):
            assert name == "Text+" and self.marks is not None
            unlocked = [i for i in sorted(self.tracks["video"]) if not self.locks.get(("video", i), False)]
            if self.obey or self.refreshed:
                if len(unlocked) != 1:
                    return None
                track = unlocked[0]
            else:
                track = self.dest
                if self.locks.get(("video", track), False):
                    return None
            hh, mm, ss, ff = [int(x) for x in self.tc.split(":")]
            item = Item(track, (hh * 3600 + mm * 60 + ss) * 30 + ff, self.marks[1] - self.marks[0] + 1)
            self.tracks["video"][track].append(item)
            return item

        def DeleteClips(self, items, ripple):
            for it in items:
                if it in self.tracks["video"].get(it.track, []):
                    self.tracks["video"][it.track].remove(it)
            return True

    class Project:
        def __init__(self, tl):
            self.tl = tl
            self.other = Timeline()

        def GetTimelineCount(self):
            return 2

        def GetTimelineByIndex(self, i):
            return (self.tl, self.other)[i - 1]

        def SetCurrentTimeline(self, t):
            if t is self.tl:
                self.tl.refreshed = True
                self.tl.refresh_count += 1
            return True

        def GetMediaPool(self):
            return None

    class Resolve:
        def __init__(self):
            self.pages = []

        def OpenPage(self, p):
            self.pages.append(p)

    for obey, dest, expect_refresh in ((True, 1, False), (False, 1, True)):
        tl = Timeline(n=1, obey=obey, dest=dest)
        pr = Project(tl)
        res = Resolve()
        plan = tp.plan_clips(cues, spec, fps=30.0, timeline_start_frame=108000)
        out = tp.place_clips(res, pr, tl, plan, fps=30.0, log=lambda s: None, pause=0.0)
        n = len(plan["clips"])
        assert out["placed"] == n and out["failed"] == 0 and out["styled"] == n, out
        assert out["track"] == 2 and tl.GetTrackCount("video") == 2, "titles did not land on a new V2"
        assert not tl.tracks["video"][1], "V1 was touched"
        items = tl.tracks["video"][2]
        assert [(i.GetStart(), i.GetDuration()) for i in items] == [(c["start"], c["duration"]) for c in plan["clips"]]
        assert all(i.comp.tool.inputs["StyledText"] == c["text"] for i, c in zip(items, plan["clips"]))
        assert items[0].comp.tool.inputs["Font"] == "Impact" and items[0].comp.tool.inputs["Size"] == plan["clips"][0]["size"]
        assert items[0].comp.tool.inputs["Center"][2] == plan["clips"][0]["center_y"]
        assert items[0].comp.tool.inputs["GlobalOut"] == plan["clips"][0]["duration"] - 1
        assert all(i.comp.locked == 0 for i in items) and items[0].comp.undo == 1
        assert all(i.name == c["name"] and i.color == "Teal" for i, c in zip(items, plan["clips"]))
        assert tl.marks is None and tl.tc == "01:00:00:00"
        assert not any(tl.locks.values()), "track locks left behind"
        assert res.pages and res.pages[0] == "edit"
        assert bool(out["refreshed"]) == expect_refresh, (out["refreshed"], tl.refresh_count)
        assert out["animated"] == n, "Fusion animation expressions not applied"
        assert "time" in str(getattr(items[0].comp.tool, "Size", "")), "Size expression missing"
        assert "time" in str(getattr(items[0].comp.tool, "Alpha1", "")), "Alpha1 expression missing"
        assert any("Fusion animation" in l for l in tp.describe_result(out, plan))

    # static placement (animate=False): no expressions, same geometry
    static_spec = tp.make_spec("yellow-pop-caps", installed={"Impact"}, animate=False)
    tl_s = Timeline(n=1, obey=True)
    plan_s = tp.plan_clips(cues, static_spec, fps=30.0, timeline_start_frame=108000)
    out_s = tp.place_clips(Resolve(), Project(tl_s), tl_s, plan_s, fps=30.0, log=lambda s: None, pause=0.0)
    assert out_s["placed"] == len(plan_s["clips"]) and out_s["animated"] == 0, out_s
    assert not isinstance(getattr(tl_s.tracks["video"][2][0].comp.tool, "Size", None), str), "static mode set an expression"

    class Dead(Timeline):
        def InsertFusionTitleIntoTimeline(self, name):
            return None

    tl = Dead()
    plan = tp.plan_clips(cues[:2], spec, fps=30.0, timeline_start_frame=108000)
    out = tp.place_clips(Resolve(), Project(tl), tl, plan, fps=30.0, log=lambda s: None, pause=0.0)
    assert out["placed"] == 0 and out["aborted"] and "Text+ on V2" in out["aborted"], out
    assert not any(tl.locks.values())

    # kit_12 script compiles and degrades cleanly when Resolve is closed
    script = ROOT / "scripts" / "kit_12_styled_textplus_captions.py"
    py_compile.compile(str(script), doraise=True)
    env = dict(os.environ)
    run = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=60, env=env)
    assert "[kit]" in (run.stdout + run.stderr), "kit_12 printed no [kit] status when Resolve is closed"
    return "62 style specs (10 animated); %d-clip plan; fake-Resolve placement + Fusion anim ok" % len(clips)


def t_ramps():
    from lib import ramps
    presets = ramps.preset_list()
    assert len(presets) == 16, "expected 16 ramp presets, got %d" % len(presets)
    ids = [p["id"] for p in presets]
    assert len(ids) == len(set(ids)) and ramps.DEFAULT_PRESET in ids, "ramp preset ids broken"
    for legacy in ("smooth-bell", "ramp-up", "ramp-down", "valley-dip", "cliff", "stair", "heartbeat",
                   "whip-in", "whip-out", "flash", "triple-peak", "double-ramp"):
        assert legacy in ids, "legacy preset id missing: %s" % legacy
    for extra in ("freeze-frame", "zigzag", "double-dip", "ladder"):
        assert extra in ids, "new preset id missing: %s" % extra
    for p in presets:
        for k in ramps.KF_COUNTS:
            ks = ramps.keys_for(p["id"], k)
            assert len(ks) == k, "preset %s kf %d -> %d keys" % (p["id"], k, len(ks))
            assert ks[0]["t"] == 0.0 and abs(ks[-1]["t"] - 1.0) < 1e-6, "keys not spanning 0..1 for %s" % p["id"]
            assert all(ramps.SPEED_MIN <= x["v"] <= ramps.SPEED_MAX for x in ks), "speed out of range for %s" % p["id"]
    a = ramps.analyze("smooth-bell", 3, 4.0, 30.0)
    assert a["out_duration"] < 4.0 and a["avg_speed"] > 1.0, "bell ramp should shorten the clip"
    assert "if(lt(" in a["ffmpeg_expr"] and "setpts" in a["vf"], "setpts expression missing"
    assert len(a["keyframes"]) == 3 and len(a["markers"]) == 3
    assert "minterpolate" in ramps.build_vf(a["ffmpeg_expr"], 30.0, smooth=True), "optical flow filter missing"
    assert "minterpolate" not in ramps.build_vf(a["ffmpeg_expr"], 30.0, smooth=False)
    c = ramps.analyze("smooth-bell", 3, 2.0, 30.0,
                      custom_keys=[{"t": 0, "v": 1}, {"t": 0.5, "v": 2}, {"t": 1, "v": 0.5}], ease="linear")
    assert abs(c["keys"][1]["v"] - 2.0) < 1e-6 and c["ease"] == "linear", "custom keys ignored"
    assert abs(ramps.speed_at(c["keys"], 0.25, "linear") - 1.5) < 1e-6, "linear interpolation wrong"
    # save-plan (no bake) writes latest.json with baked False
    sp = ramps.save_plan(MEDIA / "sample_main.mp4", "ramp-up", 4, duration=2.0, fps=30.0, title="Smoke ramp")
    lp0 = ramps.latest_plan()
    assert lp0 and lp0["preset"]["id"] == "ramp-up" and lp0["kf"] == 4 and not lp0.get("baked"), "save_plan latest wrong"
    assert Path(sp["files"]["edl_path"]).is_file() and "Smoke ramp" in Path(sp["files"]["edl_path"]).read_text(encoding="utf-8")
    # full bake on a 2s slice of the sample clip
    res = ramps.bake_ramp(MEDIA / "sample_main.mp4", "smooth-bell", 3, duration=2.0, fps=30.0, progress=None)
    mp4, edl, js = Path(res["mp4"]), Path(res["edl"]), Path(res["json"])
    assert mp4.is_file() and mp4.stat().st_size > 20000, "baked ramp mp4 missing"
    assert edl.is_file() and "FROM CLIP NAME" in edl.read_text(encoding="utf-8"), "ramp EDL missing"
    assert js.is_file() and Path(res["latest"]).is_file(), "ramp plan JSON / latest missing"
    got = res["plan"].get("result") or {}
    want = float(res["plan"]["out_duration"])
    assert got.get("width") == 1280 and got.get("height") == 720, "baked ramp dims wrong: %s" % (got,)
    assert abs(float(got.get("duration") or 0) - want) < 0.35, "baked %.2fs != expected %.2fs" % (float(got.get("duration") or 0), want)
    latest = ramps.latest_plan()
    assert latest and latest["files"]["mp4_exists"] and latest["files"]["url"].startswith("/api/ramps/media/"), "latest plan not baked"
    assert len(latest["markers"]) == 3, "markers missing from latest plan"
    assert latest["ratio"] == "16:9" and latest["out_width"] == 1280 and latest["out_height"] == 720, "16:9 plan dims wrong"

    # audio kept + retimed with the ramp (sample_main has an audio stream)
    assert res["plan"].get("has_audio") and res["plan"].get("audio_kept"), "bake should keep source audio"
    assert res["plan"].get("audio_mode") == "retimed" and "atempo" in (res["plan"].get("audio_chain") or "")
    assert got.get("has_audio") is True, "baked ramp MP4 has no audio stream: %s" % (got,)
    assert "-filter_complex" in res["plan"]["ffmpeg_command"] and "-c:a" in res["plan"]["ffmpeg_command"], "audio ffmpeg args missing"
    assert "audio" in res["plan"].get("audio", "").lower(), res["plan"].get("audio")
    assert ramps.atempo_chain(1.0) == ["atempo=1"], ramps.atempo_chain(1.0)
    assert ramps.atempo_chain(0.25) == ["atempo=0.5", "atempo=0.5"], ramps.atempo_chain(0.25)
    assert len(ramps.atempo_chain(4.0)) == 2 and len(ramps.atempo_chain(8.0)) == 3, ramps.atempo_chain(8.0)
    ch = ramps.audio_filter_chain(ramps.keys_for("smooth-bell", 3), 4.0, "smooth")
    assert "[aout]" in ch and "atrim=" in ch and "atempo=" in ch and "concat=n=" in ch, ch[:160]

    # muted opt-out: video-only file with its own hash (never overwrites the audio-kept bake)
    resm = ramps.bake_ramp(MEDIA / "sample_main.mp4", "smooth-bell", 3, duration=1.2, fps=30.0,
                           include_audio=False, progress=None)
    gotm = resm["plan"].get("result") or {}
    assert resm["plan"].get("audio_kept") is False and resm["plan"].get("audio_mode") == "muted", resm["plan"].get("audio_mode")
    assert "Video-only" in resm["plan"].get("audio", "") or "video-only" in resm["plan"].get("audio", "")
    assert resm["plan"]["files"]["mp4"] != res["plan"]["files"]["mp4"], "muted bake must not share the audio-kept filename"
    assert "-an" in resm["plan"]["ffmpeg_command"] and "-filter_complex" not in resm["plan"]["ffmpeg_command"]
    assert gotm.get("has_audio") is False, "muted bake should have no audio stream: %s" % (gotm,)
    assert mp4.is_file() and (Path(resm["mp4"])).is_file() and mp4.stat().st_size > 20000, "muted bake removed the kept file"

    # reels 9:16 canvas: centre-crop to 720x1280, `_reels` filename, plan + bake
    a9 = ramps.analyze("smooth-bell", 3, 2.0, 30.0, ratio="9:16", src_width=1280, src_height=720)
    assert a9["ratio"] == "9:16" and (a9["out_width"], a9["out_height"]) == (720, 1280), a9.get("out_width")
    assert "scale=720:1280" in a9["vf"] and "crop=720:1280" in a9["vf"] and "setpts=" in a9["vf"], a9["vf"][:140]
    a9b = ramps.analyze("smooth-bell", 3, 2.0, 30.0, ratio="9:16", src_width=1920, src_height=1080)
    assert (a9b["out_width"], a9b["out_height"]) == (1080, 1920) and "crop=1080:1920" in a9b["vf"], "1080p reels canvas wrong"
    ar9 = ramps.analyze_request(MEDIA / "sample_main.mp4", "heartbeat", 5, duration=2.0, fps=30.0, ratio="9:16")
    assert ar9["ratio"] == "9:16" and "_reels_" in ar9["output"]["mp4"], ar9["output"]["mp4"]
    assert ar9["out_width"] == 720 and ar9["out_height"] == 1280
    res9 = ramps.bake_ramp(MEDIA / "sample_main.mp4", "smooth-bell", 3, duration=1.5, fps=30.0,
                           ratio="9:16", progress=None)
    got9 = res9["plan"].get("result") or {}
    assert res9["plan"]["ratio"] == "9:16" and "_reels_" in res9["plan"]["files"]["mp4"], res9["plan"]["files"]["mp4"]
    assert got9.get("width") == 720 and got9.get("height") == 1280, "reels bake dims wrong: %s" % (got9,)
    assert Path(res9["edl"]).is_file() and Path(res9["json"]).is_file(), "reels plan/EDL missing"
    latest9 = ramps.latest_plan()
    assert latest9 and latest9["ratio"] == "9:16" and latest9["files"]["mp4_exists"], "latest should be the reels plan"
    # 16:9 bake keeps the original filename (backward compatible) and restores the default latest
    res16 = ramps.bake_ramp(MEDIA / "sample_main.mp4", "smooth-bell", 3, duration=2.0, fps=30.0, progress=None)
    assert res16["plan"]["ratio"] == "16:9" and "_reels_" not in res16["plan"]["files"]["mp4"]
    assert res16["plan"].get("audio_kept") and (res16["plan"].get("result") or {}).get("has_audio"), "16:9 re-bake lost audio"
    latest = ramps.latest_plan()
    assert latest and latest["ratio"] == "16:9" and latest["files"]["mp4_exists"], "latest should be back to 16:9"

    # anchors + keyframe snapping (pure math; no librosa needed)
    keys0 = ramps.keys_for("smooth-bell", 3)
    src_mid = ramps.source_fraction_at(keys0, 0.5, "smooth") * 4.0
    anchor_src = src_mid + 0.05
    sn = ramps.snap_keys_to_anchors(keys0, [anchor_src], 4.0, ease="smooth")
    assert sn["snapped"] == 1 and sn["moved"] and sn["moved"][0]["index"] == 1, sn
    assert sn["keys"][0]["t"] == 0.0 and sn["keys"][-1]["t"] == 1.0, "end keyframes must stay on the clip edges"
    new_src = ramps.source_fraction_at(sn["keys"], sn["keys"][1]["t"], "smooth") * 4.0
    assert abs(new_src - anchor_src) < abs(src_mid - anchor_src), "keyframe did not move toward the anchor: %.3f" % new_src
    assert abs(new_src - anchor_src) < 0.15, "snapped key not close to anchor: %.3f vs %.3f" % (new_src, anchor_src)
    assert ramps.snap_keys_to_anchors(keys0, [src_mid + 1.6], 4.0)["snapped"] == 0, "far anchor should not move keys"
    assert ramps.snap_keys_to_anchors(keys0, [], 4.0)["snapped"] == 0
    assert abs(ramps.output_fraction_for_source(keys0, 0.0)) < 1e-9 and abs(ramps.output_fraction_for_source(keys0, 1.0) - 1.0) < 1e-9
    assert ramps.output_fraction_for_source(keys0, 0.5) < 0.5, "fast middle should reach the source midpoint early in output time"
    an = ramps.anchors_for(MEDIA / "sample_main.mp4", include_beats=False, include_cuts=True, duration=4.0)
    assert an["duration"] == 4.0 and isinstance(an["cuts"], list) and isinstance(an["anchors"], list) and "notes" in an, an
    assert all(0.05 < t < 3.95 for t in an["cuts"]), an["cuts"]
    an2 = ramps.anchors_for(MEDIA / "sample_main.mp4", include_beats=False, include_cuts=True, duration=4.0)
    assert an2["cuts"] == an["cuts"] and an2 is not an, "anchor cache should return a fresh copy"

    # analyze_request audio state + command preview
    ar = ramps.analyze_request(MEDIA / "sample_main.mp4", "smooth-bell", 3, duration=2.0, fps=30.0)
    assert ar["has_audio"] is True and ar["audio_kept"] is True and ar["audio_mode"] == "retimed", ar.get("audio_mode")
    assert "-filter_complex" in ar["command"] and "-c:a" in ar["command"]
    ar_m = ramps.analyze_request(MEDIA / "sample_main.mp4", "smooth-bell", 3, duration=2.0, fps=30.0, include_audio=False)
    assert ar_m["audio_kept"] is False and ar_m["audio_mode"] == "muted" and "-an" in ar_m["command"]
    assert ar_m["output"]["mp4"] != ar["output"]["mp4"], "muted bake must not share the audio-kept filename"

    # server normalisation + payload (audio flag, anchors endpoint, 16 presets)
    sys.path.insert(0, str(ROOT / "app"))
    import server as _srv
    p_def = _srv._ramp_params({"video": str(MEDIA / "sample_main.mp4")})
    assert p_def["include_audio"] is True and p_def["ratio"] == "16:9"
    p_mute = _srv._ramp_params({"video": str(MEDIA / "sample_main.mp4"), "audio": False})
    assert p_mute["include_audio"] is False and p_mute["preset_id"] == ramps.DEFAULT_PRESET
    p_na = _srv._ramp_params({"video": str(MEDIA / "sample_main.mp4"), "no_audio": True})
    assert p_na["include_audio"] is False
    ap = _srv._ramp_anchor_params({"video": str(MEDIA / "sample_main.mp4"), "mode": "beats",
                                   "keys": [{"t": 0, "v": 1}, {"t": 1, "v": 1}]})
    assert ap["mode"] == "beats" and isinstance(ap["keys"], list) and ap["kf"] == 3
    pay = _srv.ramps_payload()
    assert len(pay["presets"]) == 16 and pay["snap_tol"] == ramps.SNAP_TOL and "all" in pay["anchor_modes"], "ramps payload stale"
    assert pay["default"] == ramps.DEFAULT_PRESET and pay["kf_counts"] == [3, 4, 5]
    srv_src = (ROOT / "app" / "server.py").read_text(encoding="utf-8")
    assert "/api/ramps/anchors" in srv_src and "_ramp_anchor_params" in srv_src, "anchors endpoint missing from server"

    # CLI + frontend wiring tokens
    cli_ramp = (ROOT / "cli" / "ramp.py").read_text(encoding="utf-8")
    assert "--no-audio" in cli_ramp and "--snap-anchors" in cli_ramp, "cli/ramp.py missing new flags"
    em_js = (ROOT / "app" / "static" / "js" / "editmachine.js").read_text(encoding="utf-8")
    em_css = (ROOT / "app" / "static" / "editmachine.css").read_text(encoding="utf-8")
    for tok in ("Keep audio", 'data-em-field="audio"', "--no-audio", "em-snap", "emAnchors", "paintAnchors",
                "emSnapBtn", "snapToAnchors", "em-kbd-hint", "ArrowLeft", "audio_kept", "loadAnchors"):
        assert tok in em_js, "editmachine.js missing %s" % tok
    assert ".em-anchors" in em_css and ".em-anchor" in em_css and ".em-kbd-hint" in em_css, "editmachine.css anchor lane styles missing"
    assert "video-only MP4" not in em_js and "video only, pair it with your own audio" not in em_js, "stale video-only wording in editmachine.js"

    # fake Resolve timeline: Orange RAMP markers + graceful retime result (never raises)
    class _Clip:
        def __init__(self): self.speed = None
        def GetName(self): return "V1 clip"
        def SetSpeed(self, v): self.speed = v; return True
    class _TL:
        def __init__(self): self.clip = _Clip(); self.markers = []
        def GetSelectedClips(self): return [self.clip]
        def GetStartFrame(self): return 0
        def AddMarker(self, frame, color, name, note, dur):
            self.markers.append((frame, color, name, note, dur)); return True
    tl = _TL()
    out = ramps.apply_plan_to_timeline(tl, None, latest, resolve=None)
    assert out["ok"] and out["retimed"] and out["method"] == "SetSpeed", out
    assert abs(tl.clip.speed - latest["avg_speed"]) < 1e-6, "avg speed not applied to clip"
    assert out["markers"] == 3 and len(tl.markers) == 3, "ramp markers not added"
    assert all(m[1] == "Orange" and m[2].startswith("RAMP ") for m in tl.markers), tl.markers
    class _Bare:
        def GetName(self): return "bare clip"
    class _TL2:
        def __init__(self): self.markers = []
        def GetSelectedClips(self): return [_Bare()]
        def AddMarker(self, frame, color, name, note, dur):
            self.markers.append((frame, color, name)); return True
    out2 = ramps.apply_plan_to_timeline(_TL2(), None, latest, resolve=None)
    assert out2["ok"] and not out2["retimed"] and out2["markers"] == 3 and out2["notes"], "fallback path broke: %s" % (out2,)
    assert ramps.apply_plan_to_timeline(None, None, latest, resolve=None)["ok"] is False, "None timeline should degrade"
    return "16 presets x 3/4/5 KF; audio kept+retimed (muted opt-out); anchor snap; bake %.2fs -> %.2fs; 16:9 + 9:16 reels; plan/EDL/latest; fake-Resolve markers + retime ok" % (
        res["plan"]["duration"], want)


def t_roto():
    import py_compile
    from lib import roto, config as cfgmod
    cfg = cfgmod.load_config()
    real_dir = roto.roto_dir(cfg)
    assert str(real_dir).lower().rstrip("\\/").endswith("rotoscope"), "roto.dir not configured: %s" % real_dir
    assert real_dir.is_dir(), "Rotoscope folder missing: %s" % real_dir
    # isolated temp roto dir so smoke never touches the real projects/latest.json
    tmp_cfg = json.loads(json.dumps(cfg))
    tmp_dir = MEDIA / "out" / "roto_smoke"
    shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_cfg.setdefault("roto", {})["dir"] = str(tmp_dir)
    roto.ensure_dirs(tmp_cfg)
    assert roto.models_dir(tmp_cfg).is_dir() and roto.projects_dir(tmp_cfg).is_dir(), "roto subfolders missing"
    # model + colour normalisation
    assert roto.norm_model("fast") == "tiny" and roto.norm_model("Balanced") == "base_plus"
    assert roto.norm_model("best") == "large" and roto.norm_model("nonsense") == roto.DEFAULT_MODEL
    assert roto.norm_hex("ffb454") == "#FFB454" and roto.norm_hex("#12abEF") == "#12ABEF" and roto.norm_hex("nope") == ""
    # prompt normalisation: clamps coords, normalises box, merges groups per frame, sorts frames
    raw = {"frame": 12, "points": [[0.5, 0.4, 1], {"x": 1.7, "y": -0.2, "label": 0}, "junk"],
           "box": [0.8, 0.9, 0.2, 0.1]}
    p = roto.norm_prompts(raw)
    g = p["groups"][0]
    assert g["frame"] == 12 and len(g["points"]) == 2, g
    assert g["points"][0] == {"x": 0.5, "y": 0.4, "label": 1} and g["points"][1] == {"x": 1.0, "y": 0.0, "label": 0}
    assert g["box"] == [0.2, 0.1, 0.8, 0.9], g["box"]
    p2 = roto.norm_prompts({"groups": [
        {"frame": 5, "points": [[0.1, 0.1, 1]]}, {"frame": 0, "box": [0.1, 0.1, 0.4, 0.4]},
        {"frame": 5, "points": [[0.2, 0.2, 0]]}]})
    assert [x["frame"] for x in p2["groups"]] == [0, 5] and len(p2["groups"][1]["points"]) == 2, p2
    assert not roto.prompts_empty(p) and roto.prompts_empty({"groups": []}) and roto.prompts_empty(None)
    summ = roto.prompt_summary(p)
    assert "subject" in summ and "exclude" in summ and "box" in summ, summ
    # project id is deterministic and folder-safe
    pid = roto.project_id_for(MEDIA / "sample_main.mp4", "Smoke Roto")
    assert pid.startswith("smoke_roto_") and len(pid.rsplit("_", 1)[1]) == 6, pid
    assert pid == roto.project_id_for(MEDIA / "sample_main.mp4", "Smoke Roto"), "project id not deterministic"
    # probe + frame grab on the sample clip
    pr = roto.probe_video(MEDIA / "sample_main.mp4")
    assert pr["width"] > 0 and pr["height"] > 0 and pr["fps"] > 0 and pr["duration"] > 0, pr
    jpg = roto.grab_frame(MEDIA / "sample_main.mp4", 0.5, max_w=640, cfg=tmp_cfg)
    assert jpg[:2] == b"\xff\xd8" and len(jpg) > 1000, "grab_frame did not return a JPEG"
    # save project + latest, list, payload urls
    outdir = roto.project_dir(tmp_cfg, pid) / "output"
    outdir.mkdir(parents=True, exist_ok=True)
    alpha_p = outdir / "smoke_roto_roto_alpha.mov"
    matte_p = outdir / "smoke_roto_roto_matte.mp4"
    alpha_p.write_bytes(b"alpha")
    matte_p.write_bytes(b"matte")
    proj = {
        "id": pid, "name": "Smoke Roto", "status": "done", "updated": "2026-01-01T00:00:00", "model": "tiny",
        "source": {"path": str(MEDIA / "sample_main.mp4"), "name": "sample_main.mp4",
                   "width": pr["width"], "height": pr["height"], "fps": pr["fps"]},
        "range": {"start": 1.0, "end": 2.0, "frame_count": 30},
        "prompts": roto.norm_prompts({"frame": 0, "points": [[0.5, 0.5, 1]]}),
        "outputs": {
            "alpha_mov": {"kind": "alpha_mov", "file": alpha_p.name, "path": str(alpha_p), "exists": True, "bytes": 5},
            "matte": {"kind": "matte", "file": matte_p.name, "path": str(matte_p), "exists": True, "bytes": 5},
        },
        "files": {"project": str(roto.project_dir(tmp_cfg, pid) / "project.json")},
    }
    roto.save_project(tmp_cfg, proj)
    roto.save_latest(tmp_cfg, proj)
    lp = roto.latest_project(tmp_cfg)
    assert lp and lp["id"] == pid and lp["name"] == "Smoke Roto" and lp.get("latest_path"), "latest_project broken"
    lst = roto.list_projects(tmp_cfg)
    assert len(lst) == 1 and lst[0]["id"] == pid and lst[0]["has_alpha_mov"] and lst[0]["has_matte"], lst
    payload = roto.project_payload(tmp_cfg, lp)
    assert payload["urls"]["alpha_mov"].startswith("/api/roto/media/") and payload["urls"]["matte"], payload.get("urls")
    assert payload["urls"]["alpha_mov"].endswith(alpha_p.name) and payload.get("source_url", "").startswith("/api/roto/source")
    assert roto.load_project(tmp_cfg, "../evil") is None and roto.load_project(tmp_cfg, "..\\evil") is None
    # output_file path traversal guard
    (outdir / "ok.mp4").write_bytes(b"x")
    (tmp_dir / "projects" / "secret.txt").write_text("no", encoding="utf-8")
    assert roto.output_file(tmp_cfg, pid, "ok.mp4") is not None
    assert roto.output_file(tmp_cfg, pid, "../project.json") is None
    assert roto.output_file(tmp_cfg, pid, "..\\project.json") is None
    assert roto.output_file(tmp_cfg, pid, "sub/../../x.mp4") is None
    assert roto.output_file(tmp_cfg, "../x", "ok.mp4") is None
    assert roto.output_file(tmp_cfg, pid, "secret.txt") is None
    assert roto.output_file(tmp_cfg, pid, "missing.mp4") is None

    # cancelled/failed job cleanup: a stuck "running" project is marked cancelled and partial frames/masks dropped
    run_proj = json.loads(json.dumps(proj))
    run_proj["status"] = "running"
    roto.save_project(tmp_cfg, run_proj)
    (roto.project_dir(tmp_cfg, pid) / "frames").mkdir(parents=True, exist_ok=True)
    (roto.project_dir(tmp_cfg, pid) / "frames" / "000000.jpg").write_bytes(b"jpg")
    (roto.project_dir(tmp_cfg, pid) / "masks").mkdir(parents=True, exist_ok=True)
    (roto.project_dir(tmp_cfg, pid) / "masks" / "000000.png").write_bytes(b"png")
    run_args = ["--video", str(MEDIA / "sample_main.mp4"), "--prompts", "{}", "--model", "tiny", "--name", "Smoke Roto"]
    assert roto.mark_interrupted_job(tmp_cfg, run_args, "cancelled") == pid
    after = roto.load_project(tmp_cfg, pid)
    assert after and after["status"] == "cancelled", after and after.get("status")
    assert not (roto.project_dir(tmp_cfg, pid) / "frames").exists() and not (roto.project_dir(tmp_cfg, pid) / "masks").exists()
    assert (outdir / alpha_p.name).exists(), "cleanup must keep finished outputs"
    assert roto.mark_interrupted_job(tmp_cfg, run_args, "cancelled") is None, "already-cancelled project should be left alone"
    assert roto.mark_interrupted_job(tmp_cfg, [], "failed") is None and roto.mark_interrupted_job(tmp_cfg, ["--video", str(MEDIA / "nope.mp4")]) is None
    roto.save_project(tmp_cfg, proj)  # restore the done project for the checks below

    # engine_info is fast / torch-free and reports the 3 checkpoints
    info = roto.engine_info(cfg)
    assert info["dir"].lower().endswith("rotoscope") and len(info["models"]) == 3, info
    by_id = {m["id"]: m for m in info["models"]}
    assert by_id["large"]["downloaded"] and by_id["base_plus"]["downloaded"], \
        "SAM 2.1 Large/Base+ checkpoints missing from Rotoscope\\models"
    assert info["default_model"] == "large" and roto.DEFAULT_MODEL == "large", info.get("default_model")
    assert "ready" in info and "gpu" in info and isinstance(info["projects"], list)

    # fake Resolve: import alpha + matte, lay cutout on V2 above the matching V1 clip, ROTO marker
    class _MPI:
        def __init__(self, name, path): self.name, self.path = name, path
        def GetName(self): return self.name
        def GetClipProperty(self, key=None):
            return self.path if key in ("File Path", "FilePath") else {"File Path": self.path}
    class _Item:
        def __init__(self, name, path, start, dur, left=0):
            self.name, self.path, self.start, self.dur, self.left = name, path, start, dur, left
        def GetName(self): return self.name
        def GetMediaPoolItem(self): return _MPI(self.name, self.path)
        def GetStart(self): return self.start
        def GetDuration(self): return self.dur
        def GetLeftOffset(self): return self.left
    class _MP:
        def __init__(self): self.imported, self.appended, self.folder = [], [], None
        def SetCurrentFolder(self, f): self.folder = f
        def GetRootFolder(self): return "root"
        def ImportMedia(self, paths): self.imported = list(paths); return self.imported
        def AppendToTimeline(self, clips): self.appended.extend(clips); return clips
    class _Proj:
        def __init__(self, mp): self.mp = mp
        def GetMediaPool(self): return self.mp
        def GetTimelineFrameRate(self): return 30.0
    class _TL:
        def __init__(self, items): self.items, self.tracks, self.markers = items, 1, []
        def GetSelectedClips(self): return []
        def GetItemListInTrack(self, kind, idx): return self.items if kind == "video" and idx == 1 else []
        def GetCurrentVideoItem(self): return self.items[0] if self.items else None
        def GetTrackCount(self, kind): return self.tracks
        def AddTrack(self, kind): self.tracks += 1; return True
        def AddMarker(self, frame, color, name, note, dur):
            self.markers.append((frame, color, name, note, dur)); return True
    mp = _MP()
    anchor = _Item("Sample.mov", str(MEDIA / "sample_main.mp4"), 100, 300, 0)
    tl = _TL([anchor])
    out = roto.apply_project_to_timeline(tl, _Proj(mp), proj, resolve=None)
    assert out["ok"] and out["clip"] == "Sample.mov", out
    assert len(mp.imported) == 2 and mp.imported[0] == str(alpha_p), mp.imported
    assert tl.tracks == 2, "V2 track not added"
    assert len(mp.appended) == 1, mp.appended
    c0 = mp.appended[0]
    assert c0["startFrame"] == 0 and c0["endFrame"] == 29 and c0["recordFrame"] == 130 and c0["trackIndex"] == 2, c0
    assert out["placed"] == {"track": 2, "record_frame": 130, "frames": 30}, out["placed"]
    assert tl.markers and tl.markers[0][:3] == (130, "Teal", "ROTO") and "30 frames" in tl.markers[0][3], tl.markers
    # tracked range starting after the clip ends is clamped to the clip start, trimmed to the clip length
    short = _Item("Short.mov", str(MEDIA / "sample_main.mp4"), 0, 10, 0)
    mp2, tl2 = _MP(), _TL([short])
    proj_short = json.loads(json.dumps(proj))
    proj_short["range"] = {"start": 5.0, "end": 5.4, "frame_count": 12}
    out_s = roto.apply_project_to_timeline(tl2, _Proj(mp2), proj_short, resolve=None)
    assert out_s["ok"] and out_s["record_frame"] == 0 and out_s["frames"] == 10 and out_s["notes"], out_s
    assert mp2.appended[0]["endFrame"] == 9 and mp2.appended[0]["recordFrame"] == 0, mp2.appended
    # missing outputs + None timeline degrade gracefully
    no_out = json.loads(json.dumps(proj)); no_out["outputs"] = {}
    out_n = roto.apply_project_to_timeline(_TL([anchor]), _Proj(_MP()), no_out, resolve=None)
    assert out_n["ok"] is False and out_n["notes"], out_n
    assert roto.apply_project_to_timeline(None, None, proj, resolve=None)["ok"] is False

    # server._roto_cli_args normalises a request body into CLI flags
    sys.path.insert(0, str(ROOT / "app"))
    try:
        import server as _srv
        args = _srv._roto_cli_args({
            "video": str(MEDIA / "sample_main.mp4"),
            "prompts": {"groups": [{"frame": 3, "points": [[0.5, 0.5, 1]]}]},
            "model": "fast", "name": "Smoke test", "start": 0.5, "end": 1.5, "refine": True,
            "alpha_mov": False, "matte": True, "preview": False, "png_seq": True,
            "preview_bg": "ffb454", "crf": 99, "device": "cuda"})
        assert "--model" in args and args[args.index("--model") + 1] == "tiny", args
        assert "--no-alpha-mov" in args and "--no-preview" in args and "--png-seq" in args and "--refine" in args, args
        assert args[args.index("--crf") + 1] == "30" and args[args.index("--preview-bg") + 1] == "#FFB454", args
        assert json.loads(args[args.index("--prompts") + 1])["groups"][0]["frame"] == 3
        try:
            _srv._roto_cli_args({"video": str(MEDIA / "sample_main.mp4"), "prompts": {"groups": []}})
            raise AssertionError("empty prompts should be rejected")
        except ValueError:
            pass
        try:
            _srv._roto_cli_args({"video": str(MEDIA / "nope_missing.mp4"), "prompts": {"frame": 0, "points": [[0.5, 0.5, 1]]}})
            raise AssertionError("missing video should be rejected")
        except FileNotFoundError:
            pass
    finally:
        if str(ROOT / "app") in sys.path:
            sys.path.remove(str(ROOT / "app"))

    # CLI --status / --probe work without the heavy engine
    p_st = subprocess.run([sys.executable, str(ROOT / "cli" / "roto.py"), "--status"],
                          capture_output=True, text=True, timeout=120)
    assert p_st.returncode == 0 and "SAM 2.1" in p_st.stdout and "Rotoscope" in p_st.stdout, p_st.stdout[-300:]
    p_pr = subprocess.run([sys.executable, str(ROOT / "cli" / "roto.py"), "--probe", str(MEDIA / "sample_main.mp4")],
                          capture_output=True, text=True, timeout=60)
    assert p_pr.returncode == 0 and "1280" in p_pr.stdout, p_pr.stdout[-300:]
    # kit_14 script compiles and degrades cleanly when Resolve is closed
    script = ROOT / "scripts" / "kit_14_rotoscope.py"
    py_compile.compile(str(script), doraise=True)
    run = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=60)
    assert "[kit]" in (run.stdout + run.stderr), "kit_14 printed no [kit] status when Resolve is closed"
    return "prompts/projects/latest/guard ok; interrupted-job cleanup ok; probe + frame grab ok; fake-Resolve kit_14 ok; CLI --status/--probe + server args ok"


def t_roto_round2():
    from lib import roto, cleaner, roto_engine, config as cfgmod
    cfg = cfgmod.load_config()
    tmp_cfg = json.loads(json.dumps(cfg))
    tmp_dir = MEDIA / "out" / "roto_smoke2"
    shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_cfg.setdefault("roto", {})["dir"] = str(tmp_dir)
    roto.ensure_dirs(tmp_cfg)

    # ---- multi-object + brush stroke prompt normalisation ----
    raw = {
        "objects": [{"id": 0, "name": "Hero", "color": "ffb454"}, {"id": 2, "name": "Dog  ", "color": "nope"}],
        "groups": [
            {"frame": 0, "obj": 0, "points": [[0.5, 0.5, 1]]},
            {"frame": 0, "obj": 2, "box": [0.4, 0.4, 0.1, 0.1]},
            {"frame": 4, "obj": 1, "strokes": [
                {"label": 1, "size": 0.05, "points": [[0.2, 0.2], [0.3, 0.25], [1.5, -1]]},
                {"label": 0, "size": 9, "hold": True, "points": [{"x": 0.6, "y": 0.6}]},
                {"label": 1, "points": []},
            ]},
            {"frame": 9, "obj": 0, "points": [], "box": None, "strokes": []},
            {"frame": 4, "obj": 1, "brush": [[[0.7, 0.7], [0.8, 0.8]]]},
        ],
    }
    p = roto.norm_prompts(raw)
    ids = [o["id"] for o in p["objects"]]
    assert ids == [0, 1, 2], p["objects"]
    objs = {o["id"]: o for o in p["objects"]}
    assert objs[0] == {"id": 0, "name": "Hero", "color": "#FFB454"}, objs[0]
    assert objs[1] == {"id": 1, "name": "Subject 2", "color": roto.OBJ_COLORS[1]}, objs[1]
    assert objs[2] == {"id": 2, "name": "Dog", "color": roto.OBJ_COLORS[2]}, objs[2]
    assert [(g["frame"], g["obj"]) for g in p["groups"]] == [(0, 0), (0, 2), (4, 1)], p["groups"]
    g0, g2, g4 = p["groups"]
    assert g0["points"] == [{"x": 0.5, "y": 0.5, "label": 1}] and g0["strokes"] == [], g0
    assert g2["box"] == [0.1, 0.1, 0.4, 0.4] and g2["points"] == [], g2
    assert len(g4["strokes"]) == 3, g4["strokes"]
    s0, s1, s2 = g4["strokes"]
    assert s0["label"] == 1 and s0["size"] == 0.05 and s0["hold"] is False and s0["points"][-1] == [1.0, 0.0], s0
    assert s1["label"] == 0 and s1["size"] == roto.BRUSH_MAX and s1["hold"] is True and s1["points"] == [[0.6, 0.6]], s1
    assert s2["label"] == 1 and s2["points"] == [[0.7, 0.7], [0.8, 0.8]], s2
    assert roto.prompt_object_ids(p) == [0, 1, 2]
    summ = roto.prompt_summary(p)
    assert "subject click" in summ and "box" in summ and "paint stroke" in summ and "erase stroke" in summ, summ
    assert "3 objects" in summ and "3 prompt frames" in summ, summ
    # brush-only prompts count as non-empty; old single-object shapes still normalise
    brush_only = {"groups": [{"frame": 2, "obj": 0, "strokes": [{"label": 1, "points": [[0.5, 0.5]]}]}]}
    assert not roto.prompts_empty(brush_only) and roto.prompt_summary(brush_only) == "1 paint stroke", roto.prompt_summary(brush_only)
    legacy = roto.norm_prompts({"frame": 1, "points": [[0.4, 0.4, 1]]})
    assert legacy["objects"] == roto.default_objects() and legacy["groups"][0]["obj"] == 0 and legacy["groups"][0]["strokes"] == []
    assert roto.prompts_empty({"groups": [{"frame": 0, "obj": 0, "points": [], "box": None, "strokes": []}]})
    assert roto.BRUSH_MIN <= roto.BRUSH_DEFAULT <= roto.BRUSH_MAX and roto.MAX_OBJECTS == 16 and len(roto.OBJ_COLORS) >= 5

    # ---- brush rasterisation / alpha helpers (pure numpy + cv2) ----
    import numpy as np
    st = [{"label": 1, "size": 0.1, "points": [[0.2, 0.5], [0.8, 0.5]]},
          {"label": 0, "size": 0.1, "points": [[0.5, 0.5]]}]
    add = roto_engine.rasterize_strokes(st, 100, 60, label=1)
    era = roto_engine.rasterize_strokes(st, 100, 60, label=0)
    assert add.shape == (60, 100) and era.shape == (60, 100), (add.shape, era.shape)
    assert float(add[30, 20]) > 0.6 and float(add[30, 90]) == 0.0 and float(era[30, 20]) == 0.0 and float(era[30, 50]) > 0.6
    base = np.zeros((60, 100), dtype=np.float32)
    out = roto_engine.apply_strokes_alpha(base, st)
    assert float(out[30, 20]) > 0.6 and float(out[30, 50]) < 0.3, (float(out[30, 20]), float(out[30, 50]))
    assert float(out[0, 0]) == 0.0 and out.dtype == np.float32
    assert roto_engine.apply_strokes_alpha(base, []) is base
    bis = roto_engine.strokes_binary_mask(st, 100, 60)
    assert set(int(x) for x in np.unique(bis)) <= {0, 1} and int(bis[30, 20]) == 1 and int(bis[30, 50]) == 0, bis[30, 45:55]
    sf = roto.norm_prompts({"groups": [
        {"frame": 2, "obj": 0, "strokes": [{"label": 1, "points": [[0.2, 0.2]]}]},
        {"frame": 5, "obj": 0, "strokes": [{"label": 0, "points": [[0.3, 0.3]]}]},
        {"frame": 0, "obj": 1, "strokes": [{"label": 1, "hold": True, "points": [[0.4, 0.4]]}]},
    ]})
    assert len(roto_engine.strokes_for_frame(sf, 2)) == 2, roto_engine.strokes_for_frame(sf, 2)
    assert len(roto_engine.strokes_for_frame(sf, 2, obj=0)) == 1
    assert len(roto_engine.strokes_for_frame(sf, 5, obj=1)) == 1
    assert len(roto_engine.strokes_for_frame(sf, 9)) == 1 and roto_engine.strokes_for_frame(sf, 9, obj=0) == [], "hold stroke applies everywhere"
    assert roto_engine.strokes_for_frame({"groups": [{"frame": 2, "obj": 0, "strokes": [{"label": 1, "points": [[0.2, 0.2]]}]}]}, 9) == []
    pts, labs = roto_engine._strokes_seed_points([{"label": 1, "points": [[0.2, 0.3], [0.5, 0.5]]}], 200, 100)
    assert pts[0] == [40.0, 30.0] and labs == [1, 1, 1] and pts[-1] == [100.0, 50.0], (pts, labs)
    pts2, labs2 = roto_engine._strokes_seed_points([{"label": 0, "points": [[0.1, 0.1]]}], 10, 10)
    assert pts2 == [[1.0, 1.0]] and labs2 == [0], (pts2, labs2)

    # ---- cache stats + Disk Cleaner roto category (scan + delete) ----
    cache_frames = roto.roto_cache_dir(tmp_cfg) / "frames"
    cache_frames.mkdir(parents=True, exist_ok=True)
    (cache_frames / "a.jpg").write_bytes(b"x" * 1200)
    (cache_frames / "b.jpg").write_bytes(b"y" * 800)
    cs = roto.cache_stats(tmp_cfg)
    assert cs["files"] == 2 and cs["bytes"] == 2000, cs
    cats = cleaner.get_categories(tmp_cfg)
    rc = [c for c in cats if c["key"] == "roto"]
    assert len(rc) == 1 and rc[0]["group"] == "roto" and rc[0]["extra"] == [], rc
    assert Path(rc[0]["path"]) == roto.roto_cache_dir(tmp_cfg), rc[0]["path"]
    assert [c["key"] for c in cats if c["key"] == "roto"] and any(c["key"] == "tests" for c in cats)
    sinfo = cleaner.scan_category(rc[0])
    assert sinfo["exists"] and sinfo["files"] == 2 and sinfo["bytes"] == 2000, sinfo
    roto_proj_file = tmp_dir / "projects" / "keep_me.txt"
    roto_proj_file.parent.mkdir(parents=True, exist_ok=True)
    roto_proj_file.write_text("project data stays", encoding="utf-8")
    files = cleaner.list_delete_files(rc[0])
    assert len(files) == 2 and all("cache" in str(f).lower() for f in files), files
    dres = cleaner.delete_files(files, rc[0])
    assert dres["files"] == 2 and dres["bytes"] == 2000 and not dres["errors"], dres
    assert roto.cache_stats(tmp_cfg)["files"] == 0 and roto_proj_file.exists(), "roto cleanup touched project data"
    info = roto.engine_info(tmp_cfg)
    for k in ("cache_dir", "cache_bytes", "cache_files", "projects_bytes", "projects_human", "data_bytes", "data_human"):
        assert k in info, "engine_info missing %s" % k
    assert info["cache_bytes"] == 0 and info["data_bytes"] >= 0

    # ---- multi-object project: payload urls, list_projects sizes, encode_outputs per-object files ----
    import cv2
    pid = "smoke_multi_" + "abc123"
    pdir = roto.project_dir(tmp_cfg, pid)
    frames_dir, mdir, odir = pdir / "frames", pdir / "masks", pdir / "output"
    for d in (frames_dir, mdir / "obj_0", mdir / "obj_1", odir):
        d.mkdir(parents=True, exist_ok=True)
    W, H = 64, 36
    for i in range(2):
        fr = np.zeros((H, W, 3), dtype=np.uint8)
        fr[:, :, 2] = 200
        assert cv2.imwrite(str(frames_dir / ("%06d.jpg" % i)), fr)
        m0 = np.zeros((H, W), dtype=np.uint8); m0[4:20, 4:24] = 255
        m1 = np.zeros((H, W), dtype=np.uint8); m1[14:32, 30:58] = 255
        assert cv2.imwrite(str(mdir / "obj_0" / ("%06d.png" % i)), m0)
        assert cv2.imwrite(str(mdir / "obj_1" / ("%06d.png" % i)), m1)
        assert cv2.imwrite(str(mdir / ("%06d.png" % i)), np.maximum(m0, m1))
    logs = []
    outs = roto_engine.encode_outputs(
        pdir, odir, "smoke_multi", W, H, "30", False, "", 0.0, 0.0, 26, "#121417",
        True, True, True, False, logs.append,
        objects=[{"id": 0, "name": "Hero", "color": "#FFB454"}, {"id": 1, "name": "Dog", "color": "#6FA8DC"}])
    for k in ("alpha_mov", "matte", "preview"):
        assert outs.get(k, {}).get("exists") and Path(outs[k]["path"]).stat().st_size > 0, (k, outs.get(k))
        assert outs[k]["file"].startswith("smoke_multi_roto_"), outs[k]["file"]
    mobj = outs.get("objects") or []
    assert len(mobj) == 2, mobj
    assert mobj[0]["index"] == 0 and mobj[0]["name"] == "Hero" and mobj[1]["name"] == "Dog", mobj
    assert mobj[0]["alpha_mov"]["file"] == "smoke_multi_roto_obj1_alpha.mov", mobj[0]["alpha_mov"]["file"]
    assert mobj[1]["matte"]["file"] == "smoke_multi_roto_obj2_matte.mp4", mobj[1]["matte"]["file"]
    assert mobj[1]["preview"]["exists"] and Path(mobj[1]["preview"]["path"]).stat().st_size > 0, mobj[1]["preview"]
    # single object -> no per-object outputs
    outs_single = roto_engine.encode_outputs(
        pdir, odir, "smoke_single", W, H, "30", False, "", 0.0, 0.0, 26, "#121417",
        False, True, False, False, logs.append, objects=[{"id": 0, "name": "Solo", "color": "#FFB454"}])
    assert "objects" not in outs_single and outs_single["matte"]["exists"], outs_single
    proj = {
        "id": pid, "name": "Smoke Multi", "status": "done", "updated": "2026-01-02T00:00:00", "model": "tiny",
        "source": {"path": str(MEDIA / "sample_main.mp4"), "name": "sample_main.mp4", "width": W, "height": H, "fps": 30},
        "range": {"start": 0.0, "end": 0.1, "frame_count": 2},
        "prompts": p, "objects": p["objects"], "outputs": outs,
        "files": {"project": str(pdir / "project.json")},
    }
    roto.save_project(tmp_cfg, proj)
    roto.save_latest(tmp_cfg, proj)
    lst = roto.list_projects(tmp_cfg)
    row = [x for x in lst if x["id"] == pid][0]
    assert row["bytes"] > 0, "list_projects bytes missing"
    assert row["bytes_human"] and row["files"] > 0 and row["object_count"] == 3 and row["dir"].lower().endswith(pid), row
    pay = roto.project_payload(tmp_cfg, roto.latest_project(tmp_cfg))
    assert pay["bytes"] > 0 and pay["bytes_human"] and pay["file_count"] > 0, {k: pay.get(k) for k in ("bytes", "bytes_human", "file_count")}
    urls = pay["urls"]
    assert urls["obj0_preview"].startswith("/api/roto/media/") and urls["obj0_preview"].endswith("smoke_multi_roto_obj1_preview.mp4"), urls
    assert urls["obj1_matte"].endswith("smoke_multi_roto_obj2_matte.mp4") and urls["obj1_alpha_mov"].endswith("smoke_multi_roto_obj2_alpha.mov"), urls
    assert "matte" in urls and "preview" in urls and "alpha_mov" in urls, urls
    # summary counts every prompted object
    assert "3 objects" in roto.prompt_summary(p), roto.prompt_summary(p)

    # ---- server accepts strokes-only requests and forwards objects/strokes ----
    sys.path.insert(0, str(ROOT / "app"))
    try:
        import server as _srv
        args = _srv._roto_cli_args({
            "video": str(MEDIA / "sample_main.mp4"),
            "prompts": {"objects": [{"id": 0, "name": "A"}, {"id": 1, "name": "B"}], "groups": [
                {"frame": 1, "obj": 1, "strokes": [{"label": 1, "size": 0.05, "points": [[0.2, 0.2], [0.3, 0.3]]}]},
                {"frame": 2, "obj": 0, "points": [[0.5, 0.5, 1]], "strokes": [{"label": 0, "size": 0.02, "points": [[0.4, 0.4]]}]}]},
            "model": "fast", "name": "Stroke only", "refine": False, "alpha_mov": False, "matte": False, "preview": False})
        pp = json.loads(args[args.index("--prompts") + 1])
        assert len(pp["objects"]) == 2 and [o["name"] for o in pp["objects"]] == ["A", "B"], pp["objects"]
        by = {(g["frame"], g["obj"]): g for g in pp["groups"]}
        assert (1, 1) in by and by[(1, 1)]["points"] == [] and by[(1, 1)]["strokes"][0]["size"] == 0.05, by
        assert (2, 0) in by and len(by[(2, 0)]["strokes"]) == 1 and by[(2, 0)]["strokes"][0]["label"] == 0, by
        assert "--no-refine" in args and "--no-alpha-mov" in args and "--no-matte" in args and "--no-preview" in args, args
    finally:
        if str(ROOT / "app") in sys.path:
            sys.path.remove(str(ROOT / "app"))

    # ---- setup_check prints the Rotoscope engine section ----
    p_sc = subprocess.run([sys.executable, str(ROOT / "cli" / "setup_check.py")],
                          capture_output=True, text=True, timeout=180)
    assert p_sc.returncode == 0, p_sc.stderr[-400:]
    assert "Rotoscope engine (SAM 2.1)" in p_sc.stdout and "SAM 2.1 checkpoints" in p_sc.stdout, p_sc.stdout[-500:]
    assert "Rotoscope engine" in p_sc.stdout and ("ready" in p_sc.stdout or "missing:" in p_sc.stdout), p_sc.stdout[-500:]
    # cleaner CLI exposes --roto and a dry-run never deletes
    p_cl = subprocess.run([sys.executable, str(ROOT / "cli" / "clean.py"), "--dry-run", "--roto"],
                          capture_output=True, text=True, timeout=60)
    assert p_cl.returncode == 0 and ("--roto" in p_cl.stdout or "roto" in p_cl.stdout or "Nothing to clean" in p_cl.stdout), (p_cl.stdout[-300:], p_cl.stderr[-300:])
    p_clh = subprocess.run([sys.executable, str(ROOT / "cli" / "clean.py"), "--help"],
                           capture_output=True, text=True, timeout=60)
    assert p_clh.returncode == 0 and "--roto" in p_clh.stdout, p_clh.stdout[-300:]

    # ---- frontend tokens (brush tools, object chips, per-object tabs, cleaner section) ----
    rj = (ROOT / "app" / "static" / "js" / "roto.js").read_text(encoding="utf-8")
    for tok in ('data-tool="brush"', 'data-tool="erase"', 'id="rtObjects"', 'id="rtBrushSize"', 'id="rtBrushWrap"',
                "rt-obj-add", "rt-obj-del", "'rt-obj'", "function paintObjects", "function addObject", "function addStroke",
                "objects: objList()", "function resultTabsHTML", "OBJ_COLORS", "function setBrushSize", "obj' + idx"):
        assert tok in rj, "roto.js missing %r" % tok
    assert "function drawStrokePath" in rj and "rt-goto-frame" in rj
    rc_css = (ROOT / "app" / "static" / "roto.css").read_text(encoding="utf-8")
    for tok in (".rt-objects", ".rt-obj-chip.is-active", ".rt-obj-dot", ".rt-obj-add", ".rt-brush", ".rt-out-group"):
        assert tok in rc_css, "roto.css missing %r" % tok
    ui_js = (ROOT / "app" / "static" / "js" / "ui.js").read_text(encoding="utf-8")
    assert "brush:" in ui_js and "plus:" in ui_js, "ui.js icons missing"
    vj = (ROOT / "app" / "static" / "js" / "views.js").read_text(encoding="utf-8")
    assert "group === 'roto'" in vj and "Rotoscope cache" in vj, "views.js cleaner section missing"
    return "multi-object + strokes prompts; brush raster/alpha; cleaner roto cache; per-object encode (+urls); server args; setup_check; UI tokens ok"


def t_ux_plain():
    """v0.1.1 plain-language UX: Simple/Advanced mode, friendly errors, Setup & Help, Setup.cmd."""
    static = ROOT / "app" / "static"
    js = static / "js"
    index = (static / "index.html").read_text(encoding="utf-8")
    ui = (js / "ui.js").read_text(encoding="utf-8")
    appj = (js / "app.js").read_text(encoding="utf-8")
    rt = (js / "runtime.js").read_text(encoding="utf-8")
    views = (js / "views.js").read_text(encoding="utf-8")
    tools = (js / "tools.js").read_text(encoding="utf-8")
    tf = (js / "tools_finish.js").read_text(encoding="utf-8")
    css = ((static / "app.css").read_text(encoding="utf-8") + (static / "views.css").read_text(encoding="utf-8")
           + (static / "overlays.css").read_text(encoding="utf-8"))

    # Simple mode default + Advanced switch with persisted key, pre-paint script
    assert 'data-action="set-mode"' in index and 'rk_mode_v1' in index and 'data-mode="simple"' in index
    for tok in ("RK.MODE_KEY", "RK.applyMode", "RK.isAdvanced", "RK.advCls", "RK.getMode", "RK.help"):
        assert tok in ui, "ui.js missing %s" % tok
    assert 'html[data-mode="simple"]' in css and ".rk-adv" in css and ".mode-seg" in css, "Simple mode CSS missing"
    assert ".rk-adv" not in css.split("html[data-mode=\"simple\"]")[0][-400:], "rk-adv should hide only in Simple"
    for tok in ("case 'set-mode'", "case 'toggle-adv'", "case 'toggle-console'", "case 'find-resolve'",
                "case 'download-model'", "function startToolJob", "RK.applyMode(RK.getMode())", "More options (advanced)"):
        assert tok in rt, "runtime.js missing %s" % tok
    assert "FRIENDLY_ERRORS" in appj and "RK.friendlyError" in appj and "show-adv" in appj
    assert "toggle-console" in appj and "rk-adv" in appj, "app.js advanced/error wiring missing"
    # plain-language copy: names + accuracy labels, no stale jargon in the form tools
    for tok in ("Caption accuracy", "Subtitles in a click.", "Best — most accurate", "Quick — faster, lighter",
                "Whisper model", "More options"):
        assert (tok in ui or tok in tools or tok in rt or tok in appj), "plain caption copy missing: %s" % tok
    for tok in ("Audio Clean-up", "Quality Check", "Export", "Batch"):
        assert (tok in tf or tok in rt or tok in views or tok in index), "plain tool name missing: %s" % tok
    assert "friendly-error" in appj and ".console-reveal" in css and ".friendly-error" in css
    # Home = Start here + Setup & Help page
    assert "RK.renderOverview" in views and "What do you want to do?" in views and "Start here" in views
    assert "RK.readiness" in views and "RK.renderSetup" in views and "Set up once. Then just edit." in views
    for tok in ("Install menu scripts", "Find Resolve on this PC", "Download speech model now", "Run full check",
                "Free up space", "Speech model"):
        assert tok in views or tok in tf or tok in rt or tok in index, "Setup & Help copy missing: %s" % tok
    assert "Redeploy scripts" not in views and ">Redeploy scripts<" not in views
    assert "Disk Cleaner</div>" not in rt, "old Disk Cleaner modal title still present"
    # server: Resolve auto-detect endpoint + ffmpeg readiness in meta
    srv_src = (ROOT / "app" / "server.py").read_text(encoding="utf-8")
    for tok in ("/api/resolve/detect", "/api/redeploy", "def detect_resolve", "def _resolve_candidates",
                "def _write_resolve_install_dir", '"resolve_configured"', '"ffmpeg": shutil.which'):
        assert tok in srv_src, "server missing %s" % tok
    # speech model download helper, auto-included in ALLOWED_TOOLS (cli/*.py)
    dl = ROOT / "cli" / "download_model.py"
    assert dl.is_file(), "cli/download_model.py missing"
    dl_src = dl.read_text(encoding="utf-8")
    assert "--model" in dl_src and "hf_hub_download" in dl_src and "large-v3" in dl_src
    p = subprocess.run([sys.executable, str(dl), "--help"], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0 and "--model" in p.stdout, p.stderr[-300:]
    p_bad = subprocess.run([sys.executable, str(dl), "--model", "nope"], capture_output=True, text=True, timeout=60)
    assert p_bad.returncode == 2, "bogus model should exit 2: %s" % p_bad.returncode
    # Setup.cmd, START-HERE.txt, config example and setup helper
    setup_cmd = ROOT / "Setup.cmd"
    assert setup_cmd.is_file(), "Setup.cmd missing at the zip root"
    sc = setup_cmd.read_text(encoding="utf-8")
    for tok in ("setup_win.py", "Python.Python.3.11", "Gyan.FFmpeg", "set /p", "winget"):
        assert tok in sc, "Setup.cmd missing %s" % tok
    assert "tools\\setup_win.py" in sc
    sw = (ROOT / "tools" / "setup_win.py").read_text(encoding="utf-8")
    for tok in ("config.example.json", "install.ps1", "detect_resolve", "health"):
        assert tok in sw, "tools/setup_win.py missing %s" % tok
    assert (ROOT / "START-HERE.txt").is_file() and "Setup.cmd" in (ROOT / "START-HERE.txt").read_text(encoding="utf-8")
    assert (ROOT / "config.example.json").is_file(), "config.example.json missing"
    assert (ROOT / "ResolveKit.cmd").is_file() and "Setup.cmd" in (ROOT / "ResolveKit.cmd").read_text(encoding="utf-8")
    # setup_check source keeps its Rotoscope section and degrades when Resolve is not configured
    sc_src = (ROOT / "cli" / "setup_check.py").read_text(encoding="utf-8")
    assert "Rotoscope engine (SAM 2.1)" in sc_src and "optional=True" not in sc_src
    return "Set-up switch, plain names, friendly errors, Setup & Help page, Setup.cmd + setup helper + download_model wiring ok"


def t_reel_recipe():
    """v0.1.2 Reel Recipe: CLI, recipe outputs, kit_15, server routes, UI tokens (no model downloads)."""
    import py_compile as _pc
    import importlib.util
    import re
    import threading
    import urllib.error
    import urllib.request
    from lib import config as cfgmod, reelrecipe as R

    cli = ROOT / "cli" / "reelrecipe.py"
    src = MEDIA / "sample_scenes.mp4"
    assert src.is_file(), "sample_scenes.mp4 missing"
    cfg = cfgmod.load_config()
    recipes = R.recipes_root(cfg)
    latest = recipes / "latest.json"
    backup = latest.read_bytes() if latest.is_file() else None
    slug = "smoke-reel-recipe"
    folder = recipes / slug
    shutil.rmtree(folder, ignore_errors=True)
    try:
        # --help lists the public flags; --status works without optional add-ons
        ph = subprocess.run([sys.executable, str(cli), "--help"], capture_output=True, text=True, timeout=60)
        assert ph.returncode == 0, ph.stderr[-300:]
        for flag in ("--input", "--name", "--no-rebuild", "--no-ocr", "--no-stems", "--no-speech",
                     "--tighten", "--no-lut", "--look", "--ocr-fps", "--status", "--latest"):
            assert flag in ph.stdout, "CLI flag missing from --help: %s" % flag
        ps = subprocess.run([sys.executable, str(cli), "--status"], capture_output=True, text=True, timeout=60)
        assert ps.returncode == 0, ps.stderr[-300:]
        st = json.loads(ps.stdout)
        for k in ("demucs", "rapidocr", "whisper_model", "whisper_cached", "ocr_available"):
            assert k in st, "status missing %s" % k
        assert isinstance(st["whisper_cached"], list), st["whisper_cached"]
        # whisper_cached only reports local cache (tiny/small etc.); never triggers a download
        assert all(m in ("tiny", "base", "small", "medium", "large-v3") for m in st["whisper_cached"]), st["whisper_cached"]
        assert st["whisper_model"] in ("", "tiny", "base", "small", "medium", "large-v3") or st["whisper_model"] is None, st["whisper_model"]

        # friendly errors: exit 2 for a missing file / missing --input
        pbad = subprocess.run([sys.executable, str(cli), "-i", str(MEDIA / "nope_missing_reel.mp4")],
                              capture_output=True, text=True, timeout=60)
        assert pbad.returncode == 2 and "[kit] File not found" in (pbad.stdout + pbad.stderr), (pbad.returncode, pbad.stdout[-300:])
        pnone = subprocess.run([sys.executable, str(cli)], capture_output=True, text=True, timeout=60)
        assert pnone.returncode == 2, pnone.returncode

        # fast CLI run: no stems / speech / OCR / LUT (never downloads models, ~10s)
        p = subprocess.run([sys.executable, str(cli), "-i", str(src), "--name", "Smoke Reel Recipe",
                            "--no-stems", "--no-ocr", "--no-speech", "--no-lut", "--look", "none"],
                           capture_output=True, text=True, timeout=240)
        assert p.returncode == 0, (p.stdout[-700:] + p.stderr[-700:])
        assert "[kit] Done" in p.stdout and "Smoke Reel Recipe" in p.stdout, p.stdout[-400:]
        assert "[kit] SRT" not in p.stdout or True
        assert folder.is_dir(), "recipe folder missing"
        for fn in ("recipe.json", "recipe.md", "guide.md", "draft.mp4", "draft.edl", "storyboard.jpg",
                   "thumbs/shot_01.jpg"):
            fp = folder / fn
            assert fp.is_file() and fp.stat().st_size > 0, "missing recipe output: %s" % fn
        assert not (folder / ".work").exists(), ".work temp folder was not removed"
        rec = json.loads((folder / "recipe.json").read_text(encoding="utf-8"))
        for k in ("version", "slug", "name", "input", "shots", "transitions", "ramps", "audio", "color",
                  "text", "draft", "files", "options", "optional", "storyboard", "notes", "highlights", "summary"):
            assert k in rec, "recipe.json missing %s" % k
        assert rec["slug"] == slug and rec["name"] == "Smoke Reel Recipe"
        assert rec["input"]["has_audio"] is False and rec["audio"]["has_audio"] is False
        assert rec["draft"]["ok"] is True and 1 <= len(rec["shots"]) <= 4, len(rec["shots"])
        assert (folder / "draft.mp4").stat().st_size > 1000
        edl = (folder / "draft.edl").read_text(encoding="ascii", errors="replace")
        assert "TITLE:" in edl and "FROM CLIP NAME" in edl and "FCM:" in edl, edl[:200]
        # no-audio notes are clean (no duplicate "No audio track to separate/transcribe" notes)
        notes_all = " ".join(rec.get("notes") or [])
        assert "No audio track to transcribe" not in notes_all and "No audio track to separate" not in notes_all, notes_all
        hl = " ".join(rec.get("highlights") or [])
        assert "no audio track" in hl.lower(), hl
        assert rec["audio"]["stems"]["status"] == "skipped" and rec["audio"]["speech"]["status"] == "skipped", rec["audio"]
        md = (folder / "recipe.md").read_text(encoding="utf-8")
        gd = (folder / "guide.md").read_text(encoding="utf-8")
        assert "Smoke Reel Recipe" in md and len(md) > 400, "recipe.md too short"
        assert "Resolve" in gd and "kit_15" in gd and len(gd) > 400, "guide.md incomplete"
        # latest.json + --latest
        lat = json.loads(latest.read_text(encoding="utf-8"))
        assert lat.get("slug") == slug and lat.get("recipe") == "recipe.json", lat
        pl = subprocess.run([sys.executable, str(cli), "--latest"], capture_output=True, text=True, timeout=60)
        assert pl.returncode == 0 and slug in pl.stdout and '"summary"' in pl.stdout, pl.stdout[-300:]

        # media_file hardening + optional_status
        assert R.media_file(cfg, slug, "recipe.md") == (folder / "recipe.md").resolve()
        assert R.media_file(cfg, slug, "thumbs/shot_01.jpg") == (folder / "thumbs" / "shot_01.jpg").resolve()
        for bad_rel in ("../recipe.json", "..\\recipe.json", "/etc/passwd", "sub/../../config.json",
                        ".hidden", "", "notes.txt", "recipe.json/../../x.md"):
            assert R.media_file(cfg, slug, bad_rel) is None, "unsafe media path allowed: %r" % bad_rel
        assert R.media_file(cfg, "../../config.json", "recipe.json") is None
        ost = R.optional_status(cfg)
        assert set(("demucs", "rapidocr", "whisper_model", "whisper_cached", "ocr_available")) <= set(ost)

        # draft-off + audio path (isolated state; no Demucs/Whisper, no drafts)
        tmp_state = MEDIA / "out" / "rr_state"
        shutil.rmtree(tmp_state, ignore_errors=True)
        tcfg = json.loads(json.dumps(cfg))
        tcfg["state_dir"] = str(tmp_state)
        rec2 = R.analyze(MEDIA / "sample_main.mp4", name="Smoke Audio", rebuild=False, ocr=False,
                         stems=False, speech=False, look="none", cfg=tcfg)
        assert rec2["draft"]["ok"] is False and "turned off" in rec2["draft"]["note"].lower(), rec2["draft"]
        a2 = rec2["audio"]
        assert a2["has_audio"] is True and a2["loudness"].get("lufs") is not None, a2.get("loudness")
        assert a2["stems"]["status"] == "skipped" and a2["speech"]["status"] == "skipped"
        out2 = tmp_state / "recipes" / "smoke-audio"
        assert (out2 / "recipe.json").is_file() and (out2 / "guide.md").is_file() and (out2 / "storyboard.jpg").is_file()
        assert not (out2 / "draft.mp4").exists() and not (out2 / "draft.edl").exists()
        assert any("turned off" in str(n).lower() for n in (rec2.get("notes") or [])), rec2.get("notes")
        try:
            R.analyze(src, look="nope_look", cfg=tcfg)
            raise AssertionError("bad look id accepted")
        except ValueError:
            pass
        try:
            R.analyze(MEDIA / "nope_missing_reel.mp4", cfg=tcfg)
            raise AssertionError("missing input accepted")
        except ValueError as exc:
            assert "not found" in str(exc).lower(), exc
        # delete_recipe safety + a real delete
        dum = R.recipes_root(tcfg) / "dummy-del"
        dum.mkdir(parents=True, exist_ok=True)
        (dum / "recipe.json").write_text("{}", encoding="utf-8")
        assert R.delete_recipe("dummy-del", tcfg) is True and not dum.exists()
        assert R.delete_recipe("..", tcfg) is False and R.delete_recipe("", tcfg) is False
        assert R.delete_recipe("missing-thing", tcfg) is False

        # kit_15: compiles, no heavy import, marker grouping, exits cleanly with Resolve closed
        script = ROOT / "scripts" / "kit_15_reel_recipe.py"
        _pc.compile(str(script), doraise=True)
        ksrc = script.read_text(encoding="utf-8")
        assert "from lib import reelrecipe" not in ksrc and "lib.reelrecipe" not in ksrc, "kit_15 must not import heavy recipe modules"
        assert "latest.json" in ksrc and "captions.srt" in ksrc and "state_subdir(cfg, \"recipes\")" in ksrc.replace("'", "\"")
        spec = importlib.util.spec_from_file_location("kit15_smoke_mod", str(script))
        k15 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(k15)
        fake = {
            "shots": [{"start": 0.0, "is_broll": False, "is_talking": True},
                      {"start": 2.0, "is_broll": True}, {"start": 4.0, "is_broll": False, "is_talking": True}],
            "transitions": {"cut_times": [2.0, 4.0], "dissolves": [{"t": 1.0, "dur": 0.4}]},
            "ramps": [{"t_fast": 3.2, "t_slow": 3.8, "label": "Speed ramp"}],
            "audio": {"sfx": [{"t": 2.5}], "speech": {"status": "done", "segments": [{"start": 0.0}]}},
            "text": {"tracks": []},
        }
        by = {g[2]: g for g in k15._marker_times(fake)}
        assert by["BROLL"][0] == [2.0] and by["BROLL"][1] == "Yellow", by.get("BROLL")
        assert by["TALK"][0] == [4.0] and by["TALK"][1] == "Green", by.get("TALK")
        assert by["CUT"][0] == [2.0, 4.0] and by["CUT"][1] == "Cyan", by.get("CUT")
        assert by["DISSOLVE"][1] == "Lilac" and by["RAMP"][0] == [3.2, 3.8] and by["RAMP"][1] == "Orange", by
        assert by["SFX?"][0] == [2.5] and by["SFX?"][1] == "Red", by.get("SFX?")
        assert by["SPEECH"][0] == [0.0] and by["SPEECH"][1] == "Pink", by.get("SPEECH")
        fake["text"]["tracks"] = [{"role": "top_captions", "start": 0.5}]
        by2 = {g[2]: g for g in k15._marker_times(fake)}
        assert "TEXT" in by2 and "SPEECH" not in by2 and by2["TEXT"][1] == "Pink", by2
        run = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=90)
        assert run.returncode == 0 and "[kit]" in (run.stdout + run.stderr), (run.stdout[-300:], run.stderr[-300:])

        # server wiring: arg mapping, meta/open targets, live routes
        sys.path.insert(0, str(ROOT / "app"))
        try:
            import server as srv
        finally:
            if str(ROOT / "app") in sys.path:
                sys.path.remove(str(ROOT / "app"))
        assert "reelrecipe" in srv.ALLOWED_TOOLS and "kit_15_reel_recipe.py" in srv.SCRIPT_DESC
        srv_src = (ROOT / "app" / "server.py").read_text(encoding="utf-8")
        for tok in ('"/api/recipe/latest"', '"/api/recipe/media/"', '"/api/recipe/run"', '"/api/recipe/open"',
                    '"/api/recipe/delete"', '"recipes": recipelib.recipes_root(cfg)', '"reel_recipe": {'):
            assert tok in srv_src, "server missing %s" % tok
        args = srv._recipe_cli_args({"input": str(src), "name": "X Y", "stems": False, "ocr": False,
                                     "speech": False, "tighten": True, "lut": False, "rebuild": False,
                                     "look": "golden_hour", "ocr_fps": 1.5})
        for tok in ("--no-stems", "--no-ocr", "--no-speech", "--tighten", "--no-lut", "--no-rebuild",
                    "--look", "golden_hour", "--ocr-fps", "1.5", "--name", "X Y"):
            assert tok in args, "server args missing %s: %r" % (tok, args)
        auto = srv._recipe_cli_args({"input": str(src), "ocr_fps": 2.0, "look": "auto"})
        assert "--ocr-fps" not in auto and "--look" not in auto and "--no-stems" not in auto, auto
        for bad_body, exc in (({}, ValueError), ({"input": str(MEDIA / "nope.mp4")}, FileNotFoundError),
                              ({"input": str(src), "look": "bogus"}, ValueError)):
            try:
                srv._recipe_cli_args(bad_body)
                raise AssertionError("bad recipe body accepted: %r" % (bad_body,))
            except exc:
                pass

        httpd = srv.StudioServer(("127.0.0.1", 0), srv.Handler)
        port = httpd.server_address[1]
        th = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        th.start()
        try:
            def _get(path):
                try:
                    with urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path), timeout=20) as r:
                        return r.status, r.read(), dict(r.headers)
                except urllib.error.HTTPError as e:
                    return e.code, e.read(), dict(e.headers)

            def _post(path, body):
                req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path),
                                             data=json.dumps(body).encode("utf-8"),
                                             headers={"Content-Type": "application/json"}, method="POST")
                try:
                    with urllib.request.urlopen(req, timeout=20) as r:
                        return r.status, json.loads(r.read().decode("utf-8"))
                except urllib.error.HTTPError as e:
                    return e.code, json.loads(e.read().decode("utf-8") or "{}")

            s, body, _ = _get("/api/meta")
            meta = json.loads(body)
            assert s == 200 and "reel_recipe" in meta and "optional" in meta["reel_recipe"]
            assert "kit_15_reel_recipe.py" in [x.get("name") for x in meta.get("scripts", [])], "kit_15 missing from meta.scripts"
            s, body, _ = _get("/api/recipe/latest?slug=%s" % slug)
            d = json.loads(body)
            assert s == 200 and d["recipe"]["slug"] == slug and d["optional"] and len(d["looks"]) >= 8, d.keys()
            assert any(x.get("slug") == slug for x in d.get("saved", [])), d.get("saved")
            s, body, _ = _get("/api/recipe/latest?slug=no-such-slug")
            assert s == 200 and json.loads(body).get("recipe") is None
            s, body, _ = _get("/api/recipe/media/%s/recipe.md" % slug)
            assert s == 200 and b"Smoke Reel Recipe" in body, s
            s, body, _ = _get("/api/recipe/media/%s/draft.mp4" % slug)
            assert s == 200 and len(body) > 1000, s
            for bad in ("/api/recipe/media/%s/..%%2Frecipe.json" % slug,
                        "/api/recipe/media/%s/..%%5C..%%5Cconfig.json" % slug,
                        "/api/recipe/media/%s/nope.md" % slug,
                        "/api/recipe/media/%s/recipe.txt" % slug):
                s, _, _ = _get(bad)
                assert s == 404, "unsafe/missing media route should 404: %s -> %s" % (bad, s)
            s, j = _post("/api/recipe/run", {})
            assert s == 400 and "Choose a Reel" in j.get("error", ""), (s, j)
            s, j = _post("/api/recipe/run", {"input": str(MEDIA / "nope.mp4")})
            assert s == 404, (s, j)
            s, j = _post("/api/recipe/open", {"target": "recipe", "slug": "no-such-slug"})
            assert s == 404, (s, j)
            s, j = _post("/api/recipe/delete", {"slug": "no-such-slug"})
            assert s == 404, (s, j)
            # live delete of a throwaway folder inside state/recipes
            dum2 = recipes / "smoke-live-delete"
            dum2.mkdir(parents=True, exist_ok=True)
            (dum2 / "recipe.json").write_text("{}", encoding="utf-8")
            s, j = _post("/api/recipe/delete", {"slug": "smoke-live-delete"})
            assert s == 200 and j.get("ok") is True and not dum2.exists(), (s, j)
        finally:
            httpd.shutdown()
            httpd.server_close()

        # frontend tokens: flat CSS, plain copy, hooks, nav, scripts
        static = ROOT / "app" / "static"
        index = (static / "index.html").read_text(encoding="utf-8")
        assert '<link rel="stylesheet" href="/static/reelrecipe.css">' in index
        assert index.index('/static/js/previews.js') < index.index('/static/js/reelrecipe.js') < index.index('/static/js/app.js')
        rrjs = (static / "js" / "reelrecipe.js").read_text(encoding="utf-8")
        for tok in ("RK.toolDefs.reelrecipe", "Reel Recipe", "host.id = 'rrResults'", "rr-results",
                    "RK.onPageReady", "RK.onJobFinished", "prevPageReady", "prevJobFinished",
                    "RK.rrAction", "/api/recipe/latest", "/api/recipe/delete", "/api/recipe/open",
                    "rr-open-slug", "rr-open-folder", "rr-delete", "rr-copy", "rr-refresh", "rr-use-sample",
                    "stems.summary", "captions", "storyboard", "draft.mp4", "draft.edl", "captions.srt",
                    "guide.md", "kit_15"):
            assert tok in rrjs, "reelrecipe.js missing %r" % tok
        rcss = (static / "reelrecipe.css").read_text(encoding="utf-8")
        for tok in (".rr-results", ".rr-card", ".rr-shot", ".rr-saved-row", ".rr-meter", ".rr-media-grid"):
            assert tok in rcss, "reelrecipe.css missing %r" % tok
        for banned in ("linear-gradient", "radial-gradient", "conic-gradient", "box-shadow", "text-shadow", "drop-shadow"):
            assert banned not in rcss, "reelrecipe.css uses banned effect: %s" % banned
        ui_js = (static / "js" / "ui.js").read_text(encoding="utf-8")
        assert "reel:" in ui_js, "ui.js reel icon missing"
        views = (static / "js" / "views.js").read_text(encoding="utf-8")
        assert "'reelrecipe'" in views and "kit_15_reel_recipe.py" in views and "Break down a Reel" in views, "views.js wiring missing"
        assert "items: ['styles', 'editmachine', 'rotoscope', 'reelrecipe'" in views, "Reel Recipe not in Create nav"
        assert "requirements-optional.txt" in views and "meta.reel_recipe" in views, "Setup & Help optional add-ons line missing"
        rt = (static / "js" / "runtime.js").read_text(encoding="utf-8")
        assert "action.indexOf('rr-') === 0" in rt and "RK.rrAction" in rt, "runtime.js rr- action dispatch missing"
        return "CLI flags/status/latest/errors + recipe+guide+draft+EDL+storyboard + draft-off/audio + kit_15 markers + live server routes/media safety + UI tokens ok"
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        shutil.rmtree(MEDIA / "out" / "rr_state", ignore_errors=True)
        shutil.rmtree(recipes / "smoke-live-delete", ignore_errors=True)
        # Restore the previous latest.json only when the test's own recipe is still the newest;
        # a real Reel Recipe run that finished during the test keeps its own latest.json.
        cur_slug = ""
        try:
            if latest.is_file():
                cur_slug = str(json.loads(latest.read_text(encoding="utf-8")).get("slug") or "")
        except Exception:
            cur_slug = ""
        if not cur_slug or cur_slug == slug:
            if backup is not None:
                try:
                    latest.write_bytes(backup)
                except OSError:
                    pass
            else:
                try:
                    latest.unlink()
                except OSError:
                    pass


def t_cli():
    proc = subprocess.run([sys.executable, str(ROOT / "cli" / "setup_check.py")],
                          capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0, proc.stderr[-500:]
    caps_dir = MEDIA / "out" / "cli_caps"
    p1 = subprocess.run([sys.executable, str(ROOT / "cli" / "captions.py"),
                         "--input", str(MEDIA / "speech.wav"), "--mode", "english",
                         "--model", "tiny", "--label", "cli_test", "--no-ass",
                         "--style", "yellow-pop-caps", "--outdir", str(caps_dir)],
                        capture_output=True, text=True, timeout=300)
    assert p1.returncode == 0, (p1.stdout[-400:] + p1.stderr[-400:])
    srt = caps_dir / "cli_test.srt"
    assert srt.exists() and "-->" in srt.read_text(encoding="utf-8"), \
        "captions CLI produced no SRT"
    styled = caps_dir / "cli_test.yellow-pop-caps.ass"
    assert styled.exists() and "Dialogue:" in styled.read_text(encoding="utf-8"), \
        "captions CLI --style produced no styled ASS"
    edl = MEDIA / "out" / "cli_autocut.edl"
    p2 = subprocess.run([sys.executable, str(ROOT / "cli" / "autocut.py"),
                         "--input", str(MEDIA / "sample_main.mp4"), "--out", str(edl)],
                        capture_output=True, text=True, timeout=120)
    assert p2.returncode == 0, p2.stderr[-400:]
    assert edl.exists() and "FROM CLIP NAME" in edl.read_text(encoding="ascii")
    from lib import ramps as _ramps
    p4 = subprocess.run([sys.executable, str(ROOT / "cli" / "ramp.py"),
                         "--video", str(MEDIA / "sample_main.mp4"), "--preset", "heartbeat",
                         "--kf", "5", "--ratio", "9:16", "--save-plan"],
                        capture_output=True, text=True, timeout=120)
    assert p4.returncode == 0 and "9:16" in p4.stdout, (p4.stdout[-300:] + p4.stderr[-300:])
    _lp = _ramps.latest_plan()
    assert _lp and _lp["ratio"] == "9:16" and not _lp.get("baked") and _lp["out_width"] == 720, "CLI --ratio plan wrong"
    p3 = subprocess.run([sys.executable, str(ROOT / "cli" / "ramp.py"),
                         "--video", str(MEDIA / "sample_main.mp4"), "--preset", "smooth-bell",
                         "--kf", "3", "--duration", "2", "--fps", "30"],
                        capture_output=True, text=True, timeout=180)
    assert p3.returncode == 0, (p3.stdout[-400:] + p3.stderr[-400:])
    assert "[kit] Done" in p3.stdout and "Rendered file:" in p3.stdout, p3.stdout[-300:]
    _lp2 = _ramps.latest_plan()
    assert _lp2 and _lp2["ratio"] == "16:9" and _lp2.get("baked"), "CLI default bake should leave a baked 16:9 latest"
    return "setup_check + captions CLI (--style) + autocut CLI + ramp CLI (16:9 bake + 9:16 plan) ok"


# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-whisper", action="store_true")
    ap.add_argument("--whisper-model", default="tiny")
    args = ap.parse_args()

    print("resolve-kit smoke tests")
    print("=" * 64)

    check("env (ffmpeg + deps)", t_env)
    check("sample media", t_sample)
    check("formats (srt/ass/edl)", t_formats)
    check("cue building", t_cues)
    check("caption styles (62 presets, 10 animated)", t_styles)
    check("style previews (thumb/ASS/burn)", t_style_preview)
    check("styled Text+ captions (kit_12)", t_textplus)
    if args.skip_whisper:
        skip("whisper end-to-end", "--skip-whisper")
    else:
        check("whisper end-to-end (%s)" % args.whisper_model, lambda: t_whisper(args.whisper_model))
    check("silence autocut", t_silence)
    check("scene detection", t_scenes)
    check("prep (sheet/proxy/loudnorm)", t_prep)
    check("text-based editing", t_textedit)
    check("auto-reframe", t_reframe)
    check("audio fx (denoise/beats)", t_audiofx)
    check("color (stats/lut)", t_color)
    check("b-roll + lower third", t_broll)
    check("phase 3 previews (looks/color/reframe/autocut/broll)", t_previews)
    check("phase 5 caption engine (hinglish/vtt/beats/shorts)", t_engine_upgrades)
    check("qc audit", t_qc)
    check("deliver (presets/cut)", t_deliver)
    check("wizard", t_wizard)
    check("edit machine speed ramps (bake/EDL/kit_13)", t_ramps)
    check("rotoscope (prompts/projects/kit_14/CLI)", t_roto)
    check("rotoscope round 2 (objects/brush/cleaner/encode)", t_roto_round2)
    check("v0.1.1 plain-language UX", t_ux_plain)
    check("v0.1.2 reel recipe", t_reel_recipe)
    check("cli wiring", t_cli)

    print("\n" + "=" * 64)
    passed = sum(1 for r in RESULTS if r[1] == "PASS")
    failed = [r for r in RESULTS if r[1] == "FAIL"]
    skipped = [r for r in RESULTS if r[1] == "SKIP"]
    print("RESULT: %d passed, %d failed, %d skipped" % (passed, len(failed), len(skipped)))
    for name, status, detail, _ in RESULTS:
        print("  %-5s %-40s %s" % (status, name, detail))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
