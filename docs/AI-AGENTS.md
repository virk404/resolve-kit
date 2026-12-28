# For developers & AI agents

ResolveKit is a local-only toolkit: a stdlib Python backend, a no-build vanilla JS studio, plain
Python CLI scripts and DaVinci Resolve menu scripts. No cloud APIs, no API keys, no telemetry.

## Repository layout

| Path | What lives there |
|---|---|
| `app/server.py` | Local HTTP server (`127.0.0.1`) + JSON API; runs tools from `cli/*.py` as jobs |
| `app/static/` | Studio UI: `index.html`, CSS, `js/*.js` (vanilla JS, no bundler) |
| `cli/` | One script per tool (`captions.py`, `autocut.py`, `ramp.py`, `roto.py`, ...); `ALLOWED_TOOLS` is built from this folder |
| `lib/` | Shared logic: config, formats (SRT/ASS/VTT/EDL), cleaner, caption styles, ramps, roto, resolve API, ... |
| `scripts/kit_*.py` | Resolve menu scripts copied into Resolve by `install.ps1` |
| `tools/` | Setup helper (`setup_win.py`), demo GIF builder, font/LUT fetchers |
| `tests/` | Smoke tests (`smoke_all.py`), sample generator, MCP wrapper tests |
| `mcp/` | Optional single-file stdlib MCP server |
| `skills/resolve-kit/` | Agent Skill (`SKILL.md`) describing the toolkit to skill-aware agents |
| `docs/` | This folder plus screenshots and demo GIF |

## Let an AI agent drive it

ResolveKit ships an **[Agent Skill](../skills/resolve-kit/SKILL.md)** for the full 16-tool toolkit
and a tiny local **[MCP server](../mcp/README.md)** for the four most common agent jobs:
`captions`, `autocut`, `reframe` and `qc`. Claude Code, Codex or any MCP-capable agent can call
them; the server is one stdlib-only Python file, runs the same local CLI scripts and never
uploads footage or needs an API key.

```powershell
# Claude Code — register the MCP server (use your real path), then install the skill
claude mcp add resolve-kit -- python "C:\path\to\resolve-kit\mcp\resolve_kit_mcp.py"
New-Item -ItemType Directory -Force "$env:USERPROFILE\.claude\skills" | Out-Null
Copy-Item -Recurse -Force .\skills\resolve-kit "$env:USERPROFILE\.claude\skills\resolve-kit"
```

For Codex, copy `skills\resolve-kit` to `%USERPROFILE%\.agents\skills\resolve-kit` and add the
`[mcp_servers.resolve-kit]` block from [mcp/README.md](../mcp/README.md) to
`%USERPROFILE%\.codex\config.toml`. Then ask:

> *"Use resolve-kit to add Hinglish captions to `C:\clips\reel.mp4`, build a Shorts pack, QC it
> and tell me where the files are."*

## Ground rules for contributors and coding agents

- **Keep IDs stable.** Tool names, CLI flags, JSON keys, route names, preset IDs and caption
  style IDs are part of the public surface. Change display copy freely; never rename an internal
  ID. There are **52 static caption presets + 10 animated** (62 looks) and 16 speed-ramp presets
  (the original 12 IDs stay valid).
- **Plain language in the UI, plain names for people.** The default UI mode is Simple
  (`rk_mode_v1` in `localStorage`); technical fields are tagged `adv` in `tools*.js` /
  `RK.advCls` / `RK.toggleRow` and get the `rk-adv` class, hidden in Simple mode until the page
  gets `show-adv`. Text Edit, Batch and Home use plain labels — keep it that way.
- **Design system.** Flat graphite surfaces, one accent colour via CSS variables, 4 accent
  themes (studio / teal / warm / mono). No gradients, glow, neon or decorative hero art. No
  frontend framework or build step.
- **Local only.** No cloud APIs, no API keys, no uploads. Optional local packages must degrade
  gracefully (missing `librosa`, missing SAM 2.1 checkpoints, no Resolve folder, no timeline,
  missing `demucs` / `rapidocr-onnxruntime` from `requirements-optional.txt`). Reel Recipe speech
  uses only a Whisper model already cached on the PC and never starts a download.
- **Privacy in public files.** Do not put personal names, personal machine paths, or internal
  tooling names in files that ship to GitHub. The AI credit name is **DeepSeek V4.1 Flash**.
- **Windows first.** `Setup.cmd` + `tools/setup_win.py` do the one-time setup: Python 3.11
  (winget offer), pip packages, ffmpeg (winget offer), `config.json` from `config.example.json`,
  Resolve folder detection, `install.ps1`, readiness check. `ResolveKit.cmd` only launches the
  studio. `rk.cmd` forwards to `rk.py`.
- **Don't commit** `config.json`, `state/`, `HANDOFF.md`, `tests/media/`, `Rotoscope/` or
  caches; keep the release zip built from tracked files (`git archive`).

## Verification

```powershell
python -m py_compile app\server.py tools\setup_win.py cli\download_model.py cli\setup_check.py
foreach ($f in Get-ChildItem app\static\js\*.js) { node --check $f.FullName }
python cli\setup_check.py
python tests\smoke_all.py --whisper-model tiny     # or without the flag for the full suite
python tests\test_mcp_wrapper.py
```

`smoke_all.py` covers every tool, the caption engine, the studio server routes, the frontend
tokens, the plain-language UX pass (Simple/Advanced mode, friendly errors, Setup & Help,
`Setup.cmd` and `download_model`) and Reel Recipe (CLI, outputs, `kit_15` markers, live recipe
routes and media safety, UI tokens — no downloads). Regenerate screenshots and the demo GIF
after visible UI changes (see [screenshots/README.md](screenshots/README.md) and
`tools/make_demo_gif.py`).

## API surface (studio server)

- `GET /api/meta` — versions, paths, tools, scripts + deploy status, Resolve status, `ffmpeg`,
  cached speech models, config summary.
- `POST /api/run` `{tool, args, label}` — start a job from `cli/<tool>.py`; `GET /api/job/<id>`
  polls output; `POST /api/stop` cancels.
- `GET /api/disk`, `POST /api/clean`, `POST /api/redeploy`, `POST /api/resolve/detect` (find the
  Resolve install folder and save it in `config.json`).
- Preview/editor endpoints: `/api/color/*`, `/api/reframe/*`, `/api/autocut/*`, `/api/broll/*`,
  `/api/ramps/*`, `/api/roto/*`, `/api/captions/latest`, `/api/styles/*`.
- Reel Recipe endpoints: `GET /api/recipe/latest[?slug=]` (newest or named recipe + saved list),
  `GET /api/recipe/media/<slug>/<relpath>` (only files inside that recipe folder with a media /
  text extension; Range supported for `<video>`), `POST /api/recipe/run` (`input, name, rebuild,
  ocr, stems, speech, tighten, lut, look, ocr_fps`), `POST /api/recipe/open`, `POST
  /api/recipe/delete`. Outputs live in `state/recipes/<slug>/`; `latest.json` feeds `kit_15`.
- `cli/download_model.py --model <tiny|base|small|medium|large-v3>` pre-downloads a
  faster-whisper model into the local Hugging Face cache.

See [CLI.md](CLI.md) for tools, flags and limits, [RESOLVE-FREE.md](RESOLVE-FREE.md) for the
Resolve free edition details, and [CHANGELOG.md](../CHANGELOG.md) for release history.
