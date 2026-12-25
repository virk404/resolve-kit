"""Download the bundled open-license caption fonts (Google Fonts repo, OFL/Apache).

Run from the suite root:  python tools/fetch_fonts.py
The app never calls the internet at runtime; this is a one-time dev/setup helper.
"""

from __future__ import annotations

import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FONT_DIR = ROOT / "fonts"
BASE = "https://raw.githubusercontent.com/google/fonts/main/"

# (family, license, [font files relative to google/fonts])
FAMILIES = [
    ("Anton", "OFL", ["ofl/anton/Anton-Regular.ttf"]),
    ("Bebas Neue", "OFL", ["ofl/bebasneue/BebasNeue-Regular.ttf"]),
    ("Archivo Black", "OFL", ["ofl/archivoblack/ArchivoBlack-Regular.ttf"]),
    ("Poppins", "OFL", [
        "ofl/poppins/Poppins-Regular.ttf", "ofl/poppins/Poppins-Medium.ttf",
        "ofl/poppins/Poppins-SemiBold.ttf", "ofl/poppins/Poppins-Bold.ttf",
        "ofl/poppins/Poppins-ExtraBold.ttf", "ofl/poppins/Poppins-Black.ttf",
        "ofl/poppins/Poppins-Italic.ttf", "ofl/poppins/Poppins-BoldItalic.ttf",
    ]),
    ("Barlow Condensed", "OFL", [
        "ofl/barlowcondensed/BarlowCondensed-Medium.ttf", "ofl/barlowcondensed/BarlowCondensed-SemiBold.ttf",
        "ofl/barlowcondensed/BarlowCondensed-Bold.ttf", "ofl/barlowcondensed/BarlowCondensed-ExtraBold.ttf",
        "ofl/barlowcondensed/BarlowCondensed-Black.ttf", "ofl/barlowcondensed/BarlowCondensed-Italic.ttf",
        "ofl/barlowcondensed/BarlowCondensed-BoldItalic.ttf",
    ]),
    ("Barlow", "OFL", [
        "ofl/barlow/Barlow-Medium.ttf", "ofl/barlow/Barlow-SemiBold.ttf",
        "ofl/barlow/Barlow-Bold.ttf", "ofl/barlow/Barlow-ExtraBold.ttf",
        "ofl/barlow/Barlow-Black.ttf", "ofl/barlow/Barlow-Italic.ttf",
    ]),
    ("DM Serif Display", "OFL", [
        "ofl/dmserifdisplay/DMSerifDisplay-Regular.ttf", "ofl/dmserifdisplay/DMSerifDisplay-Italic.ttf",
    ]),
    ("Permanent Marker", "Apache 2.0", ["apache/permanentmarker/PermanentMarker-Regular.ttf"]),
    ("Luckiest Guy", "Apache 2.0", ["apache/luckiestguy/LuckiestGuy-Regular.ttf"]),
    ("Special Elite", "Apache 2.0", ["apache/specialelite/SpecialElite-Regular.ttf"]),
    ("Bangers", "OFL", ["ofl/bangers/Bangers-Regular.ttf"]),
    ("Russo One", "OFL", ["ofl/russoone/RussoOne-Regular.ttf"]),
    ("Titan One", "OFL", ["ofl/titanone/TitanOne-Regular.ttf"]),
    ("Passion One", "OFL", [
        "ofl/passionone/PassionOne-Regular.ttf", "ofl/passionone/PassionOne-Bold.ttf",
        "ofl/passionone/PassionOne-Black.ttf",
    ]),
    ("Lobster", "OFL", ["ofl/lobster/Lobster-Regular.ttf"]),
    ("Space Mono", "OFL", ["ofl/spacemono/SpaceMono-Regular.ttf", "ofl/spacemono/SpaceMono-Bold.ttf"]),
    ("Kaushan Script", "OFL", ["ofl/kaushanscript/KaushanScript-Regular.ttf"]),
    ("Alfa Slab One", "OFL", ["ofl/alfaslabone/AlfaSlabOne-Regular.ttf"]),
    ("Righteous", "OFL", ["ofl/righteous/Righteous-Regular.ttf"]),
    ("Fjalla One", "OFL", ["ofl/fjallaone/FjallaOne-Regular.ttf"]),
    ("Black Ops One", "OFL", ["ofl/blackopsone/BlackOpsOne-Regular.ttf"]),
    ("Marcellus", "OFL", ["ofl/marcellus/Marcellus-Regular.ttf"]),
    ("Bungee", "OFL", ["ofl/bungee/Bungee-Regular.ttf"]),
    ("Rowdies", "OFL", ["ofl/rowdies/Rowdies-Bold.ttf"]),
    ("Oleo Script", "OFL", ["ofl/oleoscript/OleoScript-Bold.ttf"]),
    ("Yeseva One", "OFL", ["ofl/yesevaone/YesevaOne-Regular.ttf"]),
    ("Great Vibes", "OFL", ["ofl/greatvibes/GreatVibes-Regular.ttf"]),
]


def _get(rel: str, timeout: int = 40) -> bytes:
    req = urllib.request.Request(BASE + rel, headers={"User-Agent": "resolve-kit-font-fetch/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def main() -> int:
    FONT_DIR.mkdir(parents=True, exist_ok=True)
    ok, skipped, failed = 0, 0, []
    credits = [
        "# Bundled caption fonts",
        "",
        "Open-license fonts from the Google Fonts repository (https://github.com/google/fonts).",
        "Downloaded once at build time by `tools/fetch_fonts.py`; the app itself never goes online.",
        "Fonts are used by the Caption Style Studio previews and burned-in ASS exports.",
        "",
        "| Family | Files | License | Source |",
        "| --- | --- | --- | --- |",
    ]
    for family, lic, files in FAMILIES:
        names = []
        for rel in files:
            dest = FONT_DIR / Path(rel).name
            names.append(dest.name)
            if dest.exists() and dest.stat().st_size > 8000:
                skipped += 1
                continue
            last = None
            for attempt in range(3):
                try:
                    data = _get(rel)
                    if len(data) < 2000 or data[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true", b"ttcf"):
                        raise ValueError("not a font (%d bytes)" % len(data))
                    dest.write_bytes(data)
                    ok += 1
                    last = None
                    break
                except Exception as exc:  # retry on flaky network
                    last = exc
                    time.sleep(1.0 + attempt)
            if last is not None:
                failed.append((rel, str(last)))
        credits.append("| %s | %s | %s | `%s` |" % (family, ", ".join(names), lic, files[0].rsplit("/", 1)[0]))
    (FONT_DIR / "FONTS.md").write_text("\n".join(credits) + "\n", encoding="utf-8")
    print("fonts: %d downloaded, %d already present, %d failed" % (ok, skipped, len(failed)))
    for rel, err in failed:
        print("  FAILED %s: %s" % (rel, err))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
