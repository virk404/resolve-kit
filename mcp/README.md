# resolve-kit MCP server (optional)

A tiny **local** [Model Context Protocol](https://modelcontextprotocol.io) server that lets an
AI agent run four resolve-kit tools on your machine:

| MCP tool | Runs | What you get |
|---|---|---|
| `captions` | `cli\captions.py` | English / Hinglish / Roman Punjabi captions (SRT, VTT, ASS, words, optional style + Shorts pack) |
| `autocut` | `cli\autocut.py` | Silence keep-list EDL |
| `reframe` | `cli\reframe.py` | 9:16 / 1:1 / custom / PiP MP4 variants |
| `qc` | `cli\qc.py` | Loudness, black/freeze frames and caption audit report |

It is one Python file with **no extra dependencies** (standard library only), speaks MCP over
stdio, never uploads footage and never asks for an API key. It only runs the four allowlisted
scripts above from this checkout, with argument lists (no shell).

For the full toolkit (speed ramps, rotoscope, render presets, audio, color, B-roll, wizard...)
use the [Agent Skill](../skills/resolve-kit/SKILL.md) or the CLI directly.

## Requirements

- Windows, Python 3.11+ on PATH, `ffmpeg` on PATH
- The resolve-kit dependencies: `python -m pip install -r requirements.txt`
- A clip on disk. **Use absolute paths** in tool calls (e.g. `C:\clips\reel.mp4`).

## Test it quickly

```powershell
# From the resolve-kit folder: send an MCP initialize + tools/list handshake
@'
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"smoke","version":"0"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}
'@ | python .\mcp\resolve_kit_mcp.py
```

## Claude Code

```powershell
# 1. Register the MCP server (use the full path to this checkout)
claude mcp add resolve-kit -- python "C:\path\to\resolve-kit\mcp\resolve_kit_mcp.py"

# 2. Optional: install the Agent Skill for the full toolkit
New-Item -ItemType Directory -Force "$env:USERPROFILE\.claude\skills" | Out-Null
Copy-Item -Recurse -Force .\skills\resolve-kit "$env:USERPROFILE\.claude\skills\resolve-kit"
```

Then ask Claude: *"Use resolve-kit to add Hinglish captions to `C:\clips\reel.mp4`, check the result with QC and tell me where the files are."*

## Codex

```powershell
# 1. Optional: install the Agent Skill for the full toolkit
New-Item -ItemType Directory -Force "$env:USERPROFILE\.agents\skills" | Out-Null
Copy-Item -Recurse -Force .\skills\resolve-kit "$env:USERPROFILE\.agents\skills\resolve-kit"
```

Add this to `%USERPROFILE%\.codex\config.toml` (use the full path to this checkout):

```toml
[mcp_servers.resolve-kit]
command = "python"
args = ["C:\\path\\to\\resolve-kit\\mcp\\resolve_kit_mcp.py"]
```

Restart Codex after changing `config.toml`.

## Other MCP clients

Use the same command/args in any stdio MCP client:

```json
{
  "mcpServers": {
    "resolve-kit": {
      "command": "python",
      "args": ["C:\\path\\to\\resolve-kit\\mcp\\resolve_kit_mcp.py"]
    }
  }
}
```

On Windows, use `py` or the full path to `python.exe` if `python` is not on the client's PATH.

## Notes

- Captions are written to `state\captions\` (`outdir` overrides), autocut EDLs to `state\edl\`,
  reframe MP4s to `state\variants\` and QC reports to `state\reports\` unless a tool argument
  gives an explicit output path. Relative paths are resolved against the resolve-kit folder.
- On Resolve 21 **free**, external scripting is Studio-only. The MCP tools therefore generate
  files for Resolve's UI; inside Resolve, use the `kit_*` scripts under **Workspace > Scripts**
  (`kit_06` for SRT, `kit_12` for styled Text+ captions, `kit_13` for ramps, `kit_14` for
  rotoscope).
- Each call has a 1-hour server-side timeout. The captions tool may download the Whisper model on
  its first run; pass `"model": "small"` or `"tiny"` for faster iteration.
- `python tests\test_mcp_wrapper.py` runs the wrapper tests. Add `--integration` to also run a
  real `qc` call on `tests\media\sample_main.mp4` when that sample exists.
