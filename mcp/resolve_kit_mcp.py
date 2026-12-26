"""Minimal local MCP server for resolve-kit (stdio, Python standard library only).

Exposes four tools backed by the existing CLI scripts:
  captions  -> cli/captions.py
  autocut   -> cli/autocut.py
  reframe   -> cli/reframe.py
  qc        -> cli/qc.py

Run:
  python mcp/resolve_kit_mcp.py

Nothing is uploaded and no API keys are used. The server only runs the allowlisted
scripts above from this checkout, with argv lists (never a shell).
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

SERVER_NAME = "resolve-kit"
SERVER_VERSION = "0.1.0"
LATEST_PROTOCOL = "2025-06-18"
SUPPORTED_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_TIMEOUT_SECONDS = 3600

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "cli"

CAPTION_MODES = ("english", "hinglish", "punjabi", "auto")
WHISPER_MODELS = ("tiny", "base", "small", "medium", "large-v3")
ASPECT_RE = re.compile(r"^\d{1,3}:\d{1,3}$")


class ToolArgError(ValueError):
    """Invalid tool arguments (reported to the client as a tool error)."""


def _text(value, name, *, required=False, allow_empty=False):
    if value is None:
        if required:
            raise ToolArgError("%s is required" % name)
        return None
    if not isinstance(value, str):
        raise ToolArgError("%s must be a string" % name)
    value = value.strip()
    if not value and not allow_empty:
        if required:
            raise ToolArgError("%s must not be empty" % name)
        return None
    return value


def _bool(value, name, default=False):
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ToolArgError("%s must be true or false" % name)
    return value


def _number(value, name, *, minimum=None, maximum=None):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ToolArgError("%s must be a number" % name)
    value = float(value)
    if not math.isfinite(value):
        raise ToolArgError("%s must be a finite number" % name)
    if minimum is not None and value < minimum:
        raise ToolArgError("%s must be >= %s" % (name, minimum))
    if maximum is not None and value > maximum:
        raise ToolArgError("%s must be <= %s" % (name, maximum))
    return value


def _integer(value, name, *, minimum=None, maximum=None):
    num = _number(value, name, minimum=minimum, maximum=maximum)
    if num is None:
        return None
    if not num.is_integer():
        raise ToolArgError("%s must be an integer" % name)
    return int(num)


def _path(value, name, *, required=False, must_exist=False):
    raw = _text(value, name, required=required)
    if raw is None:
        return None
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    path = path.resolve()
    if must_exist and not path.is_file():
        raise ToolArgError("%s not found: %s" % (name, path))
    return str(path)


def _add_flag(argv, flag, value):
    if value is not None:
        argv.extend([flag, str(value)])


def build_captions_argv(args):
    argv = ["--input", _path(args.get("input"), "input", required=True, must_exist=True)]
    mode = _text(args.get("mode"), "mode")
    if mode is not None:
        if mode not in CAPTION_MODES:
            raise ToolArgError("mode must be one of: %s" % ", ".join(CAPTION_MODES))
        argv += ["--mode", mode]
    model = _text(args.get("model"), "model")
    if model is not None:
        if model not in WHISPER_MODELS:
            raise ToolArgError("model must be one of: %s" % ", ".join(WHISPER_MODELS))
        argv += ["--model", model]
    _add_flag(argv, "--style", _text(args.get("style"), "style"))
    _add_flag(argv, "--style-position", _text(args.get("style_position"), "style_position"))
    _add_flag(argv, "--shorts-style", _text(args.get("shorts_style"), "shorts_style"))
    _add_flag(argv, "--outdir", _path(args.get("outdir"), "outdir"))
    _add_flag(argv, "--label", _text(args.get("label"), "label"))
    _add_flag(argv, "--words-per-cue", _integer(args.get("words_per_cue"), "words_per_cue", minimum=1, maximum=50))
    _add_flag(argv, "--shorts-words", _integer(args.get("shorts_words"), "shorts_words", minimum=1, maximum=6))
    if _bool(args.get("snap_beats"), "snap_beats"):
        argv.append("--snap-beats")
    if _bool(args.get("shorts"), "shorts"):
        argv.append("--shorts")
    if _bool(args.get("no_ass"), "no_ass"):
        argv.append("--no-ass")
    return argv


def build_autocut_argv(args):
    argv = ["--input", _path(args.get("input"), "input", required=True, must_exist=True)]
    _add_flag(argv, "--noise-db", _number(args.get("noise_db"), "noise_db", minimum=-90, maximum=0))
    _add_flag(argv, "--min-silence", _number(args.get("min_silence"), "min_silence", minimum=0.01, maximum=60))
    _add_flag(argv, "--pad", _number(args.get("pad"), "pad", minimum=0, maximum=10))
    _add_flag(argv, "--min-keep", _number(args.get("min_keep"), "min_keep", minimum=0, maximum=60))
    _add_flag(argv, "--out", _path(args.get("out"), "out"))
    return argv


def build_reframe_argv(args):
    argv = ["--input", _path(args.get("input"), "input", required=True, must_exist=True)]
    aspect = _text(args.get("aspect"), "aspect") or "9:16"
    if not ASPECT_RE.match(aspect):
        raise ToolArgError("aspect must look like 9:16 or 1:1")
    a, b = (int(x) for x in aspect.split(":"))
    if a <= 0 or b <= 0:
        raise ToolArgError("aspect values must be positive")
    argv += ["--aspect", "%d:%d" % (a, b)]
    _add_flag(argv, "--width", _integer(args.get("width"), "width", minimum=64, maximum=4320))
    _add_flag(argv, "--out", _path(args.get("out"), "out"))
    _add_flag(argv, "--pip", _path(args.get("pip"), "pip", must_exist=True))
    if _bool(args.get("no_detect"), "no_detect"):
        argv.append("--no-detect")
    if _bool(args.get("safe"), "safe"):
        argv.append("--safe")
    return argv


def build_qc_argv(args):
    argv = ["--input", _path(args.get("input"), "input", required=True, must_exist=True)]
    _add_flag(argv, "--srt", _path(args.get("srt"), "srt", must_exist=True))
    return argv


TOOLS = [
    {
        "name": "captions",
        "description": (
            "Generate local captions for a video or audio file with faster-whisper. Modes: "
            "english, hinglish (Hindi speech -> natural Roman Hinglish), punjabi (Punjabi speech "
            "-> Roman Punjabi), auto. Writes SRT, VTT, ASS, word timings and latest_captions.json "
            "under state\\captions (or outdir). Optional caption style, beat-synced cues and a "
            "YouTube Shorts pack. No uploads or API keys. On Resolve free, import the SRT or run "
            "kit_06/kit_12 inside Resolve."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "input": {"type": "string", "description": "Video or audio file path (absolute recommended)."},
                "mode": {"type": "string", "enum": list(CAPTION_MODES), "description": "Caption language mode."},
                "model": {"type": "string", "enum": list(WHISPER_MODELS), "description": "Whisper model override; small/tiny are faster on first run."},
                "style": {"type": "string", "description": "Caption Style Studio preset id, e.g. viral-glow-word."},
                "style_position": {"type": "string", "enum": ["lower", "center", "upper"]},
                "shorts": {"type": "boolean", "description": "Also build the 9:16 YouTube Shorts pack zip."},
                "snap_beats": {"type": "boolean", "description": "Snap cue boundaries to detected musical beats."},
                "shorts_style": {"type": "string", "description": "Style preset for the Shorts ASS."},
                "shorts_words": {"type": "integer", "minimum": 1, "maximum": 6, "description": "Max words per Shorts cue."},
                "words_per_cue": {"type": "integer", "minimum": 1, "maximum": 50},
                "outdir": {"type": "string", "description": "Output folder (default: state\\captions)."},
                "label": {"type": "string", "description": "Output name stem (default: input file stem)."},
                "no_ass": {"type": "boolean", "description": "Skip the plain ASS file."},
            },
            "required": ["input"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
    },
    {
        "name": "autocut",
        "description": (
            "Detect silence in a clip and write an EDL keep-list under state\\edl (or --out), "
            "with kept/removed duration stats. Standalone and local; on Resolve free import the "
            "EDL via File > Import > Timeline with the source clip in the Media Pool."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "input": {"type": "string", "description": "Video or audio file path."},
                "noise_db": {"type": "number", "minimum": -90, "maximum": 0, "description": "Silence threshold in dB (default from config, about -35)."},
                "min_silence": {"type": "number", "minimum": 0.01, "maximum": 60, "description": "Minimum silence length in seconds (default about 0.35)."},
                "pad": {"type": "number", "minimum": 0, "maximum": 10, "description": "Seconds of padding kept around each cut."},
                "min_keep": {"type": "number", "minimum": 0, "maximum": 60, "description": "Minimum kept segment length in seconds."},
                "out": {"type": "string", "description": "Optional EDL output path."},
            },
            "required": ["input"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "reframe",
        "description": (
            "Render a face-tracked vertical, square or custom-aspect video from a source clip, "
            "or build a gameplay + facecam PiP layout. Outputs MP4 under state\\variants (or out). "
            "Falls back to a center crop if OpenCV 4.x is missing or no face is found."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "input": {"type": "string", "description": "Source video path."},
                "aspect": {"type": "string", "description": "Output aspect as width:height, e.g. 9:16 or 1:1.", "default": "9:16"},
                "width": {"type": "integer", "minimum": 64, "maximum": 4320, "description": "Output width in pixels (default 1080)."},
                "out": {"type": "string", "description": "Optional MP4 output path."},
                "pip": {"type": "string", "description": "Facecam file for the gameplay PiP layout."},
                "no_detect": {"type": "boolean", "description": "Center crop and skip face tracking."},
                "safe": {"type": "boolean", "description": "Render a 10-second safe-area guide preview instead."},
            },
            "required": ["input"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "qc",
        "description": (
            "Run a local QC audit on a clip: loudness, black frames, freeze frames, and optional "
            "caption checks when an SRT is provided. Prints the verdict and saves the full report "
            "under state\\reports."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "input": {"type": "string", "description": "Video file path to audit."},
                "srt": {"type": "string", "description": "Optional SRT file for caption audit."},
            },
            "required": ["input"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
]

_BUILDERS = {
    "captions": build_captions_argv,
    "autocut": build_autocut_argv,
    "reframe": build_reframe_argv,
    "qc": build_qc_argv,
}


def run_cli(tool, argv, timeout=DEFAULT_TIMEOUT_SECONDS):
    """Run one allowlisted CLI script and return a JSON-serialisable result."""
    script = CLI / ("%s.py" % tool)
    cmd = [sys.executable, str(script)] + list(argv)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    started = time.monotonic()
    try:
        cp = subprocess.run(
            cmd,
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=creationflags,
        )
        return {
            "ok": cp.returncode == 0,
            "tool": tool,
            "exit_code": cp.returncode,
            "duration_sec": round(time.monotonic() - started, 2),
            "stdout": cp.stdout,
            "stderr": cp.stderr,
        }
    except subprocess.TimeoutExpired as exc:
        def _as_text(value):
            if value is None:
                return ""
            if isinstance(value, bytes):
                return value.decode("utf-8", "replace")
            return str(value)

        return {
            "ok": False,
            "tool": tool,
            "exit_code": None,
            "duration_sec": round(time.monotonic() - started, 2),
            "stdout": _as_text(exc.stdout),
            "stderr": _as_text(exc.stderr) + ("\n" if exc.stderr else "") + "Timed out after %s seconds." % timeout,
        }
    except OSError as exc:
        return {
            "ok": False,
            "tool": tool,
            "exit_code": None,
            "duration_sec": round(time.monotonic() - started, 2),
            "stdout": "",
            "stderr": "Could not start CLI: %s" % exc,
        }


def call_tool(name, arguments):
    """Execute a tool call and return an MCP CallToolResult."""
    if not isinstance(arguments, dict):
        arguments = {}
    builder = _BUILDERS.get(name)
    if builder is None:
        raise KeyError(name)
    try:
        argv = builder(arguments)
    except ToolArgError as exc:
        return _tool_error(name, str(exc))
    result = run_cli(name, argv)
    return {
        "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
        "structuredContent": result,
        "isError": not result["ok"],
    }


def _tool_error(name, message):
    result = {"ok": False, "tool": name, "error": message}
    return {
        "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
        "structuredContent": result,
        "isError": True,
    }


def _rpc_error(msg_id, code, message):
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def handle_request(message):
    """Handle one decoded JSON-RPC message. Returns a response dict or None for notifications."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return _rpc_error(message.get("id") if isinstance(message, dict) else None, -32600, "Invalid Request")

    method = message["method"]
    params = message.get("params") or {}
    has_id = "id" in message
    msg_id = message.get("id")

    if method.startswith("notifications/"):
        return None

    if method == "initialize":
        requested = params.get("protocolVersion") if isinstance(params, dict) else None
        version = requested if requested in SUPPORTED_PROTOCOLS else LATEST_PROTOCOL
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": (
                    "Local resolve-kit tools for DaVinci Resolve 21 on Windows. All work runs on "
                    "this machine (no uploads, no API keys). Pass absolute clip paths. Tools: "
                    "captions, autocut, reframe, qc. Resolve free cannot be scripted from outside "
                    "the app; generated SRT/EDL/MP4 files are imported in Resolve's UI."
                ),
            },
        }

    if not has_id:
        return None

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        if not isinstance(params, dict):
            return _rpc_error(msg_id, -32602, "Invalid params")
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if name not in _BUILDERS:
            return _rpc_error(msg_id, -32602, "Unknown tool: %s" % name)
        if not isinstance(arguments, dict):
            return _rpc_error(msg_id, -32602, "Tool arguments must be an object")
        return {"jsonrpc": "2.0", "id": msg_id, "result": call_tool(name, arguments)}

    return _rpc_error(msg_id, -32601, "Method not found: %s" % method)


def _configure_stdio():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main():
    _configure_stdio()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            response = _rpc_error(None, -32700, "Parse error")
        else:
            if isinstance(message, list):
                response = _rpc_error(None, -32600, "Batch requests are not supported")
            else:
                response = handle_request(message)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
