---
name: resolve-kit
description: Local video automation for DaVinci Resolve 21 on Windows. Use when the user asks for Hinglish, Punjabi or English captions, Shorts/reels caption packs, silence autocut, vertical/square auto-reframe, QC reports, speed ramps, rotoscope, audio cleanup, color LUTs or Resolve menu-script help. Runs the resolve-kit CLI on the user's machine; no cloud APIs, no uploads, no API keys.
license: MIT
compatibility: Windows 10/11, Python 3.11+, ffmpeg on PATH, and DaVinci Resolve 21 (free edition works). Rotoscope needs PyTorch + SAM 2.1 checkpoints and is best with an NVIDIA GPU. First Whisper transcription downloads a local model.
metadata:
  author: virk404
  version: "0.1.2"
---

# resolve-kit

Use this skill to run **resolve-kit**, a free local video-automation toolkit for **DaVinci Resolve 21 on Windows**. You drive the same `cli\*.py` scripts as the click-only studio app and report the generated files to the user.

## Ground rules

- **Find the suite root first.** It is the folder containing `rk.py`, `cli\`, and `app\`. All commands below run from that folder. If you are not already inside a resolve-kit checkout, ask the user for its folder; do not guess paths.
- **Use PowerShell on Windows** and quote every path: `"C:\clips\my video.mp4"`.
- **Everything is local.** Never ask for a cloud API key and never upload footage. The first Whisper caption run downloads a model into the local Hugging Face cache (large-v3 is about 3 GB; `--model small` or `--model tiny` is faster).
- **Resolve free edition:** run `kit_*` scripts from **Workspace > Scripts** inside Resolve. From a terminal, `--place`, `--import` and `--markers` cannot reach a running Resolve on the free edition. The CLI still writes the SRT/EDL/MP4 files; tell the user how to import them in the Resolve UI, or point them to `kit_06` (SRT), `kit_12` (styled Text+ captions), `kit_13` (ramp), `kit_14` (rotoscope) and `kit_15` (reel recipe).
- **Do not delete user files.** Only run `cli\clean.py` without flags (report only) or with `--dry-run`, unless the user explicitly asks to delete specific categories.
- **Report facts from the output:** exit code, generated file paths, cue/segment counts, and any warning. If a command fails, show the relevant error and next step instead of claiming success.

## Pick the tool

| User wants | Tool | Command |
|---|---|---|
| Captions / subtitles in English, Hinglish or Punjabi | `cli\captions.py` | `python .\cli\captions.py --input "clip.mp4" --mode hinglish` |
| Styled or Shorts captions | `cli\captions.py` + `cli\render.py` | add `--style`, `--shorts`, `--snap-beats` |
| Remove dead air / silence | `cli\autocut.py` | `python .\cli\autocut.py --input "clip.mp4"` |
| Vertical 9:16 / square 1:1 / PiP | `cli\reframe.py` | `python .\cli\reframe.py --input "clip.mp4" --aspect 9:16` |
| Quality check (loudness, black, freeze, captions) | `cli\qc.py` | `python .\cli\qc.py --input "clip.mp4" --srt "captions.srt"` |
| Speed ramps (Edit Machine) | `cli\ramp.py` | `python .\cli\ramp.py --video "clip.mp4" --preset smooth-bell --kf 3` |
| Rotoscope / cutout (SAM 2.1) | `cli\roto.py` | `python .\cli\roto.py --video "clip.mp4" --prompts @prompts.json --model large` |
| Break down a Reel you already have | `cli\reelrecipe.py` | `python .\cli\reelrecipe.py -i "reel.mp4" --name "My Reel"` |
| Render preset / burned captions | `cli\render.py` | `python .\cli\render.py --input "clip.mp4" --preset shorts --ratio 9:16` |
| Audio clean, duck, beats | `cli\audiofx.py` | `python .\cli\audiofx.py --input "clip.mp4" --clean` |
| Scene split / text-based edit / B-roll / color / wizard | `scenes`, `textcut`, `broll`, `color`, `wizard` | run `python .\cli\<tool>.py --help` first |
| Environment check | `cli\setup_check.py` | `python .\cli\setup_check.py` |
| Disk usage | `cli\clean.py` | `python .\cli\clean.py` (report only) |

`.\rk.cmd <tool> [args]` is a shortcut for `python .\rk.py <tool> [args]`; it forwards the same flags. Every tool supports `--help`.

If the user mentions the **resolve-kit MCP server** (or you have `captions`, `autocut`, `reframe`, `qc` tools available), you may call those tools instead; they run the same commands locally. The skill covers the full toolkit.

## Core workflows

### 1. Captions (English / Hinglish / Punjabi)

Modes:

- `hinglish` — Hindi speech transcribed, then written in natural Roman Hinglish (`नमस्ते दोस्तों` → `namaste doston`, `वीडियो एडिटिंग` → `video editing`).
- `punjabi` — Punjabi speech transcribed, then written in Roman Punjabi (character-level, approximate).
- `english` — English speech.
- `auto` — let Whisper detect the language.

```powershell
# Plain editable captions: writes SRT + VTT + ASS + word timings under state\captions\
python .\cli\captions.py --input "C:\clips\reel.mp4" --mode hinglish

# Styled caption look + Shorts pack + beat-synced cues
python .\cli\captions.py --input "C:\clips\reel.mp4" --mode hinglish --style viral-glow-word --shorts --snap-beats

