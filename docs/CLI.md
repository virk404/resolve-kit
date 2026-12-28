# CLI & Studio reference

ResolveKit has two faces over the same local scripts: the click-only **ResolveKit Studio**
(`ResolveKit.cmd`) and the command-line tools in `cli/`. Results land in the same `state/`
folders either way.

## Running the CLI tools

The CLI tools are plain Python scripts in `cli/` — nothing to download. Run them from
PowerShell in the ResolveKit folder with `python`, or use the shorter `rk.cmd` launcher from any
folder (it finds `rk.py` next to it and forwards your arguments):

```powershell
cd resolve-kit
python cli\clean.py                      # or:  .\rk.cmd clean
.\rk.cmd                                 # list all tools
.\rk.cmd captions --help                 # help for one tool
```

`python` works from any terminal when Python 3.11+ is on PATH; `rk.cmd` is a convenience wrapper
(`rk.cmd captions --input video.mp4 --mode hinglish`).

### Quick start (CLI)

```powershell
cd resolve-kit

# captions (Whisper large-v3 by default; models auto-download on first use)
python cli\captions.py --input video.mp4 --mode english
python cli\captions.py --input video.mp4 --mode hinglish          # SRT + VTT in state\captions
python cli\captions.py --input video.mp4 --mode hinglish --style yellow-pop-caps   # + styled ASS (rendered file)
python cli\captions.py --input video.mp4 --mode hinglish --snap-beats             # cue boundaries snap to the beat
python cli\captions.py --input video.mp4 --mode hinglish --shorts                 # + <name>_shorts.zip (9:16 pack)
python cli\captions.py --input video.mp4 --mode hinglish --shorts --shorts-words 3 --shorts-style yellow-pop-caps
python cli\captions.py --input video.mp4 --mode hinglish --place  # ST1 placement is Studio-only
python cli\download_model.py --model large-v3                     # download a speech model ahead of time

# styled captions: burn a Style Studio look (42 presets, or --style-font / --style-scale / --style-position ...)
python cli\render.py --input video.mp4 --style viral-glow-word                      # uses the latest transcript
python cli\render.py --input video.mp4 --style yellow-pop-caps --text "Demo line here" --duration 6 --height 720
python cli\render.py --input video.mp4 --style cinema-gold --srt state\captions\video.srt --out my_styled.mp4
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

# reel recipe: break a reel you already have into a rebuildable recipe, guide + draft (state\recipes\<slug>\)
python cli\reelrecipe.py --status                                                    # optional add-ons + cached speech model
python cli\reelrecipe.py -i "C:\path\reel.mp4" --name "Beach walk"                   # full breakdown + draft.mp4 + draft.edl
python cli\reelrecipe.py -i reel.mp4 --tighten --look golden_hour                    # trim long silences, force a Look LUT
python cli\reelrecipe.py -i reel.mp4 --no-stems --no-ocr --no-speech                 # fast run, no optional packages / models
python cli\reelrecipe.py --latest                                                    # summary of the newest saved recipe
#   optional extras: pip install -r requirements-optional.txt (demucs stems + rapidocr on-screen text)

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

Every tool also has `--help`. Internal tool names, flags and files are stable across releases.

## ResolveKit Studio pages

Double-click **`ResolveKit.cmd`** (or run `python app\server.py`) to start a tiny local server on
`127.0.0.1` and open the studio in your browser. Keep its window open while you work. The app
only listens locally, needs no extra packages beyond `requirements.txt`, and simply runs the same
`cli\*.py` scripts — so outputs land in the same `state\...` folders.

- **Simple / Advanced switch** (sidebar footer) — Simple is the default and shows only the
  essential options. Advanced shows every setting, including the raw Whisper model list, extra
  placement controls and technical details. The choice is remembered in the browser.
- **Home** — "What do you want to do?" goal cards, a plain readiness card (video engine, Resolve
  menu scripts, speech model) with Fix links, recent runs and the rest of the tools.
- **Setup & Help** — readiness cards for ffmpeg, the Resolve menu scripts, the speech model and
  the DaVinci Resolve folder, with one button per fix: **Install menu scripts**,
  **Download speech model now**, **Find Resolve on this PC**, plus **Run full check**. Raw paths
  and versions sit under *Advanced details & files*.
- **Style Studio** — 42 ready-made caption looks in 9 collections (Reel trends, Word by word,
  Karaoke, Bold & loud, Clean & minimal, Editorial, Fun & quirky, Typewriter & tech, Animated)
  with real ffmpeg-rendered thumbnails. Pick a look, choose the canvas ratio (**16:9** long-form
  or **9:16** reels — portrait thumbnails 720×1280, portrait preview and `.reels.ass` export),
  press **Live preview** to burn it onto your clip (defaults to a bundled sample, or browse any
  video) for 4/6/9 seconds using the latest transcript or your own demo line, then fine-tune
  size, position, case, colours and font (27 bundled open-licence fonts plus installed fonts).
  Export a styled ASS (`state\captions\<name>.<style>.ass`), render the full video (baked MP4
  under `state\renders\` with live log and Stop), or preselect the style in Captions. SRT on ST1
  is labelled *Editable in Resolve*; styled ASS and burned MP4 are *Rendered files*.
  For a styled look that stays editable inside Resolve, run **`kit_12`** — native Text+ titles on
  an empty video track above V1. Animated styles are real kinetic typography in the preview and
  rendered MP4; in `kit_12` they use Fusion expressions on Size/Alpha1, while per-word builds,
  keyword boxes, plate tilt and the ring stay in the rendered-file path (`kit_12 --static` skips
  expressions). Previews cache in `state\previews\`; fonts live in `fonts\` (see
  `fonts\FONTS.md`; refresh with `python tools\fetch_fonts.py`).
- **Edit Machine (speed ramps)** — a 3-column studio: 16 curve presets (Smooth Bell, Ramp Up,
  Ramp Down, Valley Dip, Cliff, Stair, Heartbeat, Whip In, Whip Out, Flash, Triple Peak, Double
  Ramp, Freeze Frame, Zig Zag, Double Dip, Ladder) × **3 / 4 / 5 KF** tabs, a draggable SVG speed
  graph, a ramp strip with waveform, keyframe markers and a streaming bake console. Pick a source
  clip, set seconds / output fps / interpolation ease / **Optical flow** / **Keep audio**, and
  choose **16:9** or **9:16 reels** (centre-cropped 720×1280, or 1080×1920 for larger sources).
  **Bake ramped clip** writes a real MP4 into `state\ramps\` with retimed audio when the source
  has sound; uncheck **Keep audio** for a video-only bake with its own filename. Under the ramp
  strip the **anchor lane** shows musical beats and detected cuts mapped onto output time;
  **Snap to anchors** nudges interior keyframes onto the nearest beat/cut within 0.18 s.
  **Save plan for Resolve** writes JSON + EDL so `kit_13` can add `RAMP` markers and try native
  retime. Shortcuts: Space play/pause, ←/→ step, Home/End, R restart, B bake, S save plan,
  A toggle Keep audio, T snap, 3/4/5 keyframes (ignored while typing or in dialogs).
- **Rotoscope** — SAM 2.1 video object segmentation. Click the subject, add Exclude points, drag
  a Box, or paint/erase with the Brush (keys 4/5, `[` `]` resizes, Hold applies every frame).
  Add up to 16 objects with **+ Object**, each with its own colour and prompts, track forward or
  backward with Large (default) or Base+ models, and get an RGBA cutout MOV, luma matte MP4 and
  preview MP4 per project (plus per-object files). Projects live under
  `..\Rotoscope\projects\<clip>_<hash>\` with `project.json`, `frames\`, `masks\`, `output\` and
  optional `alpha_png\`. The alpha MOV is not browser-playable (the Preview tab plays the preview
  MP4). Bring the latest result into Resolve with `kit_14`.
- **Reel Recipe** — break a Reel you already have into a rebuildable recipe. Pick an MP4/MOV
  (nothing is downloaded or uploaded), leave the optional steps on or off (Demucs stems, speech
  from an already-cached Whisper model, RapidOCR on-screen text, tighten silences, bake the
  matched Look LUT), and press Run. The result panel shows the highlights, a draft preview with
  the storyboard, shot list, speed ramps, loudness/music/stems/speech/SFX, colour stats and
  palette, on-screen text and caption style, plus links to `recipe.md`, `guide.md`, `draft.mp4`,
  `draft.edl`, `captions.srt`, the `stems\` WAVs and the recipe folder. Saved recipes stay listed
  to reopen, copy, open the folder or delete. Run **`kit_15`** inside Resolve to import the draft
  (or reuse the open timeline), add coloured markers for cuts, b-roll, ramps, SFX and text, and
  place `captions.srt` on ST1. Speech only uses a model already cached on this PC. Without the
  optional packages (`requirements-optional.txt`) those sections are skipped with a note.
- **All 16 tools** (Captions, Text Edit, Reframe & Variants, AutoCut, Scene Detect, Audio FX,
  Color, B-roll, QC Report, Render, Edit Machine, Rotoscope, Reel Recipe, Wizard, Disk Cleaner,
  Setup Check) — pick files with Browse or one-click "Try" chips, see the exact command, press
  Run, watch output stream live, press Stop to cancel, and open the folder with the results.
  Form values are remembered between visits.
- **Captions extras** — latest transcript card with Copy transcript, Snap cue boundaries to the
  beat, Build a YouTube Shorts pack, Max words per Shorts cue (1–6, default 3). Every run writes
  SRT + VTT + ASS + word timings; the Shorts zip adds the 9:16 ASS, `.shorts.vtt/.srt/.txt` and
  how-to-use notes.
- **Previews before you run** — Color's LUT tab has a before/after split viewer with 8 bundled
  Looks (drag the divider or scrub); Reframe shows crop strips for 9:16 / 1:1 / PiP; AutoCut
  shows a kept-vs-removed storyboard; B-roll's Lower third tab has a PNG title-card gallery.
  Preview frames cache under `state\color\preview`, `state\variants\preview` and
  `state\edl\preview` and can be cleared from Free up space.
- **Batch (Wizard)** — tick pipeline stages, choose a folder, dry-run or run the whole batch.
- **Free up space (Disk Cleaner)** — see what outputs and speech models use, then pick Report
  only, Preview (`--dry-run`) or Delete. Ticking a category or model switches to Preview; Delete
  always asks for one confirmation and never touches source footage, `config.json` or installed
  menu scripts. An optional "older than N days" filter and separate model selection are included.
- **Resolve menu scripts** — what works inside Resolve 21 free, the caption → `kit_06` flow, live
  installed status of all 13 scripts, one-click **Install menu scripts**, and Copy name per
  script. See [RESOLVE-FREE.md](RESOLVE-FREE.md).
- **Activity** — the last 30 runs; click one to jump back to that tool and read its output.
- **Ctrl+K** — jump to any tool or action: free up space, run the setup check, install menu
  scripts, open folders, bake a speed ramp, cut out a subject.
- **Themes** — pick one accent colour in the sidebar footer: studio orange (default), teal, warm
  or mono. Flat graphite surfaces, 1px borders, no gradients; remembered in the browser.

## Free up space (cleaner CLI)

Every tool writes only under `state\` (captions, renders, ramps, variants, wizard runs, leftover
temp WAVs, ...), plus `tests\media\` for tests and the speech model cache under
`%USERPROFILE%\.cache\huggingface\hub` (~3 GB for large-v3). Rotoscope projects and SAM 2.1
models live separately under `..\Rotoscope\` — the cleaner's **Rotoscope cache** category
(`--roto`) only clears the disposable frame-grab cache in `Rotoscope\cache`, and never touches
`projects\` or `models\`. Delete Rotoscope projects from the Projects list on the Rotoscope page
(or remove folders under `Rotoscope\projects\` yourself). Nothing is auto-deleted except per-run
temp WAVs.

```powershell
python cli\clean.py                      # report per-category sizes, deletes NOTHING
python cli\clean.py --tmp --yes          # leftover temp WAVs only (safe)
python cli\clean.py --renders --variants --wizard --yes   # pick categories
python cli\clean.py --all --dry-run      # preview: state\ + tests\media + Rotoscope cache
python cli\clean.py --all --yes          # delete all suite outputs (keeps Whisper models + Rotoscope projects)
python cli\clean.py --roto --yes         # Rotoscope frame-grab cache only (safe; regenerated)
python cli\clean.py --all --older-than 7 --yes   # only files older than 7 days
python cli\clean.py --models --dry-run   # cached speech models
python cli\clean.py --models --yes       # delete cached models (re-downloaded next use)
```

`--all` never touches the speech model cache (that needs `--models` explicitly), your source
footage, `config.json` or the installed menu scripts. Category flags:
`--tmp --prep --captions --previews --ramps --maps --edl --textcut --broll --audio --color
--variants --renders --reports --wizard --versions --tests` plus `--roto`; group flags:
`--state`, `--tests`, `--all` (includes `--roto`), `--models`. `--state` does not include
`--roto`. Combine with `--dry-run`, `--older-than DAYS`, `--yes`.

## Verify the install

```powershell
# 1. Environment (ffmpeg, python deps, Resolve scripting, speech models, Rotoscope engine)
python cli\setup_check.py

