# Changelog

All notable changes to ResolveKit are listed here, newest first.

## v0.1.3 — leaner Style Studio (2026-12-28)

- **Style Studio now has 42 caption looks (was 62).** Removed 20 presets from the catalog:
  Editorial Stack, Karaoke Pop, Highlight Box, Electric Cyan Glow, Sunset Pop, Marker Doodle,
  Clean White, Podcast Bold, Magazine Serif, Terminal, Mono Caps, Fjalla News, Soft Slide,
  Crimson Card, Burgundy Editorial, Boxed Keyword, Tilted Tag, One-Word Swap, Ringed Word and
  Crimson Italic. The Animated collection keeps Cream Broadsheet, CEO Stack and Serif & Script.
  Remaining looks are renumbered #1–#42; the 9 collections are unchanged.
- **Old style IDs fall back safely.** A saved caption or config that still names a removed style
  resolves to the default Viral Glow Word instead of failing. Reel Recipe's caption-style match
  and the docs/tests now use the 42-look catalog.
- **Refreshed Style Studio screenshot + demo GIF** showing the 42-look gallery.

## v0.1.2 — Reel Recipe (2026-12-28)

- **New Reel Recipe page (Create › Reel Recipe).** Pick an Instagram Reel or short video you
  already have — ResolveKit never downloads from Instagram or anywhere else — and get a plain
  breakdown: shots and b-roll, cuts and dissolves, speed ramps and motion, face framing, colour
  and the closest bundled Look, loudness, tempo, music feel, separated stems, speech transcript,
  sound-effect guesses, on-screen text with the closest caption style, and overlays or letterbox
  bars. Everything runs on your own PC.
