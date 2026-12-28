# Contributing to ResolveKit

Thanks for helping. ResolveKit is a local-first toolkit for DaVinci Resolve on Windows. Everything runs on the user's own PC: no cloud uploads, no accounts, no API keys. Please keep it that way.

## Before you start

- Windows 10/11, Python 3.11+, ffmpeg, and DaVinci Resolve 21 (the free edition is fine).
- Read the README quick start and the Limits section first, so you know what is supported.
- For a bug, open an issue with your Windows version, Resolve version, the tool you used, and the exact steps that broke. Never attach private footage; a short test clip or a screenshot is enough.

## Making a change

1. Fork the repo and create a branch from `main`.
2. Keep the change small and focused on one tool or one fix.
3. Match the existing style. Simple, readable code beats clever code.
4. If you change behaviour, update the README or docs in the same pull request.
5. Run the existing tests in `tests/` if your change touches code, and say in the PR what you tested and on what setup.
6. For UI changes, add a before/after screenshot.

## Pull requests

- Explain what changed, why, and how you tested it.
- Hinglish and Punjabi caption fixes are especially welcome: include the original line, what ResolveKit produced, and what it should produce.
- By contributing, you agree your work is released under the MIT licence in `LICENSE`.