# 2. Phase smoke tests on generated synthetic media (fast, tiny Whisper model)
python tests\make_sample.py
python tests\smoke_all.py --whisper-model tiny
#    or the full suite with the model configured in config.json:
python tests\smoke_all.py

# 3. Studio app backend (optional sanity check)
python -m py_compile app\server.py

# 4. Optional MCP wrapper tests (add --integration for a real QC on tests\media\sample_main.mp4)
python tests\test_mcp_wrapper.py

# 5. Live Resolve API test (Studio only; creates and deletes a 'resolve_kit_smoke' project)
python tests\resolve_live.py
```

Test media and outputs land under `tests\media\`; suite state lands under `state\`.
`setup_check.py` explains clearly when the DaVinci Resolve folder is not set yet, and still
checks everything else.

## Config

All machine paths and tuning live in `config.json` (speech model, caption style, silence
thresholds, render presets, B-roll library folder...). Copy `config.example.json` to
`config.json` — Setup.cmd does this for you, fills in `resolve.install_dir` when it finds Resolve
and sets `resolve.python_exe`. Relative paths resolve against the suite root.

## Notes & limits

- **First transcription downloads the speech model** (large-v3 ≈ 3 GB). Use `--model small` or
  the Audio/Caption accuracy "Quick" choice for a faster start, or pre-download with
  `python cli\download_model.py`.
- **Hinglish / Punjabi** are romanized from Devanagari / Gurmukhi to Latin. Hinglish uses a
  built-in map of 600+ common words and 700+ English loanwords (so everyday phrases and tech
  words come out natural: *video editing*, *customization*, *kya*, *nahi*); words outside the
  map use an approximate character transliterator — fix names/terms in the SRT. Punjabi is
  character-level only (approximate).
- **Beat-synced cues** use `librosa` for beat tracking. If it is not installed, captions keep
  their original timing and the log says beat detection was unavailable; nothing fails.
- **YouTube Shorts pack** is a local zip (WebVTT + SRT + 1080×1920 styled ASS + transcript +
  how-to notes). Upload the `.vtt` in YouTube Studio for soft captions or burn the `.ass` with
  ffmpeg; add `#Shorts` to the title/description yourself.
