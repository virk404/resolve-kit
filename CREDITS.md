# Credits

## Author

- **virk404** — product direction, video-editing workflows, UI/UX design, web development, testing.

## Co-developed with AI

Parts of the code, tests and documentation were written and refined in pair-programming sessions with
**OpenCode** (<https://opencode.ai>), an open-source AI coding agent, running the **DeepSeek V4.1
Flash** model. Every change was directed and reviewed by the author.

## Open-source tools and libraries

- **FFmpeg / ffprobe** — video and audio processing, rendering, caption burn-in (LGPL/GPL, depending on build).
- **faster-whisper** — local speech-to-text runtime (MIT), running OpenAI **Whisper large-v3** weights.
- **SAM 2.1** (Segment Anything Model 2, Meta AI) — rotoscope segmentation; code and weights under Meta's SAM 2.1 license.
- **PyTorch / torchvision** — runtime for SAM 2.1 (BSD-3-Clause).
- **librosa** — beat tracking for caption and speed-ramp snapping (ISC).
- **OpenCV** (`opencv-python`) — face detection for auto-reframe (Apache-2.0).
- **Pillow** — image handling (HPND).
- **NumPy** — numerical core (BSD-3-Clause).
- **DaVinci Resolve** — Blackmagic Design. The `kit_*` scripts run inside Resolve free through
  `Workspace > Scripts`; CLI tools produce standard files (SRT, ASS, EDL, MP4, LUT) for import.

## Fonts

The bundled caption fonts in `fonts/` come from the Google Fonts repository
(<https://github.com/google/fonts>) under the SIL Open Font License 1.1 or Apache License 2.0.
The full per-family list is in [`fonts/FONTS.md`](fonts/FONTS.md).

## Built-in Look LUTs

The 8 procedural `.cube` looks in `luts/` are generated locally by `tools/make_luts.py` — no
third-party LUTs are bundled.

## Runtime

No cloud APIs, no accounts, no tracking, and no third-party services at runtime — everything runs
on your machine.