# Faster first run with a smaller model
python .\cli\captions.py --input "C:\clips\reel.mp4" --mode hinglish --model small
```

Useful optional flags: `--style <preset-id>` (e.g. `viral-glow-word`, `yellow-pop-caps`, `karaoke-pop`, `editorial-stack`), `--style-position lower|center|upper`, `--style-scale`, `--style-highlight`, `--style-base`, `--style-font`, `--words-per-cue`, `--outdir`, `--label`, `--shorts-style`, `--shorts-words 1-6`, `--no-ass`, `--model tiny|base|small|medium|large-v3`.

Outputs (default): `state\captions\<name>.srt`, `.vtt`, `.ass`, `.words.json`, and for `--style` a styled `.ass`; `--shorts` adds `<name>_shorts.zip` with a 1080×1920 ASS, short cues, VTT/SRT and transcript. `state\latest_captions.json` points at the latest files.

- SRT on ST1 is editable in Resolve. Styled ASS/burned MP4 are rendered files.
- On Resolve free, the user can run `kit_06_import_latest_srt.py` (plain SRT on ST1) or `kit_12_styled_textplus_captions.py` (editable Text+ titles above V1) from **Workspace > Scripts**.
- If output says `No speech detected`, the file has no usable speech; report exit code 1 rather than retrying blindly.
- Hinglish/Punjabi transliteration is approximate for names and rare words; suggest fixing those in the SRT.

### 2. Silence autocut

```powershell
python .\cli\autocut.py --input "C:\clips\talk.mp4"
# tune thresholds when needed
python .\cli\autocut.py --input "C:\clips\talk.mp4" --noise-db -35 --min-silence 0.35 --pad 0.1 --min-keep 0.2
```

Writes an EDL under `state\edl\` (or `--out`) and prints total/kept/removed time and segment counts. Resolve free: put the source clip in the Media Pool, then **File > Import > Timeline** and pick the EDL.

### 3. Auto-reframe

```powershell
python .\cli\reframe.py --input "C:\clips\wide.mp4" --aspect 9:16 --width 1080
python .\cli\reframe.py --input "C:\clips\wide.mp4" --aspect 1:1
python .\cli\reframe.py --input "C:\clips\gameplay.mp4" --pip "C:\clips\facecam.mp4"
python .\cli\reframe.py --input "C:\clips\wide.mp4" --safe
```

Writes MP4 variants under `state\variants\` (or `--out`). Without OpenCV 4.x or a detected face it safely falls back to a center crop.

### 4. QC audit

```powershell
python .\cli\qc.py --input "C:\clips\final.mp4"
python .\cli\qc.py --input "C:\clips\final.mp4" --srt "C:\clips\final.srt"
```

Prints a verdict, loudness summary, black/freeze frame counts and caption issues when `--srt` is given; the full report lands under `state\reports\`.

### 5. Other common requests

```powershell
# Speed ramp bake (audio kept and retimed); add --ratio 9:16 for reels, --save-plan for Resolve only
python .\cli\ramp.py --video "C:\clips\clip.mp4" --preset smooth-bell --kf 3

# Rotoscope: check engine first; prompts JSON uses normalized 0-1 coordinates
python .\cli\roto.py --status
python .\cli\roto.py --video "C:\clips\clip.mp4" --prompts "@C:\clips\prompts.json" --model large

# Burn a styled caption look / platform preset
python .\cli\render.py --input "C:\clips\clip.mp4" --style viral-glow-word
python .\cli\render.py --input "C:\clips\clip.mp4" --preset shorts --ratio 9:16

# Reel Recipe: break a Reel you already have into recipe.md, guide.md, draft.mp4 + draft.edl
python .\cli\reelrecipe.py --status                       # optional add-ons (demucs, rapidocr) + cached speech model
python .\cli\reelrecipe.py -i "C:\clips\reel.mp4" --name "Beach walk"
python .\cli\reelrecipe.py -i "C:\clips\reel.mp4" --no-stems --no-ocr --no-speech   # fast, no optional packages / models

# Audio cleanup / whole-folder pipeline / environment check
python .\cli\audiofx.py --input "C:\clips\clip.mp4" --clean
python .\cli\wizard.py --folder "C:\clips\folder" --dry-run
python .\cli\setup_check.py
```

- Reel Recipe never downloads from Instagram or any site: the user supplies the video file. Outputs land in `state\recipes\<slug>\`; `guide.md` walks through rebuilding the edit in Resolve, and `kit_15` brings the draft, markers and captions into Resolve. Stems (Demucs) and on-screen text (RapidOCR) need the optional `requirements-optional.txt`; speech only uses a Whisper model already cached on the PC. Report the run notes honestly (e.g. skipped sections) and that Look / caption style / ramp / SFX matches are guesses.

- A ramp with `--save-plan` skips baking and writes the plan + EDL for `kit_13`; a normal bake writes an MP4 + EDL + JSON under `state\ramps\`.
- Rotoscope is the slowest tool (SAM 2.1 tracking on the GPU; close Resolve first for Large). Never claim it is fast or automatic beyond the prompts given. Outputs go under `..\Rotoscope\projects\<name>_<hash>\output\`.
- For `scenes`, `textcut`, `broll`, `color`, `audiofx`, `render` and `wizard`, run `python .\cli\<tool>.py --help` before composing flags so you use the installed version's exact options.

## If something is missing

1. Run `python .\cli\setup_check.py` and read the failing `[FAIL]`/`[WARN]` lines.
2. Missing ffmpeg: install it and make sure `ffmpeg`/`ffprobe` are on PATH (or set `resolve.install_dir` for Resolve's CUDA DLLs in `config.json`).
3. Missing Python packages: `python -m pip install -r requirements.txt`.
4. First caption run slow or downloading: that is the local Whisper model; suggest `--model small` for iteration.
5. Resolve CLI flag ignored (`--place`, `--import`, `--markers`, `--version`): expected on Resolve free from outside Resolve; use the matching `kit_*` script inside Resolve or import the generated files.
