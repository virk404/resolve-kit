# ResolveKit on DaVinci Resolve 21 free

Everything here was checked on **DaVinci Resolve 21.0.4 free**. ResolveKit works fully with
the free edition; you never need Studio.

## Two ways into Resolve on the free edition

- **Inside Resolve — Workspace › Scripts.** The free edition runs installed `kit_*` menu scripts
  on the open project. Resolve executes them directly (no `__file__`), so each script finds the
  ResolveKit folder through `%APPDATA%` and the `_resolve_kit_root.txt` marker written by
  Setup.cmd / `install.ps1`. Scripts that act on the timeline work here: `kit_01` bins,
  `kit_03/04/05` captions, `kit_06` place the latest SRT on ST1, `kit_12` styled Text+ captions,
  `kit_07/08/09/10` markers, `kit_13` speed ramp, `kit_14` rotoscope cutout, `kit_15` reel recipe.
- **From a terminal / CLI.** Connecting to Resolve from outside needs the Studio-only external
  scripting API, so CLI flags like `--place`, `--import`, `--markers` and `render.py --version`
  cannot reach an open Resolve on free. They print a hint instead of failing, and the CLI tools
  still write the files (SRT, ASS, EDL, MP4) for you to import through Resolve's own menus.

## Every tool works standalone

| Result | File | Bring it into Resolve free |
|---|---|---|
| Captions | `state/captions/<name>.srt` (or `--outdir`) | Import SRT to the Media Pool, drop it on a subtitle track |
| Styled captions (42 looks, incl. animated) | `state/captions/<name>.<style>.ass`, `state/renders/` MP4 | Rendered file — the look is baked in. Keep the plain SRT on ST1 when you need editable text |
| Styled captions as Text+ | `kit_12` inside Resolve (`Workspace › Scripts`) | Editable in Resolve — native Text+ titles above V1 |
| Speed ramp (Edit Machine) | `state/ramps/<name>_<preset>_<kf>kf[_reels]_<hash>.mp4` + `.edl` + `.json` | Rendered file — import the baked MP4 / EDL, or run `kit_13` for `RAMP` markers and native retime |
| Rotoscope (SAM 2.1) | `Rotoscope/projects/<name>_<hash>/output/` alpha MOV, matte MP4, preview MP4 | Rendered files — import the alpha MOV over your clip on V2, or run `kit_14` |
| Reel Recipe | `state/recipes/<slug>/` — `recipe.md`, `guide.md`, `draft.mp4`, `draft.edl`, `captions.srt`, `storyboard.jpg`, `stems/` | Import `draft.mp4` or `draft.edl`, import `captions.srt` onto ST1, or run `kit_15` to build a marked-up timeline from the latest recipe |
| Burned captions | `state/captions/<name>.ass` | `ffmpeg -i in.mp4 -vf ass=captions.ass out.mp4` |
| Silence autocut | `state/edl/<name>_autocut.edl` | Put the source clip in the Media Pool, then File › Import › Timeline |
| Scene split | `state/edl/<name>_scenes.edl` | Same as above |
| Text-based edit | `state/textcut/<name>_textcut.edl` + `.srt` | Same as above, then import the SRT |
| Vertical / square / PiP | `state/variants/*.mp4` | Ready to use as-is |
| Audio clean / duck / beats | `state/audio/*` | Ready to use |
| Graded / reviewed / preset renders | `state/renders/*.mp4`, `state/color/*` | Ready to use |

## Caption flow on free

1. Run `kit_03`, `kit_04` or `kit_05` from **Workspace › Scripts** (English, Hinglish, Punjabi).
   A console window opens, Whisper runs locally and writes SRT, VTT, ASS, word timings and the
   V1 map into `state/`.
2. Wait for the console to finish.
3. Run `kit_06_import_latest_srt.py` to place the newest SRT on subtitle track 1 (ST1) — plain,
   light and editable.
