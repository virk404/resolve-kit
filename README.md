# ResolveKit

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Platform: Windows](https://img.shields.io/badge/platform-Windows-0b7ad4)
![DaVinci Resolve 21 free](https://img.shields.io/badge/DaVinci%20Resolve-21%20free-e2632b)

**One-click video editing helpers for DaVinci Resolve — subtitles, silence cutting, vertical
reframes, audio clean-up, colour, quality checks and exports. Runs 100% on your own Windows PC.**
No cloud, no account, no uploads.

Built for **DaVinci Resolve 21** (the free edition is enough) with a click-only studio, 16 CLI
tools and 13 menu scripts that run inside Resolve. Hinglish and Punjabi captions are included:
everyday Hindi is written the way people actually type (*namaste doston*, *video editing*,
*kya*), not robotic transliteration.

[**Download v0.1.2**](https://github.com/virk404/resolve-kit/releases/download/v0.1.2/resolve-kit-v0.1.2.zip)
· [Quick start](#quick-start) · [Screenshots](#screenshots) · [FAQ](#faq) ·
[**Star the repo ⭐**](https://github.com/virk404/resolve-kit)

## Demo

![ResolveKit Studio — quick tour](docs/screenshots/demo.gif)

Every screenshot and the GIF are captured from the real studio on real clips. Regenerate the GIF
with `python tools\make_demo_gif.py` after changing the screenshots.

## What do you want to do?

| I want to… | Open this | What you get |
|---|---|---|
| Add subtitles | **Captions** | SRT, WebVTT, styled captions and a 9:16 Shorts pack — English, Hinglish or Punjabi, transcribed locally |
| Fix the wording | **Text Edit** | Edit the transcript like a document and get a new cut list |
| Cut out the silence | **AutoCut** | A cut list that trims quiet gaps, with a kept-vs-removed preview |
| Find scene cuts | **Scene Detect** | Scene markers and split points |
| Make it vertical | **Reframe** | Face-tracked 9:16 and 1:1 versions, plus a facecam PiP layout |
| Clean up the sound | **Audio Clean-up** | Hiss removal, even loudness, music ducking, beat markers |
| Make it look good | **Color** | Exposure readout, 8 bundled looks and a before/after preview |
| Add B-roll and titles | **B-roll** | Local library matches by keyword and lower-third title cards |
| Add a speed ramp | **Edit Machine** | 16 ramp presets on a draggable speed graph — baked video with audio kept in sync |
| Cut out a subject | **Rotoscope** | Click the subject once; SAM 2.1 tracks it (up to 16 objects) and exports a cutout + matte |
| Break down a Reel you like | **Reel Recipe** | Shot list, b-roll, cuts, colour Look, sound and stems, captions and overlays — plus a rebuilt draft, EDL and step-by-step Resolve guide, from a video file you already have |
| Check before posting | **Quality Check** | Loudness, black frames, freezes and caption overlaps in one report |
| Export | **Export** | YouTube, Shorts and review presets — or trim silence and export in one go |
| Finish a whole folder | **Batch** | Runs captions, cutting, reframing, checks and exports for every clip in a folder |
| Change the caption look | **Style Studio** | 42 ready-made caption looks with live preview, 16:9 and 9:16, export styled ASS or burned MP4 |
| Run ResolveKit inside Resolve | **Resolve menu scripts** | Add captions, place subtitles, add markers and ramps from Workspace › Scripts |
| Free up disk space | **Free up space** | See what old outputs and speech models use and clear them — your footage is never touched |

## Quick start

Works on **Windows 10/11**, **Python 3.11+**, **ffmpeg** and **DaVinci Resolve 21** (free is
fine; most tools also work with Resolve closed).

1. **Download** the [v0.1.2 release zip](https://github.com/virk404/resolve-kit/releases/download/v0.1.2/resolve-kit-v0.1.2.zip)
   and unzip it anywhere (or `git clone https://github.com/virk404/resolve-kit.git`).
2. **Double-click `Setup.cmd`** (one time). It checks for Python 3.11 and ffmpeg — and offers to
   install either with winget, asking you first — installs the free Python packages, creates
   your settings file, looks for DaVinci Resolve, copies the menu scripts into Resolve and
   prints a plain readiness check. Nothing is uploaded.
3. **Double-click `ResolveKit.cmd`** to open the studio in your browser. Start on **Home** and
   pick what you want to do. The first time you use subtitles the speech model downloads once
   (about 3 GB; or press **Download speech model now** on Home and choose a smaller model under
   **More options**). After that everything works offline.

`START-HERE.txt` in the folder repeats these steps in plain words. Using Resolve? Open your
project and look under **Workspace › Scripts** for the ResolveKit menu scripts.

Want audio stems and on-screen text in **Reel Recipe**? Those two extras are optional and
installed separately with `pip install -r requirements-optional.txt` (Demucs + RapidOCR).
Everything else works without them.

## Screenshots

![ResolveKit Studio — Home](docs/screenshots/overview.png)

| Style Studio — 42 caption looks | Edit Machine — speed ramps, audio kept, beat/cut anchors |
|---|---|
| ![Style Studio](docs/screenshots/style-studio.png) | ![Edit Machine](docs/screenshots/edit-machine.png) |

| Rotoscope — SAM 2.1, multiple objects + brush | Color — looks and grading tools |
|---|---|
| ![Rotoscope](docs/screenshots/rotoscope.png) | ![Color](docs/screenshots/color.png) |

![Reel Recipe — breakdown, ready-to-use files, rebuilt draft and storyboard](docs/screenshots/reel-recipe.png)

## FAQ

**Do I need DaVinci Resolve Studio?**
No. Everything works with Resolve 21 free. Inside Resolve, the 13 `kit_*` menu scripts run from
Workspace › Scripts; the standalone tools run on their own and give you files to import (SRT,
EDL, MP4). The only Studio-only extra is connecting to Resolve from a terminal — see
[docs/RESOLVE-FREE.md](docs/RESOLVE-FREE.md).

**Is anything uploaded? Do I need an API key?**
No. Everything runs locally on your PC, and there are no accounts, API keys or cloud services.
The only time the internet is used is the one-time download of Python packages and the speech
model.

**How does Reel Recipe work? Does it download Reels for me?**
No. ResolveKit never downloads from Instagram or any other site — you pick a Reel file you
already saved on your PC. The breakdown, rebuilt draft, EDL, captions and step-by-step guide
are all made locally. Audio stems (Demucs) and on-screen text reading (RapidOCR) need the
optional `pip install -r requirements-optional.txt`; without them those sections are skipped
with a note. Speech transcription uses only a Whisper model that is already on this PC, so
Reel Recipe never starts a surprise download.

**Why does the first caption run download about 3 GB?**
That is the default "Best" speech model (Whisper large-v3). Choose **Quick** under Caption
accuracy (~0.5 GB) or press **Download speech model now** on Home so it is ready before you
need it. Once downloaded, captions work offline.

**How do I know everything is installed?**
Open **Setup & Help** in the studio: each card (video engine, Resolve menu scripts, speech model,
Resolve folder) shows Ready or To do and has a button that fixes it. **Run full check** prints
the detailed report.

**Where do my files go?**
Outputs land under `state\` (captions, cut lists, exports, reports, Reel Recipe folders in
`state\recipes\<slug>\`). Rotoscope projects live in `..\Rotoscope\projects\`. Use **Batch › Free
up space** to clear old outputs or models, and **Delete** on a Reel Recipe card to remove that
recipe — your source footage, settings and installed scripts are never touched.

**I only see the basics. Where are all the settings?**
The studio opens in **Simple** mode. Switch to **Advanced** in the sidebar footer to see every
option, or press **More options (advanced)** on any tool. The choice is remembered.

**Can I use it from a terminal or let an AI agent drive it?**
Yes. See [docs/CLI.md](docs/CLI.md) and [docs/AI-AGENTS.md](docs/AI-AGENTS.md) (includes the
Agent Skill and the optional local MCP server).

## Limits

- Windows 10/11 and DaVinci Resolve 21 are the supported setup (developed and tested on Resolve
  21.0.4 free).
- **Hinglish and Punjabi** are romanized from Devanagari / Gurmukhi. Hinglish uses a large
  everyday word and loanword map; Punjabi is character-level, so check names and rare words.
- **Speed ramps:** the baked MP4 with retimed audio is the reliable path; native retime inside
  free Resolve is best-effort and falls back to `RAMP` markers.
- **Rotoscope** needs the optional SAM 2.1 setup (PyTorch + SAM 2.1 checkpoints, about 1.2 GB)
  and a GPU is strongly recommended; `python cli\roto.py --status` tells you what is ready.
- **Reel Recipe** matches and guesses (Look, caption style, speed-ramp moments, SFX) are
  starting points to check by eye and ear, not certainties. Stems and on-screen text need the
  optional `requirements-optional.txt` add-ons; long Reels take a few minutes on CPU.
- **Titles and captions** rendered as styled ASS/MP4 are baked files; use SRT on ST1 or
  `kit_12` Text+ titles if you need to edit text inside Resolve.
- Free Resolve relinks imported EDLs by filename — keep the source clips in the Media Pool.

## For developers & AI agents

- [docs/CLI.md](docs/CLI.md) — every CLI tool, flag, output folder, the cleaner and limits
- [docs/RESOLVE-FREE.md](docs/RESOLVE-FREE.md) — how ResolveKit works with Resolve 21 free
- [docs/AI-AGENTS.md](docs/AI-AGENTS.md) — repo layout, ground rules, API surface, Agent Skill
  and local MCP server
- [CHANGELOG.md](CHANGELOG.md) — what changed in each release
- [CONTRIBUTORS.md](CONTRIBUTORS.md) · [CREDITS.md](CREDITS.md) · [LICENSE](LICENSE)

## Support ResolveKit

ResolveKit is free and open source under the MIT licence, and the toolkit stays free.
If it saves you time on real edits:

- **Sponsor on GitHub** — [github.com/sponsors/virk404](https://github.com/sponsors/virk404)
  (the **Sponsor** button at the top of this repository uses the same link).
- **Custom work** — caption style packs, new presets, Resolve automation or pipeline tweaks for
  your channel or studio. Open an issue titled `Custom work`.
- **Star and share** — stars help other editors find the project.

Sponsorship is optional. Nothing in the toolkit is locked behind a paywall.

## Credits

Built by [@virk404](https://github.com/virk404), co-developed with the **DeepSeek V4.1 Flash**
AI pair-programmer. See [CONTRIBUTORS.md](CONTRIBUTORS.md) for the people (and AI) behind the
project and [CREDITS.md](CREDITS.md) for the libraries, tools, fonts and models it builds on.

If this project saved you some time, a ⭐ on the repo helps other editors find it.
