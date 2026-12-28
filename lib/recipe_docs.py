"""Reel Recipe - Markdown recipe + step-by-step Resolve guide writers."""

from __future__ import annotations

from typing import Any, Dict, List


def tc(sec: Any) -> str:
    """m:ss.s compact timestamp."""
    try:
        s = max(0.0, float(sec))
    except (TypeError, ValueError):
        s = 0.0
    m = int(s // 60)
    return "%d:%04.1f" % (m, s - m * 60)


def _pct(v: Any) -> str:
    try:
        return "%d%%" % int(round(float(v)))
    except (TypeError, ValueError):
        return "n/a"


def _look_name(recipe: Dict[str, Any]) -> str:
    c = recipe.get("color") or {}
    return str(c.get("look_name") or "")


def _status_line(label: str, status: str, note: str = "") -> str:
    words = {"done": "done", "skipped": "skipped", "unavailable": "not installed", "failed": "failed"}
    w = words.get(status, status or "skipped")
    return "- **%s:** %s%s" % (label, w, (" - " + note) if note else "")


def highlights(recipe: Dict[str, Any]) -> List[str]:
    """Plain-language takeaways shown on the page and at the top of the recipe."""
    out: List[str] = []
    info = recipe.get("input") or {}
    shots = recipe.get("shots") or []
    audio = recipe.get("audio") or {}
    color = recipe.get("color") or {}
    text = recipe.get("text") or {}
    draft = recipe.get("draft") or {}
    n = len(shots)
    if n <= 1:
        out.append("Single continuous shot - no cuts were detected, so the edit lives in the camera move, text and sound.")
    else:
        avg = float(info.get("duration") or 0) / float(n)
        if avg < 1.5:
            pace = "very fast, hyper-cut pacing"
        elif avg < 2.6:
            pace = "brisk Reel pacing"
        elif avg < 4.5:
            pace = "steady pacing"
        else:
            pace = "relaxed, long-take pacing"
        out.append("%d shots, average %.1fs each - %s." % (n, avg, pace))
    talk = [s for s in shots if s.get("kind") in ("talking_head", "presenter")]
    broll = [s for s in shots if s.get("is_broll")]
    if talk or broll:
        bits = []
        if talk:
            bits.append("%d talking-head shot%s" % (len(talk), "" if len(talk) == 1 else "s"))
        if broll:
            bits.append("%d b-roll shot%s" % (len(broll), "" if len(broll) == 1 else "s"))
        out.append("Structure: " + " + ".join(bits) + ".")
    bs = audio.get("beat_sync") or {}
    bpm = audio.get("bpm")
    music = audio.get("music") or {}
    if bpm and music.get("present", True) and bs.get("cut_on_beat_pct") is not None and n > 1:
        out.append("Music runs at about %.0f BPM (%s); %d of %d cuts land on the beat (%s)." % (
            float(bpm), str(audio.get("tempo_label") or "steady").lower(), int(bs.get("cuts_on_beat") or 0),
            n - 1, _pct(bs.get("cut_on_beat_pct"))))
    elif bpm and music.get("present", True):
        out.append("Music runs at about %.0f BPM (%s)." % (float(bpm), str(audio.get("tempo_label") or "steady").lower()))
    elif audio.get("has_audio") and (audio.get("stems") or {}).get("status") == "done":
        out.append("No music bed detected - the audio is voice only (or almost).")
    speech = audio.get("speech") or {}
    if speech.get("status") == "done":
        if int(speech.get("words") or 0) > 0:
            lang = _lang_name(speech.get("language"))
            out.append("Speech covers about %s of the reel (%d words%s)." % (
                _pct(speech.get("coverage_pct")), int(speech.get("words") or 0),
                (", language: " + lang) if lang else ""))
        else:
            out.append("No speech detected - this reel is music-led or text-led.")
    elif speech.get("status") == "unavailable":
        out.append("Speech was not transcribed: " + str(speech.get("note") or "no speech model available."))
    loud = audio.get("loudness") or {}
    if audio.get("has_audio") and loud.get("target_note"):
        out.append("Audio: " + str(loud.get("target_note")))
    elif audio.get("has_audio") is False:
        out.append("This reel has no audio track - silent b-roll or text-led.")
    if color.get("look_id"):
        if int(color.get("match_pct") or 0) >= 50:
            out.append("Closest built-in Look: %s (%s match) - %s." % (
                color.get("look_name"), _pct(color.get("match_pct")), str(color.get("look_note") or "").rstrip(".")))
        else:
            out.append("No bundled Look matches closely (best: %s at %s) - the reel's grade is fairly distinctive." % (
                color.get("look_name"), _pct(color.get("match_pct"))))
    caps = (text.get("captions") or {})
    if caps.get("detected"):
        out.append("On-screen captions look like the Style Studio style \"%s\" (%s match)." % (
            caps.get("style_name"), _pct(caps.get("match_pct"))))
    tracks = text.get("tracks") or []
    if tracks:
        roles: Dict[str, int] = {}
        for tr in tracks:
            roles[tr.get("role_label") or tr.get("role") or "text"] = roles.get(tr.get("role_label") or tr.get("role") or "text", 0) + 1
        out.append("On-screen text: %d track%s (%s)." % (
            len(tracks), "" if len(tracks) == 1 else "s",
            ", ".join("%d x %s" % (v, k.lower()) for k, v in sorted(roles.items(), key=lambda kv: -kv[1]))))
    elif text.get("ocr_status") == "unavailable":
        out.append("On-screen text was not read because RapidOCR is not installed.")
    ramps = recipe.get("ramps") or []
    if ramps:
        out.append("%d speed-ramp moment%s spotted in the motion profile." % (len(ramps), "" if len(ramps) == 1 else "s"))
    sfx = audio.get("sfx") or []
    if sfx:
        out.append("%d likely sound-effect hit%s away from the beat grid." % (len(sfx), "" if len(sfx) == 1 else "s"))
    if draft.get("ok"):
        out.append(str(draft.get("summary") or "Draft rebuilt: draft.mp4 + draft.edl are ready."))
    elif draft.get("note"):
        out.append("Draft not rebuilt: " + str(draft.get("note")))
    return out


_LANG_NAMES = {
    "en": "English", "hi": "Hindi", "pa": "Punjabi", "ur": "Urdu", "bn": "Bengali", "ta": "Tamil",
    "te": "Telugu", "mr": "Marathi", "gu": "Gujarati", "kn": "Kannada", "ml": "Malayalam", "es": "Spanish",
    "fr": "French", "de": "German", "it": "Italian", "pt": "Portuguese", "ru": "Russian", "ar": "Arabic",
    "ja": "Japanese", "ko": "Korean", "zh": "Chinese", "id": "Indonesian", "tr": "Turkish", "nl": "Dutch",
}


def _lang_name(code: Any) -> str:
    c = str(code or "").strip().lower()
    if not c:
        return ""
    return _LANG_NAMES.get(c, c.upper())


# --------------------------------------------------------------------------
# recipe.md
# --------------------------------------------------------------------------

def render_recipe_md(recipe: Dict[str, Any]) -> str:
    info = recipe.get("input") or {}
    audio = recipe.get("audio") or {}
    color = recipe.get("color") or {}
    text = recipe.get("text") or {}
    draft = recipe.get("draft") or {}
    shots = recipe.get("shots") or []
    L: List[str] = []
    A = L.append
    A("# Reel Recipe - %s" % recipe.get("name"))
    A("")
    A("Source: `%s` | %s x %s (%s %s) | %s fps | %ss | %s MB | %s" % (
        info.get("name"), info.get("width"), info.get("height"), info.get("aspect"), info.get("orientation"),
        info.get("fps"), info.get("duration"), info.get("size_mb", "?"),
        ("audio: %s %d ch" % (info.get("audio_codec") or "yes", int(info.get("audio_channels") or 0))) if info.get("has_audio") else "no audio track"))
    A("")
    A("Made %s by Reel Recipe (ResolveKit) - everything ran on this PC." % recipe.get("created_local"))
    A("")
    A("## In one minute")
    A("")
    for h in recipe.get("highlights") or highlights(recipe):
        A("- " + h)
    A("")
    A("## What's inside")
    A("")
    A("| Item | Result |")
    A("| --- | --- |")
    A("| Shots | %d (average %.1fs) |" % (len(shots), float(info.get("duration") or 0) / max(1, len(shots))))
    A("| Transitions | %d cut%s, %d dissolve%s%s |" % (
        sum(1 for s in shots[1:] if s.get("transition_in") != "dissolve"),
        "" if sum(1 for s in shots[1:] if s.get("transition_in") != "dissolve") == 1 else "s",
        sum(1 for s in shots[1:] if s.get("transition_in") == "dissolve"),
        "" if sum(1 for s in shots[1:] if s.get("transition_in") == "dissolve") == 1 else "s",
        (", fade in %.1fs" % float(recipe.get("transitions", {}).get("fade_in") or 0)) if (recipe.get("transitions") or {}).get("fade_in") else ""))
    if audio.get("has_audio"):
        sound_bits = [
            ("about %.0f BPM (%s)" % (audio["bpm"], audio.get("tempo_label")) if audio.get("bpm") else ""),
            ("%s LUFS" % audio["loudness"]["lufs"] if (audio.get("loudness") or {}).get("lufs") is not None else ""),
            ("speech: %d words" % int((audio.get("speech") or {}).get("words") or 0) if (audio.get("speech") or {}).get("status") == "done" else ""),
            ("stems: %s" % (audio.get("stems") or {}).get("status", "skipped")),
        ]
        A("| Sound | %s |" % (", ".join(x for x in sound_bits if x) or "audio present"))
    else:
        A("| Sound | No audio track |")
    if color.get("look_id"):
        A("| Colour | closest Look: %s (%s) |" % (color.get("look_name"), _pct(color.get("match_pct"))))
    else:
        A("| Colour | no look matched |")
    caps = text.get("captions") or {}
    if caps.get("detected"):
        A("| Captions | style guess: %s (%s) |" % (caps.get("style_name"), _pct(caps.get("match_pct"))))
    else:
        A("| On-screen text | %d track%s |" % (len(text.get("tracks") or []), "" if len(text.get("tracks") or []) == 1 else "s"))
    A("| Draft | %s |" % (("`draft.mp4` + `draft.edl` (%.1fs)" % float(draft.get("duration") or 0)) if draft.get("ok") else (draft.get("note") or "not rebuilt")))
    A("")

    # ---- Shot list ----
    A("## Shot list")
    A("")
    if shots:
        A("| # | Start | Length | Type | Camera / motion | Transition in | Notes |")
        A("| --- | --- | --- | --- | --- | --- | --- |")
        for s in shots:
            notes: List[str] = []
            if (s.get("face") or {}).get("label"):
                notes.append(str(s["face"]["label"]))
            if s.get("ramp"):
                notes.append("ramp: " + str(s["ramp"].get("label")))
            if (s.get("framing") or {}).get("bars") not in (None, "", "none"):
                notes.append("black bars")
            A("| %d | %s | %.1fs | %s | %s | %s | %s |" % (
                int(s.get("index") or 0), tc(s.get("start")), float(s.get("duration") or 0),
                s.get("kind_label") or s.get("kind") or "", (s.get("motion") or {}).get("label") or "",
                {"start": "start", "cut": "hard cut", "dissolve": "dissolve"}.get(s.get("transition_in"), s.get("transition_in") or ""),
                "; ".join(notes)))
    else:
        A("No shots were detected.")
    A("")
    if recipe.get("storyboard") or (recipe.get("files") or {}).get("storyboard"):
        A("Storyboard sheet: `%s` (shot thumbnails with numbers and start times)." % ((recipe.get("files") or {}).get("storyboard") or "storyboard.jpg"))
        A("")
    A("## Cuts & transitions")
    A("")
    tr = recipe.get("transitions") or {}
    if len(shots) > 1:
        A("Cut points (seconds): " + ", ".join("%.2f" % float(s.get("start") or 0) for s in shots[1:]))
        A("")
        bs = audio.get("beat_sync") or {}
        if bs.get("cut_on_beat_pct") is None:
            A("Beat check: no music beat grid was available, so cut timing was not scored.")
            A("")
        elif bs.get("cut_on_beat") is not None:
            marks = []
            for s in shots[1:]:
                hit = None
                for i, c in enumerate(shots[1:]):
                    if c is s and i < len(bs.get("cut_on_beat") or []):
                        hit = bs["cut_on_beat"][i]
                marks.append("%.2f (%s)" % (float(s.get("start") or 0), "on beat" if hit else "off beat"))
            A("Beat check: " + ", ".join(marks) + ". Overall %s of cuts sit within 0.12s of a beat." % _pct(bs.get("cut_on_beat_pct")))
            A("")
        dissolves = tr.get("dissolves") or []
        if dissolves:
            A("Dissolves detected around: " + ", ".join("%.2f" % float(d.get("t") or 0) for d in dissolves) + "s.")
            A("The draft uses clean hard cuts so the timing stays exact - recreate these as 0.4-0.6s Cross Dissolves in Resolve.")
            A("")
    else:
        A("No cuts detected - this is one continuous shot.")
        A("")
    if tr.get("fade_in") or tr.get("fade_out") or tr.get("fade_throughs"):
        A("Fades: " + ", ".join(x for x in [
            ("fade in %.1fs" % float(tr["fade_in"])) if tr.get("fade_in") else "",
            ("fade out %.1fs" % float(tr["fade_out"])) if tr.get("fade_out") else "",
            ("fade through black at %ss" % ", ".join("%.1f" % float(d.get("t") or 0) for d in tr.get("fade_throughs") or [])) if tr.get("fade_throughs") else "",
        ] if x) + ".")
        A("")

    # ---- Audio ----
    A("## Audio & sound")
    A("")
    if not audio.get("has_audio"):
        A("This reel has no audio track. Audio, stems, SFX and speech were skipped.")
        A("")
    else:
        loud = audio.get("loudness") or {}
        A("- **Loudness:** %s LUFS integrated%s - %s" % (
            loud.get("lufs") if loud.get("lufs") is not None else "not measured",
            (", true peak %s dBTP" % loud.get("true_peak_db")) if loud.get("true_peak_db") is not None else "",
            loud.get("target_note") or ""))
        if audio.get("bpm"):
            A("- **Music:** %s (about %.0f BPM)." % (
                (audio.get("music") or {}).get("summary") or "beat detected", float(audio["bpm"])))
        else:
            A("- **Music:** " + str((audio.get("music") or {}).get("summary") or "no clear beat grid"))
        A("")
        stems = audio.get("stems") or {}
        A("### Stems (Demucs)")
        A("")
        if stems.get("status") == "done" and stems.get("tracks"):
            A(str(stems.get("summary") or "") + (" " + str(stems.get("feel")) if stems.get("feel") else ""))
            A("")
            A("| Stem | Energy share | Level | File | What it is |")
            A("| --- | --- | --- | --- | --- |")
            for t in stems.get("tracks") or []:
                A("| %s | %d%% | %s dB | `%s` | %s |" % (
                    t.get("name"), int(t.get("share_pct") or 0), t.get("energy_db"),
                    t.get("file") or t.get("path") or "", t.get("note") or ""))
            A("")
            if stems.get("bpm_drums"):
                A("Drum-stem tempo check: about %.0f BPM." % float(stems["bpm_drums"]))
                A("")
        else:
            A(str(stems.get("note") or "Stems were skipped."))
            A("")
        A("### Sound effects (guesses)")
        A("")
        sfx = audio.get("sfx") or []
        if sfx:
            A(str(audio.get("sfx_note") or ""))
            A("")
            A("| Time | Guess | Note |")
            A("| --- | --- | --- |")
            for f in sfx:
                A("| %s | %s | %s |" % (tc(f.get("t")), f.get("label"), f.get("note") or ""))
        else:
            A(str(audio.get("sfx_note") or "No obvious standalone SFX hits found."))
        A("")
        A("### Speech")
        A("")
        speech = audio.get("speech") or {}
        if speech.get("status") == "done":
            A("- Model: faster-whisper `%s` (already cached locally)%s" % (
                speech.get("model") or "", (", language: %s" % speech.get("language")) if speech.get("language") else ""))
            A("- Words: %d - speech covers about %s of the reel." % (int(speech.get("words") or 0), _pct(speech.get("coverage_pct"))))
            if speech.get("note"):
                A("- " + str(speech["note"]))
            segs = speech.get("segments") or []
            if segs:
                A("")
                A("| Time | What is said |")
                A("| --- | --- |")
                for seg in segs[:80]:
                    A("| %s - %s | %s |" % (tc(seg.get("start")), tc(seg.get("end")), str(seg.get("text") or "").replace("|", "/")))
            if speech.get("transcript"):
                A("")
                A("**Transcript:** " + str(speech["transcript"]))
        else:
            A(str(speech.get("note") or "Speech was skipped."))
        A("")

    # ---- Colour ----
    A("## Colour & look")
    A("")
    if color.get("ok"):
        A("- **What it looks like:** " + str(color.get("summary") or "") + ".")
        if color.get("look_id"):
            A("- **Closest built-in Look:** %s - %s match (%s confidence). It gives %s." % (
                color.get("look_name"), _pct(color.get("match_pct")), color.get("confidence"), str(color.get("look_note") or "").rstrip(".")))
            if color.get("match_pct", 0) < 58:
                A("- Treat the Look as a starting point only - the reel's grade is quite different from every bundled Look.")
            alt = color.get("alternatives") or []
            if alt:
                A("- Other close Looks: " + ", ".join("%s (%s)" % (a.get("name"), _pct(a.get("match_pct"))) for a in alt) + ".")
        pal = color.get("palette") or []
        if pal:
            A("- **Palette:** " + ", ".join("%s `%s` (%d%%)" % (p.get("name"), p.get("hex"), int(round(float(p.get("weight") or 0) * 100))) for p in pal) + ".")
        adj = color.get("adjustments") or []
        if adj:
            A("- **Tweaks after applying the Look:**")
            for a in adj:
                A("  - " + str(a))
        stats = color.get("stats") or {}
        if stats:
            A("- **Measured:** brightness %.2f, saturation %.2f, contrast %.2f, warmth %+.2f, black lift %.2f, highlight level %.2f." % (
                float(stats.get("brightness") or 0), float(stats.get("saturation") or 0), float(stats.get("contrast") or 0),
                float(stats.get("warmth") or 0), float(stats.get("black_lift") or 0), float(stats.get("white_point") or 0)))
        cshots = color.get("shots") or []
        if len(cshots) > 1:
            A("")
            A("| Shot | Brightness | Saturation | Contrast | Warmth | Black lift |")
            A("| --- | --- | --- | --- | --- | --- |")
            for cs in cshots:
                A("| %d | %.2f | %.2f | %.2f | %+.2f | %.2f |" % (
                    int(cs.get("shot") or 0), float(cs.get("brightness") or 0), float(cs.get("saturation") or 0),
                    float(cs.get("contrast") or 0), float(cs.get("warmth") or 0), float(cs.get("black_lift") or 0)))
    else:
        A(str(color.get("note") or "Colour analysis was not available."))
    A("")

    # ---- Text & captions ----
    A("## On-screen text & captions")
    A("")
    if text.get("ocr_status") != "done":
        A(str(text.get("note") or "On-screen text was not read."))
        A("")
    else:
        A("Text appears on screen for about %.1fs (%s of the reel). %d text track%s found." % (
            float(text.get("text_seconds") or 0), _pct(text.get("text_share_pct")), len(text.get("tracks") or []),
            "" if len(text.get("tracks") or []) == 1 else "s"))
        A("")
        tracks = text.get("tracks") or []
        if tracks:
            A("| # | Start | End | Role | Position | Colours | Text |")
            A("| --- | --- | --- | --- | --- | --- | --- |")
            for tr in tracks:
                sample = " / ".join((tr.get("texts") or [tr.get("text") or ""])[:3])
                if len(sample) > 80:
                    sample = sample[:77] + "..."
                A("| %d | %s | %s | %s | %s (%d%%) | %s | %s |" % (
                    int(tr.get("index") or 0), tc(tr.get("start")), tc(tr.get("end")), tr.get("role_label") or tr.get("role"),
                    str(tr.get("position") or "").title(), int(round(float(tr.get("y_center_pct") or 0))),
                    ", ".join(tr.get("colors") or []) or "-", sample.replace("|", "/"))) 
            A("")
        caps = text.get("captions") or {}
        if caps.get("detected"):
            A("### Caption style guess")
            A("")
            A("**%s** (%s) - %s match, %s confidence. %s" % (
                caps.get("style_name"), caps.get("style_category"), _pct(caps.get("match_pct")), caps.get("confidence"), caps.get("style_blurb") or ""))
            A("")
            feat = caps.get("features") or {}
            if feat:
                A("Why: %s layout, %s anchor, %s, %s colours (%s), about %.1f text changes per second, %.1f words per cue." % (
                    feat.get("layout"), feat.get("anchor"), "ALL CAPS" if feat.get("upper") else "mixed case",
                    "boxed" if feat.get("box_bg") else "no box background", ", ".join(feat.get("colors") or []) or "n/a",
                    float(feat.get("changes_per_sec") or 0), float(feat.get("words_per_cue") or 0)))
                A("")
            alt = caps.get("alternatives") or []
            if alt:
                A("Other close styles: " + ", ".join("%s (%s)" % (a.get("name"), _pct(a.get("match_pct"))) for a in alt) + ".")
                A("")
            A("Use it in ResolveKit: open **Captions** (or **Style Studio**) and pick **%s**; the style ID is `%s`." % (
                caps.get("style_name"), caps.get("style_id")))
            A("")
        else:
            A("No repeated caption style was found in the on-screen text.")
            A("")
        cf = recipe.get("captions_file") or {}
        if cf.get("file"):
            A("Caption file: `%s` (%d cues, built from %s)." % (cf.get("file"), int(cf.get("cues") or 0),
                                                                  "the on-screen captions" if cf.get("source") == "ocr" else "the speech transcript"))
            A("")

    # ---- Motion / ramps ----
    A("## Motion & speed ramps")
    A("")
    if shots:
        A("| Shot | Motion | Avg speed | Peak | Push / pull | Face |")
        A("| --- | --- | --- | --- | --- | --- |")
        for s in shots:
            m = s.get("motion") or {}
            rad = float(m.get("radial") or 0)
            A("| %d | %s | %.2f | %.2f | %s | %s |" % (
                int(s.get("index") or 0), m.get("label") or "", float(m.get("avg") or 0), float(m.get("peak") or 0),
                ("push in" if rad > 0.22 else ("pull out" if rad < -0.22 else "none")),
                (s.get("face") or {}).get("label") or "No face"))
        A("")
        A("Motion scores are relative units (share of frame width moved per sample) - compare shots to each other rather than reading them as km/h.")
        A("")
    ramps = recipe.get("ramps") or []
    if ramps:
        A("| Shot | Window | Guess | Fast around | Slow around | Ratio | Confidence |")
        A("| --- | --- | --- | --- | --- | --- | --- |")
        for r in ramps:
            w = r.get("window") or [0, 0]
            A("| %d | %s - %s | %s | %s | %s | %.1fx | %s |" % (
                int(r.get("shot") or 0), tc(w[0]), tc(w[1]), r.get("label"), tc(r.get("t_fast")), tc(r.get("t_slow")),
                float(r.get("ratio") or 0), r.get("confidence")))
        A("")
        for r in ramps:
            A("- Shot %d: %s" % (int(r.get("shot") or 0), r.get("note") or ""))
    else:
        A("No clear speed-ramp pattern was found inside a shot (all shots move at a fairly steady pace).")
    A("")

    # ---- Overlays & framing ----
    A("## Overlays & framing")
    A("")
    framed = [s for s in shots if (s.get("framing") or {}).get("bars") not in (None, "", "none")]
    if text.get("tracks"):
        for tr in text.get("tracks") or []:
            A("- **%s** (%s - %s, %s): %s" % (tr.get("role_label"), tc(tr.get("start")), tc(tr.get("end")),
                                                str(tr.get("position") or ""), " / ".join((tr.get("texts") or [tr.get("text") or ""])[:4])[:120]))
        A("")
    elif text.get("ocr_status") == "unavailable":
        A("- On-screen text was not scanned (RapidOCR not installed).")
    if framed:
        for s in framed:
            A("- Shot %d: %s" % (int(s.get("index") or 0), (s.get("framing") or {}).get("note") or "black bars"))
    else:
        A("- No letterbox or pillarbox bars were detected.")
    A("")

    # ---- Rebuild pack ----
    A("## Rebuild pack")
    A("")
    if draft.get("ok"):
        A("- **Draft video:** `draft.mp4` - %.1fs, %s" % (float(draft.get("duration") or 0), draft.get("summary") or ""))
        A("- **EDL:** `draft.edl` - %d event%s in CMX 3600 format (video track V1, source clip `%s`)." % (
            len(draft.get("segments") or []), "" if len(draft.get("segments") or []) == 1 else "s", info.get("name")))
    else:
        A("- Draft not built: " + str(draft.get("note") or "not requested"))
    files = recipe.get("files") or {}
    A("- **Files in this folder:** `recipe.json`, `recipe.md`, `guide.md`" + "".join(
        ", `%s`" % f for f in [files.get("draft"), files.get("edl"), files.get("srt"), files.get("storyboard")] if f) +
      (", `stems/`" if files.get("stems") else "") + ", `thumbs/`")
    A("")
    A("## Guesses and limits")
    A("")
    A("- Shots, cuts, faces, motion and colour stats are measured from pixels - treat them as reliable starting points.")
    A("- The Look match, caption style match, speed-ramp guesses, SFX guesses and shot types are best guesses from rules, not certainties.")
    A("- Nothing was uploaded. Speech used a model already on this PC; Demucs / RapidOCR were optional.")
    notes = recipe.get("notes") or []
    if notes:
        A("")
        A("### Run notes")
        A("")
        for n in notes:
            A("- " + str(n))
    A("")
    return "\n".join(L)


# --------------------------------------------------------------------------
# guide.md
# --------------------------------------------------------------------------

def render_guide_md(recipe: Dict[str, Any]) -> str:
    info = recipe.get("input") or {}
    audio = recipe.get("audio") or {}
    color = recipe.get("color") or {}
    text = recipe.get("text") or {}
    draft = recipe.get("draft") or {}
    shots = recipe.get("shots") or []
    files = recipe.get("files") or {}
    name = recipe.get("name")
    L: List[str] = []
    A = L.append
    A("# How to rebuild \"%s\" in DaVinci Resolve 21 (free)" % name)
    A("")
    A("A step-by-step guide based on the Reel Recipe breakdown. Every step says what was found, then exactly what to do. Approximate time: 20-40 minutes.")
    A("")
    A("## Before you start")
    A("")
    A("- Source reel: `%s` (%s x %s, %s fps, %ss, %s)." % (
        info.get("name"), info.get("width"), info.get("height"), info.get("fps"), info.get("duration"),
        "with audio" if info.get("has_audio") else "no audio"))
    A("- Recipe folder: `%s` - keep it open while you work." % (recipe.get("dir") or files.get("dir") or "state\\recipes\\%s" % recipe.get("slug")))
    if draft.get("ok"):
        A("- Fast start: `draft.mp4` is a ready-cut reference (%ss) and `draft.edl` is the same cut as an edit list." % draft.get("duration"))
    A("- Resolve 21 free is open with a project you can use (the Reel Recipe script needs Resolve running).")
    A("")
    A("## Step 1 - Bring the cut into Resolve")
    A("")
    A("Pick the route that suits you:")
    A("")
    if draft.get("ok"):
        A("1. **One-click route:** in Resolve open **Workspace > Scripts > Reel Recipe (kit_15)**. The script reads this recipe, imports `draft.mp4` (if you want an editable version, import the source instead), builds a timeline, and adds coloured markers for every cut, b-roll shot, caption block, SFX hit and speed ramp. Markers are guidance - the actual edit is still yours to refine.")
        A("2. **Draft route:** drag `draft.mp4` into the Media Pool and onto a new 9:16/16:9 timeline. Use it as a reference track above your source clip.")
        A("3. **EDL route:** Media Pool > right-click > Timelines > Import > Timeline... choose `draft.edl`. Link media to `%s` if Resolve asks. Resolve only imports the cuts, not transitions or markers." % info.get("name"))
    else:
        A("1. Drag `%s` into the Media Pool and create a new timeline that matches it (%s x %s, %s fps)." % (info.get("name"), info.get("width"), info.get("height"), info.get("fps")))
        A("2. In **Workspace > Scripts > Reel Recipe (kit_15)**, run the script to import the source and add markers for every cut and overlay.")
    A("")
    A("If **Reel Recipe (kit_15)** is not listed in the Scripts menu, open ResolveKit > **Resolve menu scripts** and press **Install scripts** (keep the ResolveKit folder where it is).")
    A("")

    # Step 2 - cuts
    A("## Step 2 - Cut to the shot list")
    A("")
    if len(shots) > 1:
        A("The reel has **%d shots** and **%d cuts**. Place the playhead at each cut time, press **Ctrl+B** (Blade), then delete what you do not want - or use **Shift+]** / **Ctrl+T** trimming to match the lengths below." % (len(shots), len(shots) - 1))
        A("")
        A("| Shot | Source in | Source out | Length | Keep this | Transition in |")
        A("| --- | --- | --- | --- | --- | --- |")
        for s in shots:
            A("| %d | %s | %s | %.1fs | %s | %s |" % (
                int(s.get("index") or 0), tc(s.get("start")), tc(s.get("end")), float(s.get("duration") or 0),
                s.get("kind_label") or "", s.get("transition_in") or "cut"))
        A("")
        bs = audio.get("beat_sync") or {}
        if bs.get("cut_on_beat") and any(bs.get("cut_on_beat") or []):
            hits = [s for s, hit in zip(shots[1:], bs["cut_on_beat"]) if hit]
            misses = [s for s, hit in zip(shots[1:], bs["cut_on_beat"]) if not hit]
            if hits:
                A("- Cuts that already land on a beat (keep them there): " + ", ".join(tc(s.get("start")) for s in hits) + ".")
            if misses:
                A("- Cuts slightly off the beat (nudge by up to 3 frames if the music feels loose): " + ", ".join(tc(s.get("start")) for s in misses) + ".")
        for d in (recipe.get("transitions") or {}).get("dissolves") or []:
            A("- Around %s there is a **dissolve**, not a hard cut - put the playhead there, select both clips and press **Ctrl+T** (or drag the edit point over a few frames) to make a 0.4-0.6s Cross Dissolve." % tc(d.get("t")))
        tr = recipe.get("transitions") or {}
        if tr.get("fade_in") or tr.get("fade_out"):
            A("- Fades: %s. Add them in the Effects library > Video Transitions > Dissolve > **Cross Dissolve** at the start/end, or on the clip's Inspector > Video > Fade." % ", ".join(x for x in [
                ("fade in %.1fs" % float(tr["fade_in"])) if tr.get("fade_in") else "",
                ("fade out %.1fs" % float(tr["fade_out"])) if tr.get("fade_out") else ""] if x))
        A("")
    else:
        A("No cuts were detected - keep the shot continuous. If the middle feels slow, blade at the points where motion changes (see Step 4).")
        A("")

    # Step 3 - structure / b-roll
    A("## Step 3 - Structure: talking head vs b-roll")
    A("")
    talk = [s for s in shots if s.get("kind") in ("talking_head", "presenter")]
    broll = [s for s in shots if s.get("is_broll")]
    if talk:
        A("- **On-camera / talking shots:** " + ", ".join("shot %d (%s - %s)" % (int(s["index"]), tc(s.get("start")), tc(s.get("end"))) for s in talk) + ".")
    if broll:
        A("- **B-roll / cutaway shots:** " + ", ".join("shot %d (%s - %s, %s)" % (int(s["index"]), tc(s.get("start")), tc(s.get("end")), (s.get("motion") or {}).get("label") or "") for s in broll) + ".")
        A("- Keep b-roll on V2 above the talking track if you shoot extra coverage: cut away from the face while the sentence continues, then return on a new thought. The marker list from kit_15 labels each shot's type.")
    if not talk and not broll:
        A("- No people were detected - this is a visuals-led reel. Keep the strongest 3-5 shots and match their lengths to the beat.")
    A("")

    # Step 4 - motion & ramps
    A("## Step 4 - Speed ramps & motion")
    A("")
    ramps = recipe.get("ramps") or []
    if ramps:
        for r in ramps:
            w = r.get("window") or [0, 0]
            A("- **Shot %d (%s - %s): %s.** Fast around %s, slow around %s (about %.1fx faster). %s" % (
                int(r.get("shot") or 0), tc(w[0]), tc(w[1]), r.get("label"), tc(r.get("t_fast")), tc(r.get("t_slow")),
                float(r.get("ratio") or 0), r.get("note") or ""))
        A("")
        A("How to do it in Resolve free: right-click the clip > **Retime Controls** (Ctrl+R). Set the overall speed to 100%, put the playhead at the slow point and click the speed control to add a speed point (set it to about 35-50%), then add a second point at the fast section (150-300%). Drag the points to line up with the times above. Tick **Ripple** only if you want the timeline to shrink.")
        A("")
    else:
        A("No clear speed-ramp pattern was found - the clips run at a steady pace. Leave speeds at 100% unless a moment feels slow; in that case add one speed point (Ctrl+R) where the action starts and drop to 50-70% through the peak of the motion.")
        A("")
    A("Motion cheat-sheet: " + "; ".join("shot %d: %s" % (int(s["index"]), (s.get("motion") or {}).get("label") or "") for s in shots) + ".")
    A("")

    # Step 5 - colour
    A("## Step 5 - Colour and look")
    A("")
    if color.get("ok"):
        A("- The footage reads as: **%s**." % color.get("summary"))
        if color.get("look_id"):
            A("- Closest ResolveKit Look: **%s** (%s match, %s confidence)." % (color.get("look_name"), _pct(color.get("match_pct")), color.get("confidence")))
            A("- How to apply: in the Color page add a serial node, open **Effects > ResolveFX Color > LUT** (or right-click the clip in the Media Pool > **LUT**), and choose ResolveKit's `luts\\%s.cube` from the folder you unzipped ResolveKit into. The same Look is already baked into `draft.mp4` if you started from the draft." % color.get("look_id"))
            A("- Built-in alternative: OpenFX **Color Space Transform** or the **Primaries** wheels can get close - warm highlights and cool shadows for teal & orange, or dial saturation -20 and lift the shadows for faded film. The bundled `.cube` file is faster and matches the ResolveKit previews exactly.")
            if color.get("adjustments"):
                A("- Then apply these small tweaks:")
                for a in color.get("adjustments") or []:
                    A("  - " + str(a))
        else:
            A("- No Look matched - start from a balanced node (correct exposure and white balance) before styling.")
        pal = color.get("palette") or []
        if pal:
            A("- Dominant colours (use for text, graphics and background fills): " + ", ".join("%s `%s`" % (p.get("name"), p.get("hex")) for p in pal) + ".")
        cs = color.get("shots") or []
        if len(cs) > 1:
            warm = [c for c in cs if float(c.get("warmth") or 0) > 0.06]
            cool = [c for c in cs if float(c.get("warmth") or 0) < -0.06]
            if warm and cool:
                A("- Shot matching: shots %s are warm, shots %s are cool. Push the cooler shots +150-300K toward warm (or the warm ones cooler) so the sequence matches." % (
                    ", ".join(str(int(c["shot"])) for c in warm), ", ".join(str(int(c["shot"])) for c in cool)))
    else:
        A("Colour analysis was not available for this run.")
    A("")

    # Step 6 - audio
    A("## Step 6 - Audio: music, stems, speech and SFX")
    A("")
    if not audio.get("has_audio"):
        A("The source has no audio track. Add music from Resolve's **Fairlight** sound library or your own licensed track; cut on its beat using the shot list above. Target about -14 LUFS for social platforms.")
    else:
        loud = audio.get("loudness") or {}
        if loud.get("lufs") is not None:
            A("- **Loudness now:** %.1f LUFS (peak %s dBTP). %s" % (float(loud["lufs"]), loud.get("true_peak_db"), loud.get("target_note") or ""))
            A("- In Resolve open the **Fairlight** page > Index Tray > **Loudness** meter, or put **Fairlight FX > Loudness Meter** on the Fairlight track; mix to about **-14 LUFS integrated** with true peak below -1 dBTP for Instagram, TikTok and YouTube Shorts.")
        if audio.get("bpm"):
            A("- **Music feel:** %s at about %.0f BPM (%s)." % ((audio.get("music") or {}).get("summary") or "", float(audio["bpm"]), audio.get("tempo_label")))
        stems = audio.get("stems") or {}
        if stems.get("status") == "done" and stems.get("tracks"):
            A("- **Stems** were separated into `%s`:" % (files.get("stems_dir") or "stems/"))
            for t in stems.get("tracks") or []:
                A("  - `%s` - %s, about %d%% of the energy, %s dB. %s" % (t.get("file") or "", t.get("name"), int(t.get("share_pct") or 0), t.get("energy_db"), t.get("note") or ""))
            A("- How to use them: drag the stem WAVs from `%s` into the Media Pool and stack them on audio tracks A1-A4 (muted in the mix, or used to rebuild). With a music bed you can duck it under the vocals by about 6-9 dB using a **Compressor** side-chained to the voice stem, or keyframe the music track's volume (`T` on the Fairlight timeline) between -9 dB under speech and 0 dB in the gaps. `other.wav` + `bass.wav` together are effectively the instrumental." % (files.get("stems_dir") or "stems"))
            if stems.get("feel"):
                A("- The mix feels like: **%s**" % stems["feel"])
        else:
            A("- Stems: " + str(stems.get("note") or "not available"))
        sfx = audio.get("sfx") or []
        if sfx:
            A("- **Likely SFX hits** (guesses - listen before copying):")
            for f in sfx:
                A("  - %s - %s. %s" % (tc(f.get("t")), f.get("label"), f.get("note") or ""))
            A("- In Resolve open **Effects > Fairlight FX** (or your own SFX library) and place a whoosh/riser/impact on a higher audio track at these times. Cut whooshes so they END on a cut; impacts land ON the cut.")
        speech = audio.get("speech") or {}
        if speech.get("status") == "done":
            A("- **Speech:** about %d words, covering %s of the reel%s." % (
                int(speech.get("words") or 0), _pct(speech.get("coverage_pct")),
                (", language %s" % speech.get("language")) if speech.get("language") else ""))
            if speech.get("transcript"):
                A("- Transcript: \"%s\"" % str(speech.get("transcript"))[:900])
            if audio.get("music", {}).get("present") and int(speech.get("words") or 0) > 0:
                A("- Voice under music: keep speech at about -12 to -9 LUFS short-term and let music sit 8-12 dB under it during lines, rising in the gaps.")
    A("")

    # Step 7 - captions & overlays
    A("## Step 7 - Captions, on-screen text and overlays")
    A("")
    tracks = text.get("tracks") or []
    if text.get("ocr_status") == "done" and tracks:
        A("On-screen text was read by OCR at these times:")
        A("")
        A("| # | When | Where | Type | Text |")
        A("| --- | --- | --- | --- | --- |")
        for tr in tracks:
            sample = " / ".join((tr.get("texts") or [tr.get("text") or ""])[:3])
            A("| %d | %s - %s | %s | %s | %s |" % (int(tr.get("index") or 0), tc(tr.get("start")), tc(tr.get("end")),
                                                  str(tr.get("position") or ""), tr.get("role_label") or "", sample.replace("|", "/")[:110]))
        A("")
    elif text.get("ocr_status") == "unavailable":
        A("On-screen text was not read because RapidOCR is not installed. Install it (`pip install rapidocr-onnxruntime`) and run Reel Recipe again if you want the text timeline.")
        A("")
    caps = text.get("captions") or {}
    if caps.get("detected"):
        A("- **Caption style:** the on-screen captions look most like **%s** (%s match, %s confidence)." % (caps.get("style_name"), _pct(caps.get("match_pct")), caps.get("confidence")))
        A("- How to recreate them: open ResolveKit **Style Studio** (or **Captions**) and pick **%s** (`%s`) to see the preview, then copy its settings: font, size, colours, outline and animation. Check the alternatives too: %s." % (
            caps.get("style_name"), caps.get("style_id"),
            ", ".join(str(a.get("name")) for a in (caps.get("alternatives") or [])[:3]) or "none close"))
        cf = recipe.get("captions_file") or {}
        if cf.get("file"):
            A("- A ready caption file is in the recipe folder: `%s` (%d cues, from %s). Import it in Resolve with **File > Import > Subtitle...** onto a subtitle track (Subtitle 1), choose the style above, then adjust wording by hand where OCR misread a word." % (
                cf.get("file"), int(cf.get("cues") or 0), "on-screen text" if cf.get("source") == "ocr" else "the speech transcript"))
        if not (audio.get("speech") or {}).get("words"):
            pass
        A("- Fonts: ResolveKit's Style Studio uses free fonts (Anton, Barlow / Barlow Condensed, Poppins, Archivo Black and others). If the font is not on this PC, download it from Google Fonts, install it, then restart Resolve.")
    else:
        speech = audio.get("speech") or {}
        if speech.get("status") == "done" and int(speech.get("words") or 0) > 0:
            A("- No repeated on-screen caption style was detected, so the reel probably has no burned-in captions. Add them in ResolveKit **Captions** from the speech transcript above (model already cached), pick a style, and place the subtitles on Subtitle 1.")
        else:
            A("- No on-screen captions or speech were detected. If you add text, a short 3-5 word hook in the top third and a call to action in the last 2 seconds works well for Reels.")
    A("")
    if tracks:
        handle = [t for t in tracks if t.get("role") in ("handle", "headline", "title", "cta", "lower_text")]
        if handle:
            A("- Overlay elements to recreate (Text+ on V2/V3, above the picture):")
            for t in handle:
                A("  - %s from %s to %s: \"%s\"" % (t.get("role_label"), tc(t.get("start")), tc(t.get("end")), str(t.get("text") or "")[:70]))
            A("- In Resolve: **Effects > Toolbox > Titles > Text+**, drag onto a video track above the clip, paste the text, place it in the %s third and match the colours listed above." % (
                "top" if handle[0].get("position") == "top" else "lower"))
            A("")
    framed = [s for s in shots if (s.get("framing") or {}).get("bars") not in (None, "", "none")]
    if framed:
        A("- **Framing fix:** shot%s %s carr%s black bars. In the Color page select the clip, open **Inspector > Transform / Sizing**, and either zoom in (Scale) until the bars are gone, or use ResolveKit **Reframe** to fill the frame." % (
            "s" if len(framed) > 1 else "", ", ".join(str(int(s["index"])) for s in framed), "y" if len(framed) > 1 else "ies"))
        A("")

    # Step 8 - export
    A("## Step 8 - Export for Instagram Reels")
    A("")
    west = float(info.get("width") or 1080)
    A("- **Deliver page:** Format MP4 (H.264), resolution **1080 x 1920** for vertical Reels (this source is %s x %s - set Scaling > Scale entire image to fit if it differs), frame rate **%s** or 30, quality **Automatic - Best**, audio AAC 192-320 kb/s." % (info.get("width"), info.get("height"), info.get("fps")))
    A("- Aim for **-14 LUFS** integrated audio (Step 6). Reels are 9:16; the feed preview shows a 4:5 / 1:1 centre crop, so keep text and faces inside the middle 80% of the frame.")
    A("- Length: keep the final cut at or under 90 seconds. This reel is %ss." % info.get("duration"))
    A("")
    A("## Step 9 - Check it before posting")
    A("")
    A("- Run ResolveKit **Quality Check** on the exported MP4 (black frames, frozen frames, loudness, clipping, resolution).")
    A("- Watch once on your phone: are captions readable with the sound off? Is the hook in the first 1-2 seconds? Does the CTA land at the end?")
    A("")
    A("## What was a guess?")
    A("")
    A("- Measured from pixels: shot cuts, motion direction, face presence, colour stats, loudness, BPM, speech words.")
    A("- Guessed from rules: Look match, caption style match, speed-ramp moments, SFX hits, and talking-head vs b-roll labels when a face is small or half-turned. Trust your eyes and ears over any single line here.")
    A("")
    return "\n".join(L)