4. For styled captions that stay editable inside Resolve, run
   `kit_12_styled_textplus_captions.py` instead. It inserts native **Text+** titles on a free
   video track above V1 using the look from your latest captions run or Style Studio.

## Menu scripts

Installed by Setup.cmd, `install.ps1` or **Setup & Help › Install menu scripts** into
`%APPDATA%\Blackmagic Design\DaVinci Resolve\Support\Fusion\Scripts\Edit`. Restart Resolve once
after installing or updating them.

- `kit_01` init bins
- `kit_03/04/05` captions EN / Hinglish / Punjabi (new console; exports a V1 map first)
- `kit_06` import latest SRT to ST1
- `kit_07/08` silence / scene markers on the first V1 clip
- `kit_09` V1 cut markers
- `kit_10` clear markers
- `kit_12` place the latest captions as styled native Text+ titles on an empty video track above
  V1 (optional `--style <id>`, `--max N`, `--offset sec`, `--static` from a command line).
  Animated styles get Fusion `Size` / `Alpha1` expressions on each Text+ title; per-word builds,
  keyword boxes, plate tilt and the ring stay in the rendered ASS/MP4 path.
- `kit_13` speed ramp — reads `state/ramps/latest.json`, adds Orange `RAMP <speed>x` markers at
  each keyframe, and tries the native retime hooks (`SetSpeed` / `SetProperty("Speed")` /
  `SetTimeRemapSpeed`) on the selected clip (or first V1 clip). Free Resolve may not expose a
  speed setter — then it still adds the markers, prints a note and points at the baked MP4 + EDL.
  Never fails hard. Baked clips keep audio when the source has sound; `--no-audio` gives a
  video-only bake. For 9:16 reels import the baked 720×1280 MP4 (or set the timeline to 9:16
  first) since retiming does not change the timeline aspect ratio.
- `kit_14` rotoscope — reads `Rotoscope/latest.json`, imports the latest RGBA alpha cutout MOV
  and luma matte MP4 into the Media Pool, finds the matching source clip on V1 (else the first
  V1 clip), places the cutout on V2 above it aligned to the tracked range and adds a Teal `ROTO`
  marker. Resolve free composites the cutout's alpha over V1 — swap, disable or grade the V1 clip
  to change what shows behind the subject. The luma matte stays in the Media Pool for Fusion
  (`MediaIn` → `MatteControl` / `AlphaMask`). Run it on a backup timeline the first time.
- `kit_15` reel recipe — reads `state/recipes/latest.json`, imports the recipe's `draft.mp4`
  into the Media Pool and creates a timeline from it (falling back to the original reel when no
  draft was rendered; reuses the open timeline if it already holds the draft), adds coloured
  markers from the recipe (`BROLL`, `TALK`, `CUT`, `DISSOLVE`, `RAMP`, `SFX?`, `TEXT` or
  `SPEECH`) and places `captions.srt` on ST1 when the recipe produced one. Markers are guidance —
  the edit is still yours. Run it on a backup timeline the first time; it prints one `[kit]`
  line for each step.

These scripts use the in-app `resolve` global, not the external API. When no project or timeline
is open they print a message and exit cleanly.

### `kit_12` notes (Text+ captions)

It inserts on the first empty video track above V1 (adding one if needed), locks the other tracks
while inserting, uses timeline marks for exact cue lengths and clears them afterwards. Cue count
is capped by `captions.textplus_max_clips` (default 120) in `config.json`. Titles are named after
the cue text and coloured Teal; text, font, colour, outline, shadow and position can be changed
per title in the Inspector. The first time you run it, save a copy of the project — it is a
scripted edit, not a manual one.

## Studio-only options

Connecting to Resolve from a terminal needs Studio: CLI `--place` / `--import` / `--markers`,
`cli/render.py --version` and `tests/resolve_live.py`. In the studio these options stay visible
with a *Studio only* badge and point you to the matching menu script; every tool still works when
Resolve is closed.
