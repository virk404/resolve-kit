"""Tests for the optional local MCP wrapper (mcp/resolve_kit_mcp.py).

Run:
  python tests/test_mcp_wrapper.py
  python tests/test_mcp_wrapper.py --integration   # also runs a real QC on tests/media/sample_main.mp4
"""

import argparse
import importlib.util
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MCP_FILE = ROOT / "mcp" / "resolve_kit_mcp.py"

RESULTS = []


def load_server():
    spec = importlib.util.spec_from_file_location("resolve_kit_mcp_under_test", MCP_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check(name, fn):
    t0 = time.time()
    try:
        detail = fn()
        RESULTS.append((name, True, str(detail or "")))
        print("[PASS] %-42s %s" % (name, detail or ""))
    except Exception as exc:
        RESULTS.append((name, False, str(exc)))
        print("[FAIL] %-42s %s" % (name, exc))


def expect_arg_error(fn, needle):
    try:
        fn()
    except Exception as exc:
        if exc.__class__.__name__ != "ToolArgError":
            raise AssertionError("expected ToolArgError, got %s: %s" % (exc.__class__.__name__, exc))
        assert needle.lower() in str(exc).lower(), "message %r missing %r" % (str(exc), needle)
        return str(exc)
    raise AssertionError("expected ToolArgError")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--integration", action="store_true")
    args = ap.parse_args()

    srv = load_server()
    with tempfile.TemporaryDirectory() as tmp:
        clip = Path(tmp) / "my clip.mp4"
        clip.write_bytes(b"not-a-real-video")
        srt = Path(tmp) / "my clip.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nhello\n", encoding="utf-8")

        def t_captions():
            argv = srv.build_captions_argv({
                "input": str(clip), "mode": "hinglish", "model": "small",
                "style": "viral-glow-word", "shorts": True, "snap_beats": True,
                "shorts_words": 3, "no_ass": True,
            })
            assert argv[:2] == ["--input", str(clip.resolve())]
            assert argv[argv.index("--mode") + 1] == "hinglish"
            assert argv[argv.index("--model") + 1] == "small"
            assert "--shorts" in argv and "--snap-beats" in argv and "--no-ass" in argv
            assert argv[argv.index("--shorts-words") + 1] == "3"
            return "argv ok (%d args)" % len(argv)

        def t_autocut():
            argv = srv.build_autocut_argv({"input": str(clip), "noise_db": -35, "min_silence": 0.4, "pad": 0.1})
            assert argv[:2] == ["--input", str(clip.resolve())]
            assert argv[argv.index("--noise-db") + 1] == "-35.0"
            assert "--import" not in argv and "--markers" not in argv
            return "argv ok"

        def t_reframe():
            argv = srv.build_reframe_argv({"input": str(clip), "aspect": "1:1", "width": 720})
            assert argv[:2] == ["--input", str(clip.resolve())]
            assert argv[argv.index("--aspect") + 1] == "1:1"
            assert argv[argv.index("--width") + 1] == "720"
            default = srv.build_reframe_argv({"input": str(clip)})
            assert default[default.index("--aspect") + 1] == "9:16"
            return "argv ok"

        def t_qc():
            argv = srv.build_qc_argv({"input": str(clip), "srt": str(srt)})
            assert argv[:2] == ["--input", str(clip.resolve())]
            assert argv[argv.index("--srt") + 1] == str(srt.resolve())
            return "argv ok"

        def t_validation():
            expect_arg_error(lambda: srv.build_captions_argv({}), "input is required")
            expect_arg_error(lambda: srv.build_captions_argv({"input": str(clip), "mode": "klingon"}), "mode must be")
            expect_arg_error(lambda: srv.build_captions_argv({"input": str(clip), "shorts_words": 9}), "shorts_words")
            expect_arg_error(lambda: srv.build_reframe_argv({"input": str(clip), "aspect": "wide"}), "aspect must")
            expect_arg_error(lambda: srv.build_qc_argv({"input": str(Path(tmp) / "missing.mp4")}), "not found")
            return "bad args rejected"

        def t_protocol():
            init = srv.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
            assert init["result"]["protocolVersion"] == "2025-03-26"
            assert init["result"]["serverInfo"]["name"] == "resolve-kit"
            fallback = srv.handle_request({"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {"protocolVersion": "1999-01-01"}})
            assert fallback["result"]["protocolVersion"] == srv.LATEST_PROTOCOL
            assert srv.handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
            names = [t["name"] for t in srv.handle_request({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})["result"]["tools"]]
            assert names == ["captions", "autocut", "reframe", "qc"], names
            unknown_method = srv.handle_request({"jsonrpc": "2.0", "id": 4, "method": "no/such"})
            assert unknown_method["error"]["code"] == -32601
            unknown_tool = srv.handle_request({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "rm", "arguments": {}}})
            assert unknown_tool["error"]["code"] == -32602
            return "initialize/list/errors ok"

        def t_call_tool_mock():
            seen = {}
            original = srv.run_cli

            def fake_run(tool, argv, timeout=None):
                seen["tool"] = tool
                seen["argv"] = argv
                return {"ok": True, "tool": tool, "exit_code": 0, "duration_sec": 0.01, "stdout": "verdict: PASS", "stderr": ""}

            srv.run_cli = fake_run
            try:
                res = srv.handle_request({
                    "jsonrpc": "2.0", "id": 6, "method": "tools/call",
                    "params": {"name": "qc", "arguments": {"input": str(clip), "srt": str(srt)}},
                })["result"]
                assert res["isError"] is False
                assert res["structuredContent"]["stdout"] == "verdict: PASS"
                assert seen["tool"] == "qc" and "--srt" in seen["argv"]
                bad = srv.handle_request({
                    "jsonrpc": "2.0", "id": 7, "method": "tools/call",
                    "params": {"name": "captions", "arguments": {"input": str(clip), "mode": "nope"}},
                })["result"]
                assert bad["isError"] is True and "mode must be" in bad["structuredContent"]["error"]
            finally:
                srv.run_cli = original
            return "tool call + tool error ok"

        def t_stdio():
            lines = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                {"jsonrpc": "2.0", "id": 3, "method": "ping"},
            ]
            proc = subprocess.run(
                [sys.executable, str(MCP_FILE)],
                input="\n".join(json.dumps(x) for x in lines) + "\n",
                capture_output=True, text=True, encoding="utf-8", timeout=30, cwd=str(ROOT),
            )
            assert proc.returncode == 0, proc.stderr
            replies = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
            assert [r.get("id") for r in replies] == [1, 2, 3], replies
            assert replies[0]["result"]["protocolVersion"] == "2025-06-18"
            assert len(replies[1]["result"]["tools"]) == 4
            return "stdio handshake ok"

        check("captions argv", t_captions)
        check("autocut argv (standalone only)", t_autocut)
        check("reframe argv", t_reframe)
        check("qc argv", t_qc)
        check("argument validation", t_validation)
        check("MCP protocol handlers", t_protocol)
        check("tools/call (mocked CLI run)", t_call_tool_mock)
        check("stdio JSON-RPC handshake", t_stdio)

        if args.integration:
            def t_integration():
                sample = HERE / "media" / "sample_main.mp4"
                if not sample.is_file():
                    return "skipped (tests/media/sample_main.mp4 missing; run tests/make_sample.py first)"
                srv.timeout = 180
                res = srv.call_tool("qc", {"input": str(sample)})
                assert res["isError"] is False, res
                out = res["structuredContent"]["stdout"]
                assert "verdict" in out.lower(), out
                return "real QC ok"

            check("real qc integration", t_integration)

    failed = [name for name, ok, _ in RESULTS if not ok]
    print("=" * 64)
    print("%d passed, %d failed" % (len(RESULTS) - len(failed), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
