"""B-roll matching: transcript keywords -> local library candidates + lower-thirds."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import quote

from . import config as cfgmod, previews, proc

MEDIA_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".jpg", ".jpeg", ".png"}

_STOPWORDS = {
    # English
    "the", "and", "for", "are", "but", "not", "you", "all", "can", "her", "was",
    "one", "our", "out", "day", "get", "has", "him", "his", "how", "man", "new",
    "now", "old", "see", "two", "way", "who", "did", "yes", "its", "let", "put",
    "too", "very", "this", "that", "with", "have", "from", "they", "will", "what",
    "when", "your", "here", "just", "like", "then", "than", "them", "there",
    "been", "some", "more", "such", "only", "also", "into", "over", "most",
    "about", "after", "before", "because", "which", "these", "those", "were",
    "want", "make", "made", "going", "know", "think", "good", "much", "well",
    # Hinglish / Hindi connectors
    "hai", "hain", "ke", "ka", "ki", "ko", "se", "mein", "me", "par", "pe",
    "aur", "bhi", "kya", "ya", "ye", "wo", "vo", "na", "toh", "to", "jo",
    "hum", "tum", "aap", "main", "mera", "meri", "apna", "apni", "kar", "karo",
    "karna", "karta", "karte", "hota", "hote", "hoti", "raha", "rahe", "rahi",
    "liye", "tak", "abhi", "phir", "jab", "tab", "iska", "uska", "iska", "ek",
}


def _norm(tok: str) -> str:
    return re.sub(r"[^0-9a-z\u0900-\u097F]+", "", tok.lower())


def extract_keywords(words: List[Dict], top_n: int = 20) -> List[Dict]:
    """Salient words from a word-timestamp list, with the times they are spoken."""
    counts: Counter = Counter()
    times: Dict[str, List[float]] = {}
    for w in words:
        tok = _norm(w.get("text", ""))
        if len(tok) < 3 or tok in _STOPWORDS:
            continue
        counts[tok] += 1
        times.setdefault(tok, []).append(float(w["start"]))
    out = []
    for tok, count in counts.most_common(top_n):
        out.append({
            "keyword": tok,
            "count": count,
            "times": [round(t, 2) for t in times[tok][:20]],
        })
    return out


def index_library(library_dir) -> List[Dict]:
    """Tokenize filenames + folder names of every media asset in the library."""
    root = Path(library_dir)
    if not root.exists():
        raise FileNotFoundError("B-roll library folder not found: %s" % root)
    items = []
    for p in root.rglob("*"):
        if p.is_file() and p.suffix.lower() in MEDIA_EXTS:
            rel_parts = [p.stem] + [part for part in p.relative_to(root).parts[:-1]]
            tokens = set()
            for part in rel_parts:
                for tok in re.split(r"[^0-9a-zA-Z]+", part):
                    t = tok.lower()
                    if len(t) >= 3 and t not in _STOPWORDS:
                        tokens.add(t)
            items.append({"path": str(p), "name": p.name, "tokens": tokens})
    return items


def match_candidates(keywords: List[Dict], library: List[Dict], max_candidates: int = 4) -> Dict[str, List[Dict]]:
    """For each keyword, the best-matching library assets (filename/folder tags)."""
    matches: Dict[str, List[Dict]] = {}
    for kw in keywords:
        word = kw["keyword"]
        scored = []
        for item in library:
            score = 0
            for tok in item["tokens"]:
                if tok == word:
                    score += 3
                elif word in tok or tok in word:
                    score += 1
            if score > 0:
                scored.append({"path": item["path"], "name": item["name"], "score": score})
        scored.sort(key=lambda x: -x["score"])
        if scored:
            matches[word] = scored[:max_candidates]
    return matches


# --------------------------------------------------------------------------
# Lower thirds (PIL)
# --------------------------------------------------------------------------

def _find_font(cfg, role: str) -> Optional[Path]:
    fonts = cfg.get("captions", {}).get("ass", {})
    override = cfg.get("broll", {}).get("fonts", {})
    candidates = {
        "title": [override.get("title")] if override.get("title") else [],
        "subtitle": [override.get("subtitle")] if override.get("subtitle") else [],
    }
    local = Path.home() / "AppData" / "Local" / "Microsoft" / "Windows" / "Fonts"
    candidates["title"].append(local / "Montserrat-ExtraBold.otf")
    candidates["subtitle"].append(local / "BebasNeue-Bold.otf")
    for c in candidates.get(role, []):
        if c and Path(c).exists():
            return Path(c)
    return None


def lower_third_png(title: str, subtitle: str, out_png, cfg: Optional[Dict] = None,
                    width: int = 1920, height: int = 1080) -> Path:
    """Transparent PNG lower-third: dark rounded bar + accent + Montserrat/Bebas text."""
    cfg = cfg or cfgmod.load_config()
    from PIL import Image, ImageDraw, ImageFont  # deferred

    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    bar_h = 190
    y0 = height - bar_h - 140
    pad = 70
    accent_w = 14

    draw.rounded_rectangle(
        [(pad, y0), (width - pad, y0 + bar_h)], radius=18,
        fill=(12, 12, 14, 170),
    )
    draw.rectangle([(pad, y0), (pad + accent_w, y0 + bar_h)], fill=(255, 200, 0, 255))

    title_font_path = _find_font(cfg, "title")
    sub_font_path = _find_font(cfg, "subtitle")
    title_font = ImageFont.truetype(str(title_font_path), 84) if title_font_path else ImageFont.load_default()
    sub_font = ImageFont.truetype(str(sub_font_path), 52) if sub_font_path else ImageFont.load_default()

    tx = pad + accent_w + 40
    draw.text((tx, y0 + 24), str(title), font=title_font, fill=(255, 255, 255, 255))
    if subtitle:
        draw.text((tx, y0 + 122), str(subtitle), font=sub_font, fill=(255, 200, 0, 255))

    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png)
    return out_png


def burn_lower_third(media, png, out, start_sec: float, end_sec: float) -> Path:
    """Overlay the lower-third PNG between two timestamps."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    vf = (
        "overlay=enable='between(t,%.2f,%.2f)'" % (float(start_sec), float(end_sec))
    )
    proc.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(media), "-i", str(png),
        "-filter_complex", "[0:v][1:v]%s[v]" % vf,
        "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "copy",
        str(out),
    ])
    return out


