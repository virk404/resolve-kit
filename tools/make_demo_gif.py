"""Build docs/screenshots/demo.gif from the real ResolveKit Studio screenshots.

Usage (from the resolve-kit folder):
  python tools/make_demo_gif.py
  python tools/make_demo_gif.py --width 1000 --fps 6 --colors 96

Needs Pillow (already in requirements.txt). No network access; reads the PNGs in
docs/screenshots/ and writes docs/screenshots/demo.gif.
"""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "docs" / "screenshots"
FONTS = ROOT / "fonts"

BG = (15, 17, 21)
PANEL = (22, 25, 31)
BORDER = (43, 48, 58)
ACCENT = (255, 122, 26)
TEXT = (244, 245, 247)
MUTED = (158, 167, 180)

SLIDES = [
    ("overview.png", "ResolveKit Studio", "15 local tools. One window. Zero cloud."),
    ("style-studio.png", "Style Studio", "62 caption looks · Hinglish & Punjabi captions · 9:16 Shorts"),
    ("edit-machine.png", "Edit Machine", "16 speed-ramp presets · audio kept in sync · beat/cut snap"),
    ("rotoscope.png", "Rotoscope", "SAM 2.1 cutouts · multiple subjects · brush refine"),
    ("color.png", "Color", "8 bundled Looks LUTs · before/after split"),
]


def font(name, size):
    for candidate in (FONTS / name, FONTS / "Barlow-Medium.ttf"):
        if candidate.is_file():
            return ImageFont.truetype(str(candidate), size)
    return ImageFont.load_default()


def render_slide(width, height, image_name, title, subtitle, index, total):
    scale = width / 1200.0
    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    f_brand = font("Barlow-Bold.ttf", max(12, round(20 * scale)))
    f_meta = font("Barlow-Medium.ttf", max(10, round(15 * scale)))
    f_title = font("Barlow-Bold.ttf", max(18, round(34 * scale)))
    f_sub = font("Barlow-Medium.ttf", max(11, round(18 * scale)))

    left = round(44 * scale)
    draw.rectangle((left, round(26 * scale), left + round(9 * scale), round(46 * scale)), fill=ACCENT)
    draw.text((left + round(19 * scale), round(23 * scale)), "resolve-kit", font=f_brand, fill=TEXT)
    meta = "local  ·  free  ·  MIT  ·  DaVinci Resolve 21"
    tw = draw.textlength(meta, font=f_meta)
    draw.text((width - left - tw, round(29 * scale)), meta, font=f_meta, fill=MUTED)

    draw.text((left, round(60 * scale)), title, font=f_title, fill=TEXT)
    tw = draw.textlength(title, font=f_title)
    draw.text((left + tw + round(16 * scale), round(73 * scale)), subtitle, font=f_sub, fill=MUTED)

    counter = "%02d / %02d" % (index + 1, total)
    tw = draw.textlength(counter, font=f_meta)
    draw.text((width - left - tw, round(74 * scale)), counter, font=f_meta, fill=ACCENT)

    top = round(112 * scale)
    area_w = width - 2 * left
    area_h = height - top - round(18 * scale)
    with Image.open(SHOTS / image_name) as raw:
        shot = raw.convert("RGB")
    k = min(area_w / shot.width, area_h / shot.height)
    sw, sh = max(1, round(shot.width * k)), max(1, round(shot.height * k))
    shot = shot.resize((sw, sh), Image.LANCZOS)
    x = (width - sw) // 2
    y = top + (area_h - sh) // 2

    radius = max(4, round(10 * scale))
    draw.rounded_rectangle((x - 2, y - 2, x + sw + 1, y + sh + 1), radius=radius + 2, fill=PANEL, outline=BORDER, width=2)
    mask = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, sw - 1, sh - 1), radius=radius, fill=255)
    img.paste(shot, (x, y), mask)
    return img


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--width", type=int, default=1200, help="GIF width in pixels (default 1200)")
    ap.add_argument("--fps", type=int, default=8, help="Frames per second (default 8)")
    ap.add_argument("--hold", type=float, default=2.25, help="Seconds each slide stays still (default 2.25)")
    ap.add_argument("--fade", type=float, default=0.375, help="Crossfade seconds between slides (default 0.375)")
    ap.add_argument("--colors", type=int, default=128, help="GIF palette size (default 128)")
    ap.add_argument("--out", default=str(SHOTS / "demo.gif"))
    args = ap.parse_args()

    width = args.width
    height = round(width * 0.6)
    hold_frames = max(1, round(args.hold * args.fps))
    fade_frames = max(0, round(args.fade * args.fps))

    slides = [
        render_slide(width, height, name, title, subtitle, i, len(SLIDES))
        for i, (name, title, subtitle) in enumerate(SLIDES)
    ]

    frames = []
    for i, slide in enumerate(slides):
        frames.extend([slide] * hold_frames)
        if i < len(slides) - 1 and fade_frames:
            nxt = slides[i + 1]
            for j in range(1, fade_frames + 1):
                frames.append(Image.blend(slide, nxt, j / (fade_frames + 1)))

    paletted = [f.quantize(colors=args.colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG) for f in frames]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    paletted[0].save(
        out,
        save_all=True,
        append_images=paletted[1:],
        duration=round(1000 / args.fps),
        loop=0,
        optimize=True,
        disposal=2,
    )
    print("wrote %s (%.1f KB, %d frames, %dx%d)" % (out, out.stat().st_size / 1024.0, len(paletted), width, height))


if __name__ == "__main__":
    main()
