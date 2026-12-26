# resolve-kit

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Platform: Windows](https://img.shields.io/badge/platform-Windows-0b7ad4)
![DaVinci Resolve 21 free](https://img.shields.io/badge/DaVinci%20Resolve-21%20free-e2632b)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skill-SKILL.md-6f42c1)](skills/resolve-kit/SKILL.md)
[![MCP server](https://img.shields.io/badge/MCP-local%20stdio-2ea44f)](mcp/README.md)

**Hinglish captions, Punjabi captions, speed ramps, rotoscope, autocut, reframe, audio, color and QC — 15 video-automation tools that run entirely on your Windows PC.** Built for **DaVinci Resolve 21** (the free edition works) with a click-only studio, CLI tools and in-Resolve `kit_*` menu scripts. **No cloud APIs. No API keys. No uploads.**

> **Hinglish me bolo, Hinglish me caption lo.** Hindi speech → natural Roman Hinglish (`namaste doston`, `video editing`, `kya`), not robotic transliteration.
> **Punjabi?** Punjabi speech → Roman Punjabi captions, with 62 caption looks, a 9:16 Shorts pack and beat-synced cues.
> English and auto-detect modes are included too — all transcribed locally with Whisper.

[**Download v0.1.0**](https://github.com/virk404/resolve-kit/releases/download/v0.1.0/resolve-kit-v0.1.0.zip) · [Quick start](#quick-start) · [Let an AI agent drive it](#let-an-ai-agent-drive-it) · [Screenshots](#screenshots) · [**Star the repo ⭐**](https://github.com/virk404/resolve-kit)

## Demo

![ResolveKit Studio — quick tour](docs/screenshots/demo.gif)

A quick tour of the real studio UI. Every screenshot and the GIF are built from the live app on real clips — regenerate the GIF with `python tools\make_demo_gif.py` after changing the screenshots (see [docs/screenshots/README.md](docs/screenshots/README.md)).

## Quick start

Works on **Windows 10/11**, **Python 3.11+**, **ffmpeg** on PATH, and **DaVinci Resolve 21** (free is enough; the standalone CLI tools also run with Resolve closed).

1. **Get the code** — download the [v0.1.0 release zip](https://github.com/virk404/resolve-kit/releases/download/v0.1.0/resolve-kit-v0.1.0.zip) and unzip it (or `git clone https://github.com/virk404/resolve-kit.git`).
2. **One-time setup** — in PowerShell inside the folder:
   ```powershell
   python -m pip install -r requirements.txt
   Copy-Item config.example.json config.json   # then set resolve.install_dir to your Resolve folder
   powershell -ExecutionPolicy Bypass -File .\install.ps1
   python .\cli\setup_check.py
   ```
3. **Run it** — double-click **`ResolveKit.cmd`** for the click-only studio, or run a CLI tool:
   ```powershell
   python .\cli\captions.py --input "C:\path\to\clip.mp4" --mode hinglish
   python .\cli\captions.py --input "C:\path\to\clip.mp4" --mode punjabi --style viral-glow-word --shorts
   python .\cli\reframe.py --input "C:\path\to\clip.mp4" --aspect 9:16
   ```

First caption run downloads the Whisper model locally (large-v3 ≈ 3 GB; add `--model small` for a faster start). Outputs land under `state\`. Inside Resolve free, open **Workspace > Scripts** and run `kit_*`; from a terminal on free, import the generated SRT/EDL through Resolve's UI.

## Let an AI agent drive it

resolve-kit ships an **[Agent Skill](skills/resolve-kit/SKILL.md)** for the full 15-tool toolkit and a tiny local **[MCP server](mcp/README.md)** for the four most common agent jobs: `captions`, `autocut`, `reframe` and `qc`. Claude Code, Codex or any MCP-capable agent can call them; the server is one stdlib-only Python file, runs the same local CLI scripts and never uploads footage or needs an API key.

```powershell
# Claude Code — register the MCP server (use your real path), then install the skill
claude mcp add resolve-kit -- python "C:\path\to\resolve-kit\mcp\resolve_kit_mcp.py"
New-Item -ItemType Directory -Force "$env:USERPROFILE\.claude\skills" | Out-Null
Copy-Item -Recurse -Force .\skills\resolve-kit "$env:USERPROFILE\.claude\skills\resolve-kit"
```

For Codex, copy `skills\resolve-kit` to `%USERPROFILE%\.agents\skills\resolve-kit` and add the `[mcp_servers.resolve-kit]` block from [mcp/README.md](mcp/README.md) to `%USERPROFILE%\.codex\config.toml`. Then ask:

> *"Use resolve-kit to add Hinglish captions to `C:\clips\reel.mp4`, build a Shorts pack, QC it and tell me where the files are."*

## Screenshots

![ResolveKit Studio — overview](docs/screenshots/overview.png)

| Style Studio — 62 caption looks | Edit Machine — speed ramps, audio kept, beat/cut anchors |
|---|---|
| ![Style Studio](docs/screenshots/style-studio.png) | ![Edit Machine](docs/screenshots/edit-machine.png) |

| Rotoscope — SAM 2.1, multiple objects + brush | Color — looks and grading tools |
|---|---|
| ![Rotoscope](docs/screenshots/rotoscope.png) | ![Color](docs/screenshots/color.png) |

> ## Resolve free edition note (verified on Resolve 21.0.4 free)
>
> The scripting API splits into two routes on free Resolve:
>
> - **Inside Resolve — `Workspace > Scripts`** runs the installed `kit_*` scripts on free.
>   Resolve `exec`s them (no `__file__`), so each script finds the suite via `%APPDATA%` and
>   the `_resolve_kit_root.txt` marker. Scripts that act on the open timeline work here:
>   `kit_01` bins, `kit_03/04/05` captions (Whisper runs in a new console), `kit_06` place
>   latest SRT on ST1, `kit_12` styled Text+ caption titles above V1 (the look from the latest
>   captions run / Style Studio), `kit_07/08/09/10` markers, `kit_13` speed ramp (reads the
>   Edit Machine plan and adds Orange `RAMP` markers / tries native retime), `kit_14` rotoscope
>   (imports the latest alpha cutout MOV + luma matte MP4 into the Media Pool and places the cutout
>   on V2 above the matching V1 clip).
>   **Caption flow on free:** run `kit_04` (or 03/05) → wait for the console to finish →
>   run `kit_06_import_latest_srt.py` to place the SRT on ST1 (plain, lightest, editable).
>   For styled captions that stay editable inside Resolve run `kit_12_styled_textplus_captions.py`
>   instead: it inserts native **Text+** titles on a free video track above V1.
> - **From a terminal / CLI** — external `scriptapp("Resolve")` is refused on free
>   (`External Scripting Using` is Studio-only), so CLI flags like `--place`, `--import` or
>   `--markers` cannot reach an open Resolve. They print a hint instead of failing, and the
>   CLIs always produce the files (SRT, ASS, EDL, MP4) for import through Resolve's UI.
>
> **Every CLI tool works fully standalone on free Resolve** and hands you files to import:
>
> | Result | File | Bring it into Resolve free |
> |---|---|---|
> | Captions | `state/captions/<name>.srt` (or `--outdir`) | Import SRT to Media Pool, drop on a subtitle track |
> | Styled captions (62 looks, incl. animated) | `state/captions/<name>.<style>.ass`, `state/renders/` MP4 | **Rendered file** - caption look is baked in. Keep the plain SRT on ST1 when you need editable text |
> | Styled captions as Text+ | `kit_12` inside Resolve (`Workspace > Scripts`) | **Editable in Resolve** — native Text+ titles on a new video track above V1; restyle each title in the Inspector/Fusion page |
> | Speed ramp (Edit Machine) | `state/ramps/<name>_<preset>_<kf>kf[_reels]_<hash>.mp4` + `.edl` + `.json` | **Rendered file** — import the baked MP4 / EDL (retimed audio is kept when the source has sound; `--no-audio` for video-only), or run `kit_13` inside Resolve to drop `RAMP` markers and try native retime |
> | Rotoscope | `Rotoscope\projects\<name>_<hash>\output\<stem>_roto_alpha.mov` (RGBA cutout), `_roto_matte.mp4` (luma matte), `_roto_preview.mp4` (preview with audio) | **Rendered files** — import the alpha MOV over your clip on V2 in Resolve (or run `kit_14` inside Resolve to import + place it automatically); matte MP4 for Fusion |
> | Burned captions | `state/captions/<name>.ass` | `ffmpeg -i in.mp4 -vf ass=captions.ass out.mp4` |
> | Silence autocut | `state/edl/<name>_autocut.edl` | Put source clip in Media Pool, then **File > Import > Timeline** |
> | Scene split | `state/edl/<name>_scenes.edl` | Same as above |
> | Text-based edit | `state/textcut/<name>_textcut.edl` + `.srt` | Same as above, then import the SRT |
> | Vertical / square / PiP | `state/variants/*.mp4` | Ready to use as-is |
> | Audio clean / duck / beats | `state/audio/*` + Resolve `render.py` renders | Ready to use |
> | Graded / reviewed / preset renders | `state/renders/*.mp4`, `state/color/*` | Ready to use |
>
> The 12 `kit_*` menu scripts are installed by `install.ps1` into the Resolve user Scripts
> folder; restart Resolve once after installing/updating them so Workspace > Scripts picks
> them up.

## What it does

| Area | Tools |
|---|---|
| Captions | Local Whisper (English / Hinglish / Punjabi — natural-spelling Hinglish word + loanword map), SRT + **WebVTT** for ST1/YouTube, optional **beat-synced cues**, **YouTube Shorts pack** (short cues, 1080×1920 ASS, VTT/SRT/transcript zip), **Copy transcript** button + **Caption Style Studio**: 62 looks in 9 collections (glow word, karaoke fills, pop caps, editorial stacks, typewriter and 10 kinetic-typography motion presets) with live preview on your clip, 16:9 long-form **and 9:16 reels** canvas, fine-tune, styled ASS and burned MP4 |
| Speed ramps | **Edit Machine**: 16 curve presets × 3 / 4 / 5 keyframes, 16:9 long-form **and 9:16 reels** canvas, draggable speed graph, timeline ramp strip with a **beat/cut anchor lane + snap**, keyboard shortcuts, offline ffmpeg bake (`setpts`, optional optical flow, **retimed audio**; `--no-audio` for video-only) + EDL/JSON, and in-Resolve `kit_13` markers/retime |
| Rotoscope | **SAM 2.1 video object segmentation** (Large default / Base+ fallback): click / box / paint or erase with a brush, track **multiple subjects** (up to 16) forward/backward, get an RGBA cutout MOV + luma matte MP4 + preview MP4 per project and per object (optional PNG sequence) under `Rotoscope\projects\`, and place the cutout on V2 inside Resolve with `kit_14` |
| Rough cut | Silence autocut -> EDL keep-list with kept-vs-removed storyboard preview; text-based editing (delete words -> new timeline) |
| Variants | Face-tracked 9:16 / 1:1 auto-reframe with crop preview strips; gameplay + facecam PiP layout |
| Audio | Denoise + loudness normalize, music ducking, beat markers |
| Color | Exposure stats per clip, 8 bundled Looks LUTs + before/after split preview, batch LUT bake |
| B-roll | Transcript keywords -> local library matches + contact sheets; lower-thirds PNGs with gallery preview |
| QC | Loudness / black frames / freeze frames / caption audit report |
| Delivery | Platform render presets, silence-cut renders, timeline version snapshots |
| Wizard | One command: folder -> sheets, proxies, captions, EDL, vertical, QC, render |

## What's new

- **2026-12-26 — v0.1.0: Agent Skill + local MCP server + README refresh**
  - **Agent Skill:** `skills/resolve-kit/SKILL.md` follows the Agent Skills format (`name`,
    `description`, `license`, `compatibility`, `metadata`) and teaches Claude Code, Codex or any
    skill-aware agent when and how to run all 15 tools, with Resolve-free handoff notes.
  - **Optional MCP server:** `mcp/resolve_kit_mcp.py` is a single-file, stdlib-only stdio MCP
    server exposing `captions`, `autocut`, `reframe` and `qc` as local tools. No extra packages,
    no uploads, no API keys; see `mcp/README.md` for Claude Code, Codex and generic client setup.
  - **README + demo:** new Hinglish/Punjabi lead, three-step quick start, AI-agent section,
    download link and an animated `docs/screenshots/demo.gif` built from the real screenshots
    with `tools/make_demo_gif.py`.
- **2026-12-23 — Edit Machine extras: audio in the bake, beat/cut anchors, shortcuts, 4 new presets**
  - **Retimed audio in baked ramps:** when the source clip has sound, **Bake ramped clip** now keeps
    it and retimes it along the same piecewise curve (`atrim` + pitch-preserving `atempo` + `concat`),
    so the rendered MP4 plays in sync. Uncheck **Keep audio** (`--no-audio`) for a silent video-only
    file — it gets its own filename hash, so it never overwrites the audio-kept render. Silent
    sources are detected and baked video-only with a note.
  - **Beat + cut anchor lane:** the Ramp strip now has an anchor lane under the tracks: musical beats
    (optional `librosa`) and detected cuts, mapped onto the output timeline for the current curve.
    **Snap to anchors** (or key **T**) nudges interior keyframes onto the nearest beat / cut within
    0.18 s of output time; CLI: `--snap-anchors` (`--snap-mode all|beats|cuts`, `--snap-tol`).
    New endpoint: `POST /api/ramps/anchors`.
  - **Keyboard shortcuts:** Space play/pause, ← / → step 0.25 s, Home / End start / end, R restart,
    B bake, S save plan, A toggle Keep audio, T snap to anchors, 3 / 4 / 5 switch keyframe count.
    Ignored while typing in a field or when a dialog is open.
  - **4 new presets (16 total):** Freeze Frame, Zig Zag, Double Dip and Ladder — the original 12
    preset ids are unchanged, so old plans and CLI commands keep working.
- **2026-12-23 — Rotoscope round 2: multiple objects + brush refine**
  - **Track several subjects at once:** click **+ Object** to add Subject 2, 3… (up to 16). Each
    object has its own colour and prompts (click / box / brush) on any frame; tracking gives each
    one its own matte and outputs `<name>_roto_obj1_alpha.mov`, `_obj1_matte.mp4`,
    `_obj1_preview.mp4` (etc.) beside the combined union cutout. Result tabs switch between the
    combined **Preview / Matte / Source** and each object (`Rendered · Subject 2`).
  - **Brush + Erase tools:** paint over a frame to add to the mask or erase from it (keys 4/5,
    `[` `]` resize, slider in the object card, default ~4% of the clip width). Strokes are
    frame-local; tick **Hold** (or use them on a frame with no clicks) to refine every frame or
    seed the mask where clicks are hard (hair, hands, thin props).
  - **Sizes + cleanup:** project cards show object count and folder size; the Engine card shows
    Projects / Frame cache sizes; Disk Cleaner has a new **Rotoscope cache** category that clears
    `Rotoscope\cache` only (projects and models are untouched). `setup_check.py` now prints a
    **Rotoscope engine (SAM 2.1)** section (PyTorch, SAM 2.1 package, checkpoints, GPU, ready).
- **2026-12-23 — Phase 5: caption engine upgrades**
  - **Hinglish that reads like chat:** a built-in romanizer with 600+ everyday Hindi words and
    700+ English loanwords now writes captions the way people actually type — `नमस्ते दोस्तों` →
    *namaste doston*, `वीडियो एडिटिंग` → *video editing*, `ईज़ी` → *easy*, `कस्टमाइज़ेशन` →
    *customization*, `क्या` → *kya* (instead of `kyaa`, `kitanaa`, `ijee`). Words outside the map
    fall back to the approximate character transliterator.
  - **WebVTT:** every captions run writes `state\captions\<name>.vtt` beside the SRT — ready for
    YouTube Studio and HTML5 players.
  - **Beat-synced cues:** tick **Snap cue boundaries to the beat** (or `--snap-beats`) and cue
    starts/ends nudge onto the nearest musical beat within 0.25 s, so captions land on the music.
    Cues never overlap, reorder or collapse; word timings stay exact. Works for the plain SRT/VTT,
    the styled ASS and the Shorts cues. If `librosa` is not installed it simply keeps the original
    timing and says so in the output.
  - **YouTube Shorts pack:** tick **Build a YouTube Shorts pack** (or `--shorts`) to get
    `state\captions\<name>_shorts.zip` — short cues (max 3 words, editable 1–6), a vertical
    1080×1920 styled ASS, `.shorts.vtt`, `.shorts.srt`, a plain transcript and a how-to-use note
    (with the ffmpeg burn command). Choose the Shorts look with `--shorts-style` or the Captions
    style preset.
  - **Copy transcript:** the Captions page now shows the latest transcript at the top with a
    **Copy transcript** button and a shortcut to the captions folder; it refreshes automatically
    after every captions run.
- **2026-12-23 — Phase 3: previews everywhere**
  - **Color** now has 8 bundled **Looks** (Clean Contrast, Teal & Orange, Warm Film, Cool Matinee,
    Golden Hour, Faded Film, Mono Contrast, Vivid Pop) as local `.cube` files in `luts\` — no
    downloads — plus a **before/after split viewer**: drag the divider or scrub the timeline slider
    to compare the original frame with the graded frame, then click a look to fill the LUT path.
    Preview frames are cached in `state\color\preview` (clear from Disk Cleaner → Color).
  - **Reframe** shows a **crop preview strip** for 9:16, 1:1 and PiP (4 frames each, with face
    tracking and timestamp badges) so you can see exactly what gets cropped before running. Fill a
    facecam clip to preview the PiP cam slot.
  - **AutoCut** shows a **kept-vs-removed storyboard**: 4 sample frames per segment with stats for
    kept vs removed time. It is preview-only — nothing is cut or written to `state\edl` until you
    press Run.
  - **B-roll / lower thirds** has a **gallery** of generated PNG title cards (size, dimensions,
    click to view larger). It refreshes automatically after a lower-third run.
- **2026-12-22 — Rotoscope (SAM 2.1)**
  - **Rotoscope** page: a 3-column studio - pick a clip, choose a model (**Large** default, best
    quality / **Base+** lighter fallback), click the subject on the frame (Subject / Exclude / Box tools, scrubber,
    undo/clear), press **Track subject** and watch progress stream; then switch between the
    **Preview**, **Matte** and **Source** tabs. Saved projects are listed on the right and can be
    reopened or deleted.
  - **Rendered files** saved per clip under `..\Rotoscope\projects\`:
    `<name>_roto_alpha.mov` (RGBA cutout, lossless alpha), `<name>_roto_matte.mp4` (black/white
    luma matte), `<name>_roto_preview.mp4` (cutout over a neutral background with the source audio)
    and optional `alpha_png\` sequence.
  - **New `kit_14 Rotoscope` menu script** (12 scripts installed): imports the latest alpha MOV +
    matte into the Media Pool, places the cutout on V2 above the matching V1 clip and adds a Teal
    `ROTO` marker. CLI: `python cli\roto.py --video clip.mp4 --prompts @prompts.json --model large`.
  - **Models:** only **Large** (856 MB, default) and **Base+** (309 MB, automatic fallback) are
    installed in `Rotoscope\models\` (1.17 GB). The optional Tiny model (149 MB) is not installed.
- **2026-12-21 — Edit Machine (speed ramps) + reels everywhere + new look**
  - **Edit Machine**: 12 speed-ramp presets × 3/4/5 keyframes, draggable speed graph, timeline
    ramp strip, offline ffmpeg bake (`state\ramps\*.mp4` + EDL/JSON) and in-Resolve `kit_13`.
    Choose **16:9** or **9:16 reels** (centre-cropped 720×1280 / 1080×1920, `_reels` filenames);
    `cli\ramp.py --ratio 9:16`.
  - **Style Studio reels**: 16:9 / 9:16 toggle with portrait thumbnails, portrait preview and
    `.reels.ass` export (`cli\render.py --ratio 9:16`).
  - **Fresh flat UI + accent themes**: graphite surfaces, one accent colour, 4 themes in the
    sidebar footer (studio orange default, teal, warm, mono).
  - **New `kit_13 Speed ramp` menu script** (11 scripts installed).

## Install

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

Then restart Resolve: the scripts appear under **Workspace > Scripts** (`kit_*`).

Check the environment any time:

```powershell
python .\cli\setup_check.py
```

## ResolveKit Studio (the click-only app)

No terminal needed: double-click **`ResolveKit.cmd`** in the suite folder (or run
`python app\server.py`). It starts a tiny local server and opens
**http://127.0.0.1:8765/** in your browser (it picks the next free port if 8765 is busy).
Keep the small "ResolveKit Studio" server window open while you work — closing it stops the
app and any tool still running.

Everything in the toolkit is on one screen with buttons, pickers and live output:

- **Overview** — disk footprint, size of cached Whisper models, whether Resolve is running,
  recent runs and a suggested start-to-finish path.
- **Style Studio** — 62 ready-made caption looks in 9 collections (Reel trends, Word by word,
  Karaoke, Bold & loud, Clean & minimal, Editorial, Fun & quirky, Typewriter & tech, Animated) with real
  ffmpeg-rendered thumbnails. Pick a look, choose the canvas ratio (**16:9** long-form or **9:16**
  reels / Shorts — portrait thumbnails 720×1280, portrait preview and `.reels.ass` export), press
  **Live preview** to burn it onto your own clip
  (defaults to a bundled sample; **Browse** any video) for 4/6/9 seconds using either the latest
  transcript or your own demo line. Fine-tune size, position, UPPER/sentence case, highlight and
  base colours, and the font — 27 bundled open-licence fonts plus fonts installed on this PC.
  Then **Export styled ASS** (`state\captions\<name>.<style>.ass`), **Render full video**
  (burns captions into a new MP4 under `state\renders\`, with live log and Stop), or
  **Use in Captions** to preselect the style there. Everything here is labelled honestly:
  SRT on ST1 is *Editable in Resolve*; styled ASS / burned MP4 are *Rendered files*.
  For a styled look that is still editable inside Resolve, run **`kit_12`** (Resolve Scripts
  page) on the open timeline: it places the latest captions as native **Text+** titles on an
  empty video track above V1 — one title per cue (one per word for word-by-word looks), using
  the style and overrides of the latest captions run. Fonts that are not installed in Windows
  fall back to a Windows face (Impact, Georgia, Segoe UI…) so Resolve can always render them;
  install the bundled fonts for the exact look. Text+ captions render through Fusion, so they
  are heavier than SRT on ST1.
  **Animated captions:** the **Animated** collection is kinetic typography — the colour-block and
  sticker look from viral reels — and it plays real motion in the live preview and in the styled
  ASS / burned MP4: full-frame crimson / cream / burgundy cards, mixed serif + display + script
  stacks that build group by group, keyword boxes that pop as each word lands, a tilted sticker
  plate that punches in with a twist, one huge word at a time swapping in place, and a hand-drawn
  ring that snaps around the word. The palette is crimson / cream / ink / burgundy only — no blue,
  no neon. Motion tags come from the style itself, so no extra options are needed. In `kit_12` the
  native Text+ titles get Fusion expressions on Size / Alpha1 — the line and word presets pop, the
  mixed-font stacks fade — while per-word builds, keyword boxes, plate tilt and the ring stay in
  the rendered-file path. Run `kit_12` with `--static` to place the look without expressions.
  Previews are cached in `state\previews\` (clear them from the Disk Cleaner). Fonts live in
  `fonts\` (see `fonts\FONTS.md`; refresh with `python tools\fetch_fonts.py`).
- **Edit Machine (speed ramps)** — a 3-column speed-ramp studio: 16 curve presets (Smooth Bell,
  Ramp Up, Ramp Down, Valley Dip, Cliff, Stair, Heartbeat, Whip In, Whip Out, Flash, Triple Peak,
  Double Ramp, plus **Freeze Frame, Zig Zag, Double Dip, Ladder**) × **3 / 4 / 5 KF** tabs, a
  draggable SVG speed graph (drag keyframe nodes, click the graph to seek, Reset), timeline ramp
  strip with waveform, keyframe marker list and a streaming bake console. Pick a source clip
  (**Browse** or **Use test clip**), optionally set seconds / output fps / interpolation ease /
  **Optical flow** (`minterpolate`) / **Keep audio** (on by default), and choose the canvas:
  **16:9** (source size) or **9:16 reels** (centre-cropped to 720×1280, or 1080×1920 for larger
  sources). **Bake ramped clip** renders a real ramped MP4 with ffmpeg `setpts` into
  `state\ramps\` (plus plan JSON + EDL + `latest.json`); when the source has an audio stream the
  soundtrack is **kept and retimed to the ramp** with pitch-preserving `atempo` (uncheck **Keep
  audio** for a video-only bake — it gets its own filename). The preview then plays the baked MP4
  (Baked / Source toggle). Under the ramp strip, the **anchor lane** marks musical beats and
  detected cuts mapped onto the output timeline for the current curve; **Snap to anchors** moves
  interior keyframes onto the nearest beat / cut within 0.18 s (reported in the status line).
  **Save plan for Resolve** writes the JSON + EDL without baking so `kit_13 Speed ramp` inside
  Resolve can add Orange `RAMP` markers at each keyframe and try the native retime. Keyboard
  shortcuts: Space play/pause, ← / → step 0.25 s, Home / End, R restart, B bake, S save plan,
  A toggle Keep audio, T snap to anchors, 3 / 4 / 5 keyframe count (ignored while typing or when
  a dialog is open). Labels stay honest (*Rendered file*).
- **Rotoscope** — a 3-column studio for **SAM 2.1 video object segmentation**. Pick a clip
  (**Browse** or the test clip), choose a model (**Large** default — best edges, close Resolve to
  free VRAM / **Base+** lighter fallback; an optional Tiny card shows "Not downloaded"), pick a start/end range and
  a project name. In the centre monitor's **Prompts** mode, click the subject on the frame
  (**Subject** tool), right-click to remove a point, add **Exclude** points on things that should
  not be masked, drag a **Box** around the subject, or switch to **Brush / Erase** (keys 4 / 5) to
  paint over or erase parts of the mask (slider sets the brush size, `[` / `]` resizes it, tick
  **Hold** to apply a stroke on every frame); scrub to another frame to add prompts there
  too (Undo / Clear are next to the scrubber). The **Objects, clicks & brush** card lists your
  objects as colour chips — **+ Object** adds Subject 2, 3… (up to 16), click a chip to make it
  active, double-click to rename, ✕ removes it; every prompt and brush stroke belongs to the
  active object. Press **Track subject** — SAM 2.1 follows every prompted object through the
  range with live `[kit]` progress and a **Stop** button. When it finishes the
  monitor switches to **Result** with **Preview / Matte / Source** tabs (plus one tab per object
  when several objects were tracked), and the right column lists your saved projects (object
  count + folder size; reopen / delete), the Engine & GPU card (with Projects and Frame cache
  sizes), the Resolve handoff and a "Rendered files" summary (combined files + per-object files).
  Each project is saved under
  `..\Rotoscope\projects\<clip>_<hash>\` (`project.json`, source
  `frames\`, tracked `masks\` (union) + `masks\obj_<n>\` (one per object), and `output\`:
  `<name>_roto_alpha.mov` RGBA cutout, `<name>_roto_matte.mp4` luma matte,
  `<name>_roto_preview.mp4` preview with audio, per-object `<name>_roto_obj1_…` files when
  several objects are tracked, optional `alpha_png\`). Tick **Refine edges** (default) for
  cleaner hair/edge alpha, and the deliverables you want. The alpha
  MOV is a rendered file for Resolve (browsers can't play it — the Preview tab plays the preview
  MP4). To bring the latest result into Resolve, run **`kit_14`** (Resolve Scripts page) — it
  places the combined cutout on V2 and its marker notes how many objects were tracked.
- **All 15 tools** (Captions, Text Edit, Reframe & Variants, AutoCut, Scene Detect, Audio FX,
  Color, B-roll, QC Report, Render, Edit Machine, Rotoscope, Wizard, Disk Cleaner, Setup Check) —
  pick files
  with **Browse** or one-click "Try" chips,
  see the exact command that will run, press **Run**, watch output stream live, press **Stop**
  to cancel, and open the folder with the results. Your form values are remembered between visits.
- **Captions page extras** — the **Latest transcript** card at the top shows the last run's
  transcript with **Copy transcript** and **Captions folder** buttons. Under *Output & Resolve
  options*: **Snap cue boundaries to the beat**, **Build a YouTube Shorts pack** and **Max words
  per Shorts cue** (1–6, default 3). Every run still writes SRT + VTT + ASS + word timings; the
  Shorts zip adds the vertical 9:16 ASS, `.shorts.vtt/.srt/.txt` and how-to-use notes.
- **Previews before you run** — the Color LUT tab has a **before/after split viewer** with 8
  bundled **Looks** (click one to fill the LUT path; drag the divider or scrub the slider);
  Reframe shows **crop preview strips** for 9:16 / 1:1 / PiP (face-tracked frames with timestamp
  badges, current mode highlighted); AutoCut shows a **kept-vs-removed storyboard** with segment
  stats; and B-roll's Lower third tab has a **gallery** of generated PNG title cards with a
  click-to-zoom view. Preview frames are cached under `state\color\preview`,
  `state\variants\preview` and `state\edl\preview` and can be cleared from the Disk Cleaner.
- **Wizard** — tick the pipeline stages, choose a folder, dry-run or run the whole batch.
- **Disk Cleaner** — see what every output folder and Whisper model is using, then pick
  **Report only**, **Preview** (`--dry-run`, lists files without deleting) or **Delete**.
  Ticking any category or model switches to Preview automatically; Delete always asks for one
  confirmation and never touches source footage, `config.json` or the installed menu scripts.
  An optional "older than N days" filter is included, and models are selected separately.
- **Resolve Scripts** — what works inside Resolve 21 free (`Workspace > Scripts`), the
  caption → `kit_06` subtitle flow, live installed status of all 12 menu scripts, a one-click
  **Redeploy scripts** button, and **Copy name** for each script. Use this page instead of
  pasting commands into a terminal.
- **Setup Check** — runs the environment check, and shows Python, suite folder, state folder,
  Resolve install/status and installed scripts; buttons open `config.json`, the README and
  the scripts folder.
- **Activity** — the last 30 runs; click any run to jump back to that tool and read its output.
- **Ctrl+K** (or the search box) — jump to any tool or action: rescan disk, run Setup Check,
  redeploy scripts, open state folder, config, README, **Bake a speed-ramped clip**, or
  **Rotoscope a subject**.
- **Themes** — pick one accent colour in the sidebar footer: **studio orange** (default),
  **teal**, **warm** or **mono**. Flat graphite surfaces, 1px borders, no gradients; the choice
  is remembered in the browser.
- **Studio-only options** (like `--place`, `--import`, `--markers`, version snapshots) stay
  visible with a *Studio only* badge and point you to the matching menu script; every tool
  still works when Resolve is closed.

The app listens only on `127.0.0.1` (nothing is uploaded), needs no extra packages or internet
connection, and simply runs the same `cli\*.py` scripts documented below — so results land in
the same `state\...` folders.

## How to run the CLI tools

The CLI tools live in `cli\`
(they are plain Python scripts — nothing to download). Run them from PowerShell in the
suite folder with `python`, or use the shorter `rk.cmd` launcher from any folder (it finds
`rk.py` next to it and forwards your arguments):

```powershell
cd resolve-kit
python cli\clean.py                      # or:  .\rk.cmd clean
.\rk.cmd                                 # list all tools
.\rk.cmd captions --help                 # help for one tool
```

`python` works directly from any terminal because Python 3.11 is on PATH; `rk.cmd` is a
convenience wrapper (`rk.cmd captions --input video.mp4 --mode hinglish`).

### Quick start (CLI)

```powershell
cd resolve-kit

# captions (Whisper large-v3 is cached; models auto-download on first use)
python cli\captions.py --input video.mp4 --mode english
python cli\captions.py --input video.mp4 --mode hinglish          # SRT + VTT in state\captions
python cli\captions.py --input video.mp4 --mode hinglish --style yellow-pop-caps   # + styled ASS (rendered file)
python cli\captions.py --input video.mp4 --mode hinglish --snap-beats             # cue boundaries snap to the beat
python cli\captions.py --input video.mp4 --mode hinglish --shorts                 # + <name>_shorts.zip (9:16 pack)
python cli\captions.py --input video.mp4 --mode hinglish --shorts --shorts-words 3 --shorts-style yellow-pop-caps
python cli\captions.py --input video.mp4 --mode hinglish --place  # ST1 placement is Studio-only

# styled captions: burn a Style Studio look (62 presets, or --style-font / --style-scale / --style-position ...)
python cli\render.py --input video.mp4 --style viral-glow-word                      # uses the latest transcript
python cli\render.py --input video.mp4 --style karaoke-pop --text "Demo line here" --duration 6 --height 720
python cli\render.py --input video.mp4 --style editorial-stack --srt state\captions\video.srt --out my_styled.mp4
python cli\render.py --input video.mp4 --style viral-glow-word --ratio 9:16 --duration 6   # 9:16 reels preview

# speed ramps (Edit Machine): bake a ramped MP4 (audio kept + retimed) + EDL/JSON into state\ramps
python cli\ramp.py --video video.mp4 --preset smooth-bell --kf 3
python cli\ramp.py --video video.mp4 --preset heartbeat --kf 5 --ratio 9:16 --duration 3   # 9:16 reels (720x1280)
python cli\ramp.py --video video.mp4 --preset freeze-frame --kf 3 --snap-anchors           # snap interior keys to beats/cuts
python cli\ramp.py --video video.mp4 --preset ladder --kf 4 --no-audio                     # video-only bake (no audio stream)
python cli\ramp.py --video video.mp4 --preset ramp-up --kf 4 --save-plan                   # plan + EDL only for kit_13

# rotoscope (SAM 2.1): click/box/brush prompts -> RGBA cutout MOV + matte + preview under Rotoscope\projects
python cli\roto.py --status                                                              # torch / CUDA / models
python cli\roto.py --probe "C:\path\clip.mp4"                                            # clip metadata
python cli\roto.py --video video.mp4 --prompts @prompts.json --model large             # prompts: {"groups":[{"frame":0,"points":[[0.5,0.6,1]],"box":null}]}
python cli\roto.py --video video.mp4 --prompts "{\"groups\":[{\"frame\":0,\"box\":[0.3,0.1,0.7,0.9]}]}" --start 0 --end 5 --name my_shot --png-seq
#   multi-object + brush prompts (legacy shapes above still work):
#   {"objects":[{"id":0,"name":"Hero"},{"id":1,"name":"Dog"}],
#    "groups":[{"frame":0,"obj":0,"points":[[0.5,0.5,1]]},
#              {"frame":0,"obj":1,"box":[0.3,0.1,0.7,0.9]},
#              {"frame":4,"obj":0,"strokes":[{"label":1,"size":0.05,"points":[[0.2,0.2],[0.3,0.25]]},
#                                             {"label":0,"size":0.04,"hold":true,"points":[[0.6,0.6]]}]}]}
#   other flags: --model base_plus|large (tiny metadata only), --no-refine, --no-alpha-mov, --no-matte,
#                --no-preview, --preview-bg #121417, --crf 18, --device cuda|cpu

# silence autocut -> EDL (import via File > Import > Timeline on free)
python cli\autocut.py --input video.mp4
python cli\scenes.py --input video.mp4 --split

# text-based editing
python cli\textcut.py --prepare --input video.mp4
# ... edit state\textcut\video.transcript.txt (delete words) ...
python cli\textcut.py --apply --words state\textcut\video.words.json --txt state\textcut\video.transcript.txt

# vertical variant
python cli\reframe.py --input video.mp4

# audio + QC + render
python cli\audiofx.py --input video.mp4 --clean
python cli\qc.py --input video.mp4
python cli\render.py --input video.mp4 --preset youtube

# whole pipeline
python cli\wizard.py --folder C:\footage
```

## Clean up disk space (cleaner)

Every tool writes only under `state\` (captions, renders, ramps, variants, wizard runs, leftover
temp WAVs, ...), plus `tests\media\` for tests and the Whisper model cache under
`%USERPROFILE%\.cache\huggingface\hub` (~3 GB for large-v3). Rotoscope projects and SAM 2.1
models live separately under `..\Rotoscope\` — the cleaner's
**Rotoscope cache** category (`--roto`) only clears the disposable frame-grab cache in
`Rotoscope\cache`, and never touches `projects\` or `models\`. Delete Rotoscope projects from the
Projects list on the Rotoscope page (or remove folders under `Rotoscope\projects\` yourself).
Nothing is auto-deleted except per-run temp WAVs, so use the cleaner whenever you want space
back:

```powershell
python cli\clean.py                      # report per-category sizes, deletes NOTHING
python cli\clean.py --tmp --yes          # leftover temp WAVs only (safe)
python cli\clean.py --renders --variants --wizard --yes   # pick categories
python cli\clean.py --all --dry-run      # preview: state\ + tests\media + Rotoscope cache
python cli\clean.py --all --yes          # delete all suite outputs (keeps Whisper models + Rotoscope projects)
python cli\clean.py --roto --yes         # Rotoscope frame-grab cache only (safe; regenerated)
python cli\clean.py --all --older-than 7 --yes   # only files older than 7 days
python cli\clean.py --models --dry-run   # cached Whisper models
python cli\clean.py --models --yes       # delete cached models (re-downloaded next use)
```

`--all` never touches the Whisper model cache (that needs `--models` explicitly), your
source footage, `config.json`, or the installed menu scripts. Category flags:
`--tmp --prep --captions --previews --ramps --maps --edl --textcut --broll --audio --color
--variants --renders --reports --wizard --versions --tests` plus `--roto` (Rotoscope cache);
group flags: `--state`, `--tests`, `--all` (includes `--roto`), `--models`. `--state` does not
include `--roto`. Combine with `--dry-run`, `--older-than DAYS`, `--yes`.
Also: `rk.cmd clean --all --dry-run` works the same way.

## Resolve menu scripts (Workspace > Scripts, inside Resolve)

- `kit_01` init bins
- `kit_03/04/05` captions EN / Hinglish / Punjabi (runs in a new console; exports a V1 map first)
- `kit_06` import latest SRT to ST1
- `kit_07/08` silence / scene markers on the first V1 clip
- `kit_09` V1 cut markers
- `kit_10` clear markers
- `kit_12` place the latest captions as styled native Text+ titles on an empty video track above V1
  (uses the style/overrides of the latest captions run; optional `--style <id>`, `--max N`, `--offset sec`
  or `--static` when run from a command line for testing). Editable in Resolve; renders through Fusion.
  Animated styles get Fusion `Size` / `Alpha1` expressions on each Text+ title (e.g. `viral-glow-word`
  pops in and settles, the kinetic Animated presets pop or fade); per-word builds, keyword boxes,
  plate tilt and the ring stay in the rendered ASS/MP4 path.
- `kit_13` speed ramp — reads `state\ramps\latest.json` (written by Edit Machine's **Bake** /
  **Save plan** or `cli\ramp.py`), adds Orange `RAMP <speed>x` markers at each keyframe on the open
  timeline, and tries the native retime hooks (`SetSpeed` / `SetProperty("Speed")` /
  `SetTimeRemapSpeed`) on the selected clip (or first V1 clip). Free Resolve may not expose a
  speed setter — then it still adds the markers, prints a note and points at the baked MP4 + EDL.
  Never fails hard. Baked clips keep audio (retimed to match the ramp) when the source has sound;
  `--no-audio` / unchecked **Keep audio** gives a video-only bake. For 9:16 reels import the baked
  720×1280 MP4 (or set the timeline to 9:16 first) since retiming does not change the timeline
  aspect ratio.
- `kit_14` rotoscope — reads `Rotoscope\latest.json` (written by the Rotoscope page or
  `cli\roto.py`), imports the latest RGBA alpha cutout MOV and luma matte MP4 into the Media Pool,
  finds the matching source clip on V1 (else the first V1 clip), places the cutout on V2 above it
  aligned to the tracked range (clamped to the clip length) and adds a Teal `ROTO` marker. Resolve
  free composites the cutout's alpha over V1 — swap, disable or grade the V1 clip to change what
  shows behind the subject. The luma matte stays in the Media Pool for Fusion (`MediaIn` →
  `MatteControl` / `AlphaMask`). Never fails hard; run it on a backup timeline the first time.

These run inside Resolve via the in-app scripting context (they use the `resolve` global, not
the external API). They are installed to
`%APPDATA%\Blackmagic Design\DaVinci Resolve\Support\Fusion\Scripts\Edit` and degrade
gracefully (print a message, exit 0) when no project/timeline is open.

**`kit_12` notes (Text+ captions):** it inserts on the first empty video track above V1 (adding
one if needed), locks the other tracks while inserting, uses timeline marks for exact cue
lengths and clears them afterwards. Cue count is capped by `captions.textplus_max_clips`
(default 120) in `config.json`. Titles are named after the cue text and coloured Teal; text,
font, colour, outline, shadow and position can be changed per title in the Inspector. The
first time you run it, keep a backup of the project (or save a copy) — it is a scripted edit,
not a manual one.

## Verify the install

```powershell
# 1. Environment (ffmpeg, python deps, Resolve scripting, model note)
python cli\setup_check.py

# 2. Phase smoke tests on generated synthetic media (fast, tiny Whisper model)
python tests\make_sample.py
python tests\smoke_all.py --whisper-model tiny

# 3. Studio app backend (optional sanity check)
python -m py_compile app\server.py

# 4. Optional MCP wrapper tests (add --integration to run a real QC on tests\media\sample_main.mp4)
python tests\test_mcp_wrapper.py

# 5. Live Resolve API test (creates + deletes a 'resolve_kit_smoke' project;
#    launches Resolve if closed and quits it again only in that case)
python tests\resolve_live.py
```

Test media and outputs land under `tests\media\`; suite state (maps, captions, EDLs, renders,
versions, wizard output) lands under `state\`.

## Config

All machine paths and tuning live in `config.json` (Whisper model, caption style, silence
thresholds, render presets, B-roll library folder...). Relative paths resolve against the suite root.

## Notes & limits

- **First transcription downloads the model** (large-v3 ≈ 3 GB). Use `--model small` for speed.
- **Hinglish / Punjabi** are romanized from Devanagari / Gurmukhi to Latin. Hinglish uses a
  built-in map of 600+ common words and 700+ English loanwords (so everyday phrases and tech
  words come out as natural Hinglish: *video editing*, *customization*, *kya*, *nahi*); words
  outside the map use an approximate character transliterator — fix names/terms in the SRT.
  Punjabi is character-level only (approximate).
- **Beat-synced cues** use `librosa` for beat tracking. If it is not installed, captions keep
  their original timing and the log says beat detection was unavailable; nothing fails.
- **YouTube Shorts pack** is a local zip (WebVTT + SRT + 1080×1920 styled ASS + transcript + how-to
  notes). Upload the `.vtt` in YouTube Studio for soft captions or burn the `.ass` with ffmpeg;
  add `#Shorts` to the title/description yourself.
- **ST1 captions** are plain SRT (Resolve free imports SRT). The styled ASS with word-highlight is for
  `ffmpeg` burn-in (`-vf ass=captions.ass`), not for Resolve import.
- **EDL import** relinks by filename: keep the source media in the Media Pool before importing.
- **Speed ramps (Edit Machine):** baked MP4s **keep source audio and retime it to match the
  ramp** (piecewise `atrim` + pitch-preserving `atempo` + `concat`) and live in `state\ramps\`;
  silent sources, or bakes with **Keep audio** unchecked / `--no-audio`, are video-only (own
  filename hash). If the audio retime fails during a bake, the tool logs it and retries as a
  video-only bake so you still get a clip. 9:16 bakes are centre-cropped to 720×1280 (or
  1080×1920 for >720p sources). **Anchors:** beats come from optional `librosa` (if it is missing,
  or the clip has no audio, the lane shows cuts only and says why); cuts come from ffmpeg scene
  detection. Snapping moves only interior keyframes, within 0.18 s output time. Native retime
  inside free Resolve is best-effort — the guaranteed path is the baked MP4 + EDL. Baked MP4
  previews need a browser-playable codec (H.264 works; some exotic codecs fall back to a note
  while the bake itself still succeeds).
- **Rotoscope (SAM 2.1):**
  - Runs fully locally. Needs **PyTorch 2.7.1+cu128**, **torchvision 0.22.1+cu128** and the
    **`sam2`** package (`SAM-2 1.0` + `hydra-core`, `omegaconf`, `iopath`, `antlr4`, `portalocker`);
    check with `python cli\roto.py --status`. Two SAM 2.1 checkpoints are installed in
    `Rotoscope\models\` (~1.17 GB): **Large** (856 MB, default) and **Base+** (309 MB, automatic
    fallback). The optional **Tiny** model (149 MB) is not installed; checkpoints are not
    downloaded automatically — if a file is missing the tool reports it instead of going online.
  - On the 8 GB RTX 4060: **Large** peaks around 5.9 GB total GPU memory (~2.2 GB incremental with
    Resolve closed — close other GPU apps / Resolve for Large), **Base+** around 4.8 GB (~1.3 GB
    incremental). On CUDA out-of-memory the tool automatically falls back Large → Base+ → CPU.
    Expect the first run of a session to spend ~10–15 s loading the model, then roughly 0.8
    tracked frames/second at 1080p with Large (~1.8 fps with Base+); tracking a 2-second 1080p
    shot takes a couple of minutes with Large. The chosen model is remembered in the browser;
    fresh state defaults to Large.
  - `*_roto_alpha.mov` is a lossless RGBA QuickTime Animation file (large, ~90 MB/s of 1080p) and
    **is not playable in a browser** — that is why the Preview tab plays `*_roto_preview.mp4`
    (cutout over a neutral background with the source audio) and the Matte tab plays
    `*_roto_matte.mp4`. Import the alpha MOV into Resolve (or run `kit_14`) to composite the
    subject over anything.
  - Rotoscope projects and models live under `..\Rotoscope\`
    (`config.json` → `roto.dir`), not under `state\`. The Disk Cleaner's **Rotoscope cache**
    category only clears `Rotoscope\cache` (frame grabs, regenerated on demand); `projects\` and
    `models\` are never touched by the cleaner — delete projects from the Rotoscope page. A
    cancelled job leaves a `cancelled` project entry (frames and masks removed) that you can
    delete.
  - **Multiple objects:** up to 16 per project; each tracked object is written to
    `masks\obj_<n>\` and gets its own `_roto_obj<n>_alpha.mov` / `_matte.mp4` / `_preview.mp4`
    files, while the combined `_roto_alpha.mov` / `_matte.mp4` / `_preview.mp4` hold the union
    (all objects together). Per-object tracking adds GPU time roughly in proportion to the number
    of objects, and each object's alpha MOV is large (lossless RGBA).
  - **Brush / erase strokes:** stroke coordinates are normalised 0–1 and the size is a fraction of
    the clip width (0.2%–30%, default ~4%). Frame-local strokes refine the mask on the frame they
    were painted on; **Hold** strokes apply on every frame. A frame whose only prompt is a stroke
    seeds SAM 2.1 with that painted mask (works well for thin or hard-to-click shapes); on
    click/box frames the strokes are a final alpha pass: all add strokes apply first, then erase
    strokes (so erase wins where add and erase overlap on the same frame).
  - Prompts are stored relative to the frame (0–1), so the same project can be re-tracked with a
    different model; `project.json` keeps the prompts, objects, range, model, outputs and stats.
- Resolve must be **running** for API scripts; everything else works standalone.
- **External-API-only features (Studio)**: connecting to Resolve from a terminal — CLI
  `--place` / `--import` / `--markers`, `tests/resolve_live.py`, and `cli/render.py --version`.
  On free Resolve the menu scripts cover the timeline actions from inside Resolve, and the
  standalone CLI outputs cover the rest.
- **GPU Whisper**: CUDA 12 / cuDNN 9 runtime DLLs are borrowed from Resolve's install folder
  (`resolve.install_dir` in `config.json`), so no multi-GB CUDA wheels are needed. If the GPU path
  is unavailable, transcription automatically retries on CPU (slower).
- **OpenCV must be 4.x** (`opencv-python<5`) for Haar-cascade face tracking. With OpenCV 5 or no
  OpenCV, auto-reframe degrades to a stable center crop.
- Copy `config.example.json` to `config.json` and set `resolve.install_dir` to your DaVinci
  Resolve install folder (and `roto.dir` if you want Rotoscope data somewhere else).

---

## Support ResolveKit

ResolveKit is free and open source under the MIT licence, and the toolkit itself stays free.
If it saves you time on real edits, here is how you can support its development:

- **Sponsor on GitHub** — [github.com/sponsors/virk404](https://github.com/sponsors/virk404).
  The **Sponsor** button at the top of this repository uses the same link.
- **Custom work** — caption style packs, new presets, Resolve automation or pipeline tweaks for
  your channel or studio. Open an issue titled `Custom work` on this repo.
- **Star and share** — stars help other editors find the project.

Sponsorship is optional. Nothing in the toolkit is locked behind a paywall.

## Credits

Built by [@virk404](https://github.com/virk404), co-developed with the **DeepSeek V4.1 Flash** AI
pair-programmer. See [CONTRIBUTORS.md](CONTRIBUTORS.md) for the people (and AI) behind the project,
and [CREDITS.md](CREDITS.md) for the full list of libraries, tools, fonts and models this project
builds on.

If this project saved you some time, a ⭐ on the repo helps other editors find it.