# --------------------------------------------------------------------------
# Gallery of generated lower-thirds / burned clips (Phase 3)
# --------------------------------------------------------------------------

TITLE_EXTS = {".png", ".jpg", ".jpeg"}
BURN_EXTS = {".mp4", ".mov", ".webm"}


def _png_size(path: Path):
    try:
        with open(path, "rb") as fh:
            head = fh.read(24)
        if len(head) >= 24 and head[:8] == b"\x89PNG\r\n\x1a\n":
            return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
    except OSError:
        pass
    return None, None


def gallery(cfg: Optional[Dict] = None) -> Dict:
    """List generated lower-third PNGs (and burned clips) in state\\broll, newest first."""
    cfg = cfg or cfgmod.load_config()
    d = cfgmod.state_subdir(cfg, "broll")
    titles: List[Dict] = []
    burned: List[Dict] = []
    if d.is_dir():
        files = [p for p in d.iterdir() if p.is_file() and not p.name.startswith((".", "_"))]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        for p in files:
            ext = p.suffix.lower()
            try:
                st = p.stat()
            except OSError:
                continue
            base = {
                "name": p.name,
                "url": "/api/broll/media/" + quote(p.name),
                "size": st.st_size,
                "size_human": previews.human_size(st.st_size),
                "mtime": round(st.st_mtime, 1),
            }
            if ext in TITLE_EXTS:
                w, h = _png_size(p) if ext == ".png" else (None, None)
                base.update({"width": w, "height": h})
                titles.append(base)
            elif ext in BURN_EXTS:
                burned.append(base)
    return {
        "dir": str(d),
        "titles": titles[:24],
        "burned": burned[:12],
        "title_count": len(titles),
        "burned_count": len(burned),
    }