- **Outputs in `state\recipes\<slug>\`:** `recipe.json`, a readable `recipe.md`, a step-by-step
  `guide.md` for rebuilding it in Resolve 21 free, a rebuilt `draft.mp4` + `draft.edl`,
  `captions.srt`, `storyboard.jpg`, per-shot thumbnails and (when Demucs runs) `stems\*.wav`.
  Saved recipes stay listed on the page to reopen, copy, open the folder or delete.
- **New menu script `kit_15_reel_recipe.py`** — reads the latest recipe inside Resolve: imports
  the draft or reuses the open timeline, adds coloured markers (`BROLL`, `TALK`, `CUT`, `DISSOLVE`,
  `RAMP`, `SFX`, `TEXT`, `SPEECH`) and places `captions.srt` on ST1. 13 menu scripts now.
- **New CLI tool `cli\reelrecipe.py`** (`--input`, `--name`, `--no-rebuild`, `--no-ocr`,
  `--no-stems`, `--no-speech`, `--tighten`, `--no-lut`, `--look`, `--ocr-fps`, `--status`,
  `--latest`). 16 CLI tools now. Unknown files, missing optional packages and silent or
  text-only reels get plain messages instead of crashes.
- **Optional local add-ons, installed separately:** `requirements-optional.txt`
  (`demucs` for stems, `rapidocr-onnxruntime` for on-screen text). Both are off the required
  install list; when missing, Reel Recipe notes it and carries on. Reel Recipe speech only uses
  a Whisper model that is already cached on this PC — it never starts a surprise download.
- **Studio wiring:** Reel Recipe sits under **Create** and as a "Break down a Reel" goal on
  Home; Setup & Help shows whether the optional add-ons and a speech model are ready. New local
  routes `/api/recipe/latest`, `/api/recipe/media/<slug>/<file>`, `/api/recipe/run`,
  `/api/recipe/open` and `/api/recipe/delete`.
- **Home / Setup & Help** version label is now v0.1.2; the `guide.md` export line no longer
  prints a doubled percent sign.

## v0.1.1 — plain-language studio (2026-12-28)

- **Simple mode by default.** The studio opens in a clean Simple layout with only the essential
  options; technical fields sit behind **More options (advanced)** on each tool and the
  **Simple / Advanced** switch in the sidebar footer (remembered in the browser).
- **Friendlier names everywhere.** Overview → **Home**, Captions, Text Edit, Edit Machine,
  Rotoscope, Reframe, AutoCut, Scene Detect, Audio Clean-up, Color, B-roll, Quality Check,
  Export, Batch, Free up space, Resolve menu scripts, Setup & Help. Internal tool names, CLI
  flags and command lines are unchanged.
- **New Home ("Start here").** A "What do you want to do?" goal picker (Add subtitles, Cut out
  the silence, Make it vertical, Clean up the sound, Export a video, Finish a whole folder), a
  plain readiness card (video engine, Resolve menu scripts, speech model) with Fix links, recent
  runs and the rest of the tools.
- **New Setup & Help page.** One card per requirement with one button per fix — Install menu
  scripts, Download speech model now, Find Resolve on this PC — and **Run full check**. Raw
  paths, versions and the config file openers are under *Advanced details & files*.
- **Caption accuracy made plain.** **Best** (about 3 GB, most accurate) or **Quick** (about
  0.5 GB, faster); Advanced shows the raw Whisper model list.
- **Friendly errors.** Missing ffmpeg, missing package, model not downloaded, no timeline open,
  Resolve closed / Studio-only, no speech, access denied and file not found each show a short
  "what to do" message; the raw console is one **Show details** click away.
- **One-time speech model download.** New **Download speech model now** button on Home / Setup &
  Help (or `python cli\download_model.py`), so the first caption run does not have to wait.
- **New `Setup.cmd` + `START-HERE.txt`.** Double-click setup finds or offers to install Python
  3.11 and ffmpeg with winget (always asks first), installs the Python packages, creates
  `config.json`, finds DaVinci Resolve, copies the menu scripts and prints a plain readiness
  check. `ResolveKit.cmd` stays the launcher.
- **Resolve folder auto-detect.** `POST /api/resolve/detect` looks in the usual install folders
  and saves `resolve.install_dir`. `setup_check.py` no longer fails when the Resolve folder is
  not set yet.
- **Shorter README** with goal-first quick start, FAQ and links to detailed docs
  (`docs/CLI.md`, `docs/RESOLVE-FREE.md`, `docs/AI-AGENTS.md`, this changelog).

## v0.1.0 — 2026-12-26: Agent Skill + local MCP server + README refresh

- **Agent Skill:** `skills/resolve-kit/SKILL.md` follows the Agent Skills format (`name`,
  `description`, `license`, `compatibility`, `metadata`) and teaches Claude Code, Codex or any
  skill-aware agent when and how to run all 15 tools, with Resolve-free handoff notes.
- **Optional MCP server:** `mcp/resolve_kit_mcp.py` is a single-file, stdlib-only stdio MCP
  server exposing `captions`, `autocut`, `reframe` and `qc` as local tools. No extra packages,
  no uploads, no API keys; see `mcp/README.md` for Claude Code, Codex and generic client setup.
- **README + demo:** new Hinglish/Punjabi lead, three-step quick start, AI-agent section,
  download link and an animated `docs/screenshots/demo.gif` built from the real screenshots with
  `tools/make_demo_gif.py`.

## Earlier in v0.1.0

- **2026-12-23 — Edit Machine extras: audio in the bake, beat/cut anchors, shortcuts, 4 new
  presets**
  - **Retimed audio in baked ramps:** when the source clip has sound, **Bake ramped clip** keeps
    it and retimes it along the same piecewise curve (`atrim` + pitch-preserving `atempo` +
    `concat`), so the rendered MP4 plays in sync. Uncheck **Keep audio** (`--no-audio`) for a
    silent video-only file — it gets its own filename hash. Silent sources are detected and
    baked video-only with a note.
  - **Beat + cut anchor lane:** the Ramp strip has an anchor lane under the tracks: musical
    beats (optional `librosa`) and detected cuts, mapped onto the output timeline for the
    current curve. **Snap to anchors** (or key **T**) nudges interior keyframes onto the
    nearest beat/cut within 0.18 s of output time; CLI: `--snap-anchors` (`--snap-mode
    all|beats|cuts`, `--snap-tol`). Endpoint: `POST /api/ramps/anchors`.
  - **Keyboard shortcuts:** Space play/pause, ← / → step 0.25 s, Home / End start / end, R
    restart, B bake, S save plan, A toggle Keep audio, T snap to anchors, 3 / 4 / 5 switch
    keyframe count. Ignored while typing in a field or when a dialog is open.
  - **4 new presets (16 total):** Freeze Frame, Zig Zag, Double Dip and Ladder — the original 12
    preset IDs are unchanged, so old plans and CLI commands keep working.
- **2026-12-23 — Rotoscope round 2: multiple objects + brush refine**
  - **Track several subjects at once:** click **+ Object** to add Subject 2, 3… (up to 16). Each
    object has its own colour and prompts (click / box / brush) on any frame; tracking gives each
    one its own matte and outputs `<name>_roto_obj1_alpha.mov`, `_obj1_matte.mp4`,
    `_obj1_preview.mp4` (etc.) beside the combined union cutout. Result tabs switch between the
    combined Preview / Matte / Source and each object (`Rendered · Subject 2`).
  - **Brush + Erase tools:** paint over a frame to add to the mask or erase from it (keys 4/5,
    `[` `]` resize, slider in the object card, default ~4% of the clip width). Strokes are
    frame-local; tick **Hold** (or use them on a frame with no clicks) to refine every frame or
    seed the mask where clicks are hard (hair, hands, thin props).
  - **Sizes + cleanup:** project cards show object count and folder size; the Engine card shows
    Projects / Frame cache sizes; Free up space has a **Rotoscope cache** category that clears
    `Rotoscope\cache` only (projects and models are untouched). `setup_check.py` prints a
    **Rotoscope engine (SAM 2.1)** section (PyTorch, SAM 2.1 package, checkpoints, GPU, ready).
- **2026-12-23 — Phase 5: caption engine upgrades**
  - **Hinglish that reads like chat:** a built-in romanizer with 600+ everyday Hindi words and
    700+ English loanwords writes captions the way people type — `नमस्ते दोस्तों` → *namaste
    doston*, `वीडियो एडिटिंग` → *video editing*, `ईज़ी` → *easy*, `कस्टमाइज़ेशन` → *customization*,
    `क्या` → *kya* (instead of `kyaa`, `kitanaa`, `ijee`). Words outside the map fall back to the
    approximate character transliterator.
  - **WebVTT:** every captions run writes `state\captions\<name>.vtt` beside the SRT — ready for
    YouTube Studio and HTML5 players.
  - **Beat-synced cues:** tick **Snap cue boundaries to the beat** (or `--snap-beats`) and cue
    starts/ends nudge onto the nearest musical beat within 0.25 s. Cues never overlap, reorder
    or collapse; word timings stay exact. Works for plain SRT/VTT, the styled ASS and Shorts
    cues. If `librosa` is not installed it keeps the original timing and says so.
  - **YouTube Shorts pack:** tick **Build a YouTube Shorts pack** (or `--shorts`) to get
    `state\captions\<name>_shorts.zip` — short cues (max 3 words, editable 1–6), a vertical
    1080×1920 styled ASS, `.shorts.vtt`, `.shorts.srt`, a plain transcript and a how-to-use note
    (with the ffmpeg burn command). Choose the Shorts look with `--shorts-style` or the Captions
    style preset.
  - **Copy transcript:** the Captions page shows the latest transcript at the top with a **Copy
    transcript** button and a shortcut to the captions folder; it refreshes after every run.
- **2026-12-23 — Phase 3: previews everywhere**
  - **Color** has 8 bundled **Looks** (Clean Contrast, Teal & Orange, Warm Film, Cool Matinee,
    Golden Hour, Faded Film, Mono Contrast, Vivid Pop) as local `.cube` files in `luts\` — no
    downloads — plus a **before/after split viewer**: drag the divider or scrub the slider to
    compare the original frame with the graded frame, then click a look to fill the LUT path.
    Preview frames cache in `state\color\preview`.
  - **Reframe** shows a **crop preview strip** for 9:16, 1:1 and PiP (4 frames each, with face
    tracking and timestamp badges). Fill a facecam clip to preview the PiP cam slot.
  - **AutoCut** shows a **kept-vs-removed storyboard**: 4 sample frames per segment with stats
    for kept vs removed time. Preview-only — nothing is cut until you press Run.
  - **B-roll / lower thirds** has a **gallery** of generated PNG title cards; click to view
    larger. It refreshes after a lower-third run.
- **2026-12-22 — Rotoscope (SAM 2.1)**
  - **Rotoscope** page: a 3-column studio — pick a clip, choose a model (**Large** default /
    **Base+** lighter fallback), click the subject (Subject / Exclude / Box tools, scrubber,
    undo/clear), press **Track subject** and watch progress stream; switch between **Preview**,
    **Matte** and **Source**. Saved projects are listed on the right and can be reopened or
    deleted.
  - **Rendered files** saved per clip under `..\Rotoscope\projects\`: `<name>_roto_alpha.mov`
    (RGBA cutout, lossless alpha), `<name>_roto_matte.mp4` (luma matte), `<name>_roto_preview.mp4`
    (cutout over a neutral background with source audio) and optional `alpha_png\` sequence.
  - **New `kit_14 Rotoscope` menu script** (12 scripts installed): imports the latest alpha MOV
    + matte into the Media Pool, places the cutout on V2 above the matching V1 clip and adds a
    Teal `ROTO` marker. CLI: `python cli\roto.py --video clip.mp4 --prompts @prompts.json
    --model large`.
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
