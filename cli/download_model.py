"""Download a faster-whisper speech model into the local Hugging Face cache.

Run:  python cli/download_model.py --model large-v3

The model is fetched once and then reused offline by Captions, Text Edit and
Batch. Nothing else is uploaded.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib import cleaner  # noqa: E402
from lib import config as cfgmod  # noqa: E402

MODELS = ("tiny", "base", "small", "medium", "large-v3")
REPOS = {m: "Systran/faster-whisper-" + m for m in MODELS}


def download(model: str) -> int:
    repo = REPOS[model]
    hub = cleaner.hf_hub_dir()
    print("Speech model: %s" % model, flush=True)
    print("Source: %s" % repo, flush=True)
    print("Save to: %s" % hub, flush=True)
    print("This is a one-time download. Keep this window open until it finishes.", flush=True)
    try:
        from huggingface_hub import HfApi, hf_hub_download
    except Exception as exc:
        print("The download helper is missing (%s). Run Setup.cmd again to install it." % exc, flush=True)
        return 1
    started = time.time()
    try:
        files = HfApi().list_repo_files(repo_id=repo, repo_type="model")
    except Exception as exc:
        print("Could not reach the model server: %s" % exc, flush=True)
        print("Check your internet connection and try again.", flush=True)
        return 1
    files = sorted(files)
    print("Files to download: %d" % len(files), flush=True)
    for i, name in enumerate(files, 1):
        print("[%d/%d] %s" % (i, len(files), name), flush=True)
        try:
            hf_hub_download(repo_id=repo, filename=name, repo_type="model")
        except Exception as exc:
            print("Download failed while fetching %s: %s" % (name, exc), flush=True)
            print("Check your internet connection and try again.", flush=True)
            return 1
    cached = [m for m in cleaner.whisper_models() if model.lower() in str(m.get("name", "")).lower()]
    total = sum(int(m.get("bytes") or 0) for m in cached)
    mins = (time.time() - started) / 60.0
    print("Downloaded %s in %.1f min (%s on disk)." % (model, mins, cleaner.human_size(total)), flush=True)
    print("Done. Captions will now run fully offline with '%s'." % model, flush=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Download a faster-whisper speech model for offline use.")
    ap.add_argument("--model", default=None, help="tiny, base, small, medium or large-v3 (default: config.json whisper.model)")
    args = ap.parse_args(argv)
    cfg = cfgmod.load_config()
    model = (args.model or cfg.get("whisper", {}).get("model") or "large-v3").strip()
    if model not in MODELS:
        print("Unknown speech model: %s (choose from %s)" % (model, ", ".join(MODELS)), flush=True)
        return 2
    try:
        return download(model)
    except KeyboardInterrupt:
        print("\nDownload cancelled.", flush=True)
        return 130


if __name__ == "__main__":
    sys.exit(main())