- **ST1 captions** are plain SRT (Resolve free imports SRT). The styled ASS with word-highlight
  is for `ffmpeg` burn-in (`-vf ass=captions.ass`), not for Resolve import.
- **EDL import** relinks by filename: keep the source media in the Media Pool before importing.
- **Speed ramps (Edit Machine):** baked MP4s keep source audio and retime it to match the ramp
  (piecewise `atrim` + pitch-preserving `atempo` + `concat`) and live in `state\ramps\`; silent
  sources, or bakes with Keep audio unchecked / `--no-audio`, are video-only (own filename hash).
  If the audio retime fails during a bake, the tool logs it and retries as a video-only bake so
  you still get a clip. 9:16 bakes are centre-cropped to 720×1280 (or 1080×1920 for >720p
  sources). Anchors: beats come from optional `librosa` (missing or silent → cuts only, with a
  note); cuts come from ffmpeg scene detection. Snapping moves only interior keyframes within
  0.18 s output time. Native retime inside free Resolve is best-effort — the guaranteed path is
  the baked MP4 + EDL. Baked MP4 previews need a browser-playable codec (H.264 works; exotic
  codecs show a note while the bake itself still succeeds).
- **Rotoscope (SAM 2.1):**
  - Runs fully locally. Needs **PyTorch 2.7.1+cu128**, **torchvision 0.22.1+cu128** and the
    **`sam2`** package (`SAM-2 1.0` + `hydra-core`, `omegaconf`, `iopath`, `antlr4`,
    `portalocker`); check with `python cli\roto.py --status`. Two SAM 2.1 checkpoints are
    installed in `Rotoscope\models\` (~1.17 GB): **Large** (856 MB, default) and **Base+**
    (309 MB, automatic fallback). The optional **Tiny** model (149 MB) is not installed;
    checkpoints are never downloaded automatically — a missing file is reported instead.
  - On an 8 GB RTX 4060: Large peaks around 5.9 GB total GPU memory (~2.2 GB incremental with
    Resolve closed — close other GPU apps for Large), Base+ around 4.8 GB (~1.3 GB incremental).
    On CUDA out-of-memory the tool falls back Large → Base+ → CPU. Expect ~10–15 s model load
    the first time and roughly 0.8 tracked frames/second at 1080p with Large (~1.8 fps with
    Base+); a 2-second 1080p shot takes a couple of minutes with Large.
  - `*_roto_alpha.mov` is a lossless RGBA QuickTime Animation file (large, ~90 MB/s of 1080p)
    and is not playable in a browser — the Preview tab plays `*_roto_preview.mp4` (cutout over
    a neutral background with source audio) and the Matte tab plays `*_roto_matte.mp4`.
  - Multiple objects: up to 16 per project; each tracked object gets `masks\obj_<n>\` and its
    own `_roto_obj<n>_alpha.mov` / `_matte.mp4` / `_preview.mp4`, while the combined files hold
    the union. GPU time grows roughly with the number of objects.
  - Brush/erase strokes use normalised 0–1 coordinates with size as a fraction of clip width
    (0.2%–30%, default ~4%). Frame-local strokes refine only that frame; **Hold** strokes apply
    on every frame. Add strokes apply first, then erase strokes (erase wins on overlap).
  - Prompts are stored relative to the frame, so a project can be re-tracked with another
    model; `project.json` keeps prompts, objects, range, model, outputs and stats. A cancelled
    job leaves a `cancelled` entry (frames and masks removed) you can delete.
- **Reel Recipe** writes `state\recipes\<slug>\` with `recipe.json`, `recipe.md`, `guide.md`,
  `draft.mp4`, `draft.edl`, `captions.srt`, `storyboard.jpg`, `thumbs\shot_XX.jpg` and (with
  Demucs) `stems\{vocals,drums,bass,other}.wav`; `state\recipes\latest.json` points at the newest
  recipe for `kit_15`. Optional add-ons live in `requirements-optional.txt` (`demucs`,
  `rapidocr-onnxruntime`); missing packages, a missing speech model or a silent reel produce a
  note instead of a failure. Speech uses only cached Whisper models (`small` / `tiny` / ...) and
  never starts a download. Delete a recipe from its card on the Reel Recipe page (or remove its
  folder under `state\recipes\`).
- **Resolve must be running** for API scripts; everything else works standalone.
- **External-API-only features (Studio)**: see [RESOLVE-FREE.md](RESOLVE-FREE.md).
- **GPU Whisper**: CUDA 12 / cuDNN 9 runtime DLLs are borrowed from Resolve's install folder
  (`resolve.install_dir` in `config.json`), so no multi-GB CUDA wheels are needed. If the GPU
  path is unavailable, transcription automatically retries on CPU (slower).
- **OpenCV must be 4.x** (`opencv-python<5`) for Haar-cascade face tracking. With OpenCV 5 or no
  OpenCV, auto-reframe degrades to a stable center crop.
- **Resolve folder**: if DaVinci Resolve is not in a standard location, set `resolve.install_dir`
  in `config.json` or press **Find Resolve on this PC** in Setup & Help. Set `roto.dir` if you
  want Rotoscope data somewhere other than `..\Rotoscope\`.
