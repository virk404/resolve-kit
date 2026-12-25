"""Caption Style Studio — curated, trending-reel caption presets rendered to ASS.

Every preset compiles to a real Advanced SubStation Alpha script (libass/ffmpeg)
so the live preview burns exactly what an export burns. Styles cover the looks
that dominate reels/shorts right now: viral glow word, yellow pop caps, bold
white blocks, editorial mixed-font stacks, karaoke fills, highlight boxes,
typewriter/mono, clean podcast captions and more.

The module is pure stdlib: no cloud calls, no network. Fonts live in <root>/fonts.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import formats

ROOT = Path(__file__).resolve().parent.parent
FONTS_DIR = ROOT / "fonts"

DEMO_TEXT = "This is how we make every cut hit harder"
WORD_DEMO = "Built different every single time"

FONT_FILES = {
    "Anton": ["Anton-Regular.ttf"],
    "Bebas Neue": ["BebasNeue-Regular.ttf"],
    "Archivo Black": ["ArchivoBlack-Regular.ttf"],
    "Poppins": ["Poppins-Bold.ttf", "Poppins-ExtraBold.ttf", "Poppins-SemiBold.ttf", "Poppins-Regular.ttf", "Poppins-Italic.ttf"],
    "Barlow Condensed": ["BarlowCondensed-Bold.ttf", "BarlowCondensed-ExtraBold.ttf", "BarlowCondensed-Black.ttf", "BarlowCondensed-SemiBold.ttf"],
    "Barlow": ["Barlow-Bold.ttf", "Barlow-ExtraBold.ttf", "Barlow-Black.ttf", "Barlow-SemiBold.ttf", "Barlow-Italic.ttf"],
    "DM Serif Display": ["DMSerifDisplay-Regular.ttf", "DMSerifDisplay-Italic.ttf"],
    "Permanent Marker": ["PermanentMarker-Regular.ttf"],
    "Luckiest Guy": ["LuckiestGuy-Regular.ttf"],
    "Special Elite": ["SpecialElite-Regular.ttf"],
    "Bangers": ["Bangers-Regular.ttf"],
    "Russo One": ["RussoOne-Regular.ttf"],
    "Titan One": ["TitanOne-Regular.ttf"],
    "Passion One": ["PassionOne-Bold.ttf", "PassionOne-Black.ttf", "PassionOne-Regular.ttf"],
    "Lobster": ["Lobster-Regular.ttf"],
    "Space Mono": ["SpaceMono-Bold.ttf", "SpaceMono-Regular.ttf"],
    "Kaushan Script": ["KaushanScript-Regular.ttf"],
    "Alfa Slab One": ["AlfaSlabOne-Regular.ttf"],
    "Righteous": ["Righteous-Regular.ttf"],
    "Fjalla One": ["FjallaOne-Regular.ttf"],
    "Black Ops One": ["BlackOpsOne-Regular.ttf"],
    "Marcellus": ["Marcellus-Regular.ttf"],
    "Bungee": ["Bungee-Regular.ttf"],
    "Rowdies": ["Rowdies-Bold.ttf"],
    "Oleo Script": ["OleoScript-Bold.ttf"],
    "Yeseva One": ["YesevaOne-Regular.ttf"],
    "Great Vibes": ["GreatVibes-Regular.ttf"],
}

# Windows-installed display faces that are nice caption overrides (only offered when present).
WINDOWS_FONT_FILES = [
    ("Impact", "impact.ttf"), ("Arial Black", "ariblk.ttf"), ("Bahnschrift", "bahnschrift.ttf"),
    ("Segoe UI", "segoeui.ttf"), ("Georgia", "georgia.ttf"), ("Trebuchet MS", "trebuc.ttf"),
    ("Verdana", "verdana.ttf"), ("Comic Sans MS", "comic.ttf"), ("Consolas", "consola.ttf"),
    ("Broadway", "BROADW.TTF"), ("Stencil", "STENCIL.TTF"), ("Rockwell", "ROCK.TTF"),
]


# --------------------------------------------------------------------------
# Colour helpers
# --------------------------------------------------------------------------

def norm_hex(value: Any) -> Optional[str]:
    """Normalise '#rgb', '#rrggbb' or ASS '&HAABBGGRR' to '#RRGGBB'."""
    v = str(value or "").strip()
    if not v:
        return None
    if v.upper().startswith("&H"):
        h = v[2:].strip("&").upper()
        if len(h) == 8:
            h = h[2:]
        if len(h) == 6 and re.fullmatch(r"[0-9A-F]{6}", h):
            return "#" + h[4:6] + h[2:4] + h[0:2]
        return None
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", v)
    if m:
        return "#" + m.group(1).upper()
    m = re.fullmatch(r"#?([0-9a-fA-F]{3})", v)
    if m:
        return "#" + "".join(c * 2 for c in m.group(1)).upper()
    return None


def _rgb(value: Any) -> Tuple[int, int, int]:
    h = norm_hex(value) or "#FFFFFF"
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def _bgr(value: Any) -> str:
    """Inline ASS colour tag value: &HBBGGRR&"""
    r, g, b = _rgb(value)
    return "&H%02X%02X%02X&" % (b, g, r)


def _scol(value: Any, alpha: int = 0) -> str:
    """Style-table colour: &HAABBGGRR"""
    r, g, b = _rgb(value)
    return "&H%02X%02X%02X%02X" % (int(alpha) & 0xFF, b, g, r)


# --------------------------------------------------------------------------
# Preset registry
# --------------------------------------------------------------------------

_DEFAULTS: Dict[str, Any] = dict(
    layout="line", tag="", blurb="", category="Reel trends",
    font="Anton", bold=False, italic=False, size=92,
    base="#FFFFFF", highlight="#FFD400", highlight_active="#000000",
    outline_col="#000000", outline=0, outline_alpha=0,
    shadow=2, back="#000000", back_alpha=0x80, spacing=0,
    upper=True, anchor="bottom", margin_v=140, y_frac=None,
    highlight_mode="color", anim="none", word_anim="pop",
    glows=[], box_bg=False, box_color="#0E1116", box_pad=16, box_alpha=0x20,
    cursor="_", cursor_blink=False, prompt="", wpc=None, lines=None, line_specs=None,
    card_bg=False, card_color="#101010", card_alpha=0, tilt=0.0, plate=False,
    ring=False, ring_color="#FFFFFF", ring_px=6,
    css_font="Impact, 'Arial Narrow', sans-serif",
)

_PRESETS: List[Dict[str, Any]] = [
    # ---------------- Reel trends (ranked first: the looks flooding feeds) ----------------
    dict(id="viral-glow-word", name="Viral Glow Word", tag="Reels #1", size=132, font="Anton",
         css_font="Impact, 'Arial Narrow', sans-serif",
         blurb="One heavy condensed word at a time, white with a soft halo and a pop-in scale.",
         layout="word", word_anim="pop", anchor="center", y_frac=0.56,
         glows=[dict(blur=20, grow=5, color="#FFFFFF", alpha=0x58), dict(blur=7, grow=2, color="#FFFFFF", alpha=0x28)],
         outline=0, shadow=2),
    dict(id="yellow-pop-caps", name="Yellow Pop Caps", tag="Reels #2", size=104, font="Barlow Condensed",
         css_font="'Bahnschrift SemiBold Condensed', 'Arial Narrow', sans-serif",
         blurb="Golden-yellow capitals, hard black outline and shadow; the spoken word pops white.",
         bold=True, base="#FFD400", highlight="#FFFFFF", outline_col="#000000", outline=8, shadow=4,
         highlight_mode="pop", margin_v=170, anim="slide"),
    dict(id="bold-white-block", name="Bold White Block", tag="Reels #3", size=88, font="Barlow",
         css_font="'Segoe UI', sans-serif",
         blurb="Clean bold white capitals with a subtle shadow; spoken word snaps yellow.",
         bold=True, base="#FFFFFF", highlight="#FFD400", outline=4, shadow=3,
         highlight_mode="pop", margin_v=150, anim="slide"),
    dict(id="editorial-stack", name="Editorial Stack", tag="Reels #4", size=100, layout="stack",
         font="Barlow Condensed", css_font="'Bahnschrift SemiBold Condensed', Impact, sans-serif",
         blurb="Mixed-font stack: glowing condensed caps, a white serif-italic connector, then bold white caps.",
         anchor="center", y_frac=0.47, upper=True, wpc=4, highlight="#FFC83D"),
    dict(id="karaoke-pop", name="Karaoke Pop", tag="Reels #5", size=92, font="Poppins",
         css_font="'Segoe UI', sans-serif", bold=True,
         blurb="Bold capitals where each spoken word jumps and changes to warm yellow.",
         base="#FFFFFF", highlight="#FFE14A", outline=6, shadow=3,
         highlight_mode="pop", margin_v=150, anim="fade"),
    dict(id="highlight-box", name="Highlight Box", tag="Reels #6", size=84, font="Barlow",
         css_font="'Segoe UI', sans-serif", bold=True,
         blurb="White caps with a chunky highlight pill that snaps behind the word being spoken.",
         base="#FFFFFF", highlight="#FFD400", highlight_active="#0A0A0A",
         outline=4, shadow=2, highlight_mode="box", margin_v=150, anim="fade"),
    dict(id="electric-cyan-glow", name="Electric Cyan Glow", tag="Tech reels", size=118, font="Archivo Black",
         css_font="'Arial Black', Impact, sans-serif",
         blurb="Neon cyan halo, one bold word at a time — the classic tech/product hook look.",
         layout="word", word_anim="pop", anchor="center", y_frac=0.56,
         base="#F4FDFF", outline=0, shadow=2,
         glows=[dict(blur=18, grow=5, color="#22D3EE", alpha=0x38), dict(blur=6, grow=2, color="#22D3EE", alpha=0x18)]),
    dict(id="sunset-pop", name="Sunset Pop", tag="Warm hook", size=92, font="Poppins",
         css_font="'Segoe UI', sans-serif", bold=True,
         blurb="White capitals with a warm orange spoken-word pop and a deep brown outline.",
         base="#FFF9F2", highlight="#FF7A45", outline_col="#2A0D02", outline=6, shadow=3,
         highlight_mode="pop", margin_v=160, anim="slide"),
    dict(id="flame-caps", name="Flame Caps", tag="Bold hook", size=104, font="Anton",
         css_font="Impact, 'Arial Narrow', sans-serif",
         blurb="Tall cream capitals that flare orange-red on the active word.",
         base="#FFE9D6", highlight="#FF5A1F", outline=3, shadow=2,
         highlight_mode="pop", margin_v=160, anim="slide"),
    dict(id="flash-karaoke", name="Karaoke Flash", tag="Song / lyric", size=100, font="Anton",
         css_font="Impact, 'Arial Narrow', sans-serif",
         blurb="High-energy karaoke: base words off-white, the spoken word size-pops in bright yellow.",
         base="#FFF6E3", highlight="#FFD400", outline=5, shadow=3,
         highlight_mode="pop", margin_v=160, anim="fade"),

    # ---------------- Word by word ----------------
    dict(id="one-word-smash", name="One Word Smash", category="Word by word", tag="Punchy", size=156, font="Anton",
         css_font="Impact, 'Arial Narrow', sans-serif",
         blurb="One huge word fills the frame — hard outline, hard shadow, maximum impact.",
         layout="word", word_anim="pop", anchor="center", y_frac=0.55,
         base="#FFFFFF", outline=9, shadow=5),
    dict(id="yellow-word-punch", name="Yellow Word Punch", category="Word by word", tag="Bouncy", size=124, font="Archivo Black",
         css_font="'Arial Black', Impact, sans-serif",
         blurb="Big yellow word that squashes and bounces in, with a thick black outline.",
         layout="word", word_anim="bounce", anchor="center", y_frac=0.56,
         base="#FFD400", outline=8, shadow=5),
    dict(id="serif-word-whisper", name="Serif Whisper", category="Word by word", tag="Cinematic", size=136, font="DM Serif Display",
         css_font="Georgia, 'Times New Roman', serif", italic=True, upper=False,
         blurb="One elegant italic serif word at a time, warm white with a soft shadow.",
         layout="word", word_anim="fade", anchor="center", y_frac=0.55,
         base="#FFF7EA", outline=0, shadow=3),
    dict(id="red-alert-word", name="Red Alert", category="Word by word", tag="Hot take", size=150, font="Barlow Condensed",
         css_font="'Bahnschrift SemiBold Condensed', Impact, sans-serif", bold=True,
         blurb="Single condensed capital word in alert red, sliding up hard on every syllable.",
         layout="word", word_anim="slide", anchor="center", y_frac=0.55,
         base="#FF3344", outline=6, shadow=4),
    dict(id="bubble-pop-word", name="Bubble Pop", category="Word by word", tag="Cute", size=122, font="Titan One",
         css_font="'Arial Rounded MT Bold', 'Segoe UI', sans-serif",
         blurb="Rounded bubble letters with a pink outline and a springy bounce.",
         layout="word", word_anim="bounce", anchor="center", y_frac=0.56,
         base="#FFFFFF", outline_col="#FF4F9A", outline=8, shadow=0,
         glows=[dict(blur=12, grow=3, color="#FF4F9A", alpha=0x88)]),
    dict(id="pulse-word", name="Pulse", category="Word by word", tag="Minimal motion", size=144, font="Barlow Condensed",
         css_font="'Bahnschrift SemiBold Condensed', Impact, sans-serif", bold=True,
         blurb="Clean white single word on a steady, heartbeat-like pulse. No outline, just shadow.",
         layout="word", word_anim="pulse", anchor="center", y_frac=0.56,
         base="#FFFFFF", outline=0, shadow=4),

    # ---------------- Karaoke ----------------
    dict(id="karaoke-classic", name="Karaoke Classic", category="Karaoke", tag="UGC staple", size=98, font="Barlow Condensed",
         css_font="'Bahnschrift SemiBold Condensed', Impact, sans-serif", bold=True,
         blurb="The dependable talking-head look: white caps, yellow karaoke fill as you speak.",
         base="#FFFFFF", highlight="#FFD400", outline=5, shadow=2, highlight_mode="color", margin_v=150),
    dict(id="karaoke-green-fill", name="Spotify Green Fill", category="Karaoke", tag="Podcast clip", size=88, font="Poppins",
         css_font="'Segoe UI', sans-serif", bold=True, upper=False,
         blurb="Sentence-case bold caption where the spoken word lights up green.",
         base="#FFFFFF", highlight="#1ED760", outline=5, shadow=2, highlight_mode="color", margin_v=140),
    dict(id="karaoke-gold-serif", name="Gold Fill Serif", category="Karaoke", tag="Story time", size=94, font="DM Serif Display",
         css_font="Georgia, 'Times New Roman', serif", upper=False,
         blurb="Warm serif captions that turn gold word by word — calm, premium storytelling.",
         base="#FFFFFF", highlight="#FFC93C", outline=3, shadow=2, highlight_mode="color", margin_v=140, anim="fade"),
    dict(id="karaoke-tag", name="Karaoke Tag", category="Karaoke", tag="Boxed", size=84, font="Barlow",
         css_font="'Segoe UI', sans-serif", bold=True,
         blurb="Captions sit in a dark rounded box; the spoken word switches to yellow.",
         base="#FFFFFF", highlight="#FFD400", highlight_mode="color", margin_v=160,
         box_bg=True, box_color="#0E1116", box_pad=18, box_alpha=0x30, shadow=0, outline=0),
    dict(id="underline-sweep", name="Underline Sweep", category="Karaoke", tag="Tidy", size=88, font="Poppins",
         css_font="'Segoe UI', sans-serif", bold=True,
         blurb="White caps that gain an electric-cyan underline and colour on the active word.",
         base="#FFFFFF", highlight="#2EE6FF", outline=4, shadow=2, highlight_mode="underline", margin_v=150),

    # ---------------- Bold & loud ----------------
    dict(id="impact-yellow", name="Impact Yellow", category="Bold & loud", tag="Classic meme", size=102, font="Impact",
         css_font="Impact, 'Arial Narrow', sans-serif",
         blurb="The legendary Impact look: yellow caps, thick black stroke, hard shadow.",
         base="#FFD400", highlight="#FFFFFF", outline=10, shadow=5, highlight_mode="pop", margin_v=170),
    dict(id="marker-doodle", name="Marker Doodle", category="Bold & loud", tag="Casual", size=98, font="Permanent Marker",
         css_font="'Segoe Print', 'Comic Sans MS', cursive", upper=False,
         blurb="Hand-drawn marker lettering with an ink outline and highlighter-yellow accent.",
         base="#FFF6E5", highlight="#FFE14A", outline=5, shadow=2, highlight_mode="pop", margin_v=150),
    dict(id="titan-bubble", name="Titan Bubble", category="Bold & loud", tag="Playful", size=88, font="Titan One",
         css_font="'Arial Rounded MT Bold', 'Segoe UI', sans-serif",
         blurb="Chunky rounded caps in navy outline; active word pops in sunny yellow.",
         base="#FFFFFF", highlight="#FFE14A", outline_col="#172554", outline=7, shadow=3, highlight_mode="pop", margin_v=160, anim="slide"),
    dict(id="stencil-alert", name="Stencil Alert", category="Bold & loud", tag="Military / sport", size=84, font="Black Ops One",
         css_font="Impact, 'Arial Black', sans-serif",
         blurb="Stencil capitals with a hazard-yellow active word.",
         base="#F4F4F5", highlight="#FFCC00", outline=5, shadow=3, highlight_mode="pop", margin_v=160, anim="fade"),
    dict(id="comic-pop", name="Comic Pop", category="Bold & loud", tag="Comic", size=108, font="Bangers",
         css_font="'Comic Sans MS', Impact, sans-serif",
         blurb="Comic-book caps with punchy outlines and a comic-yellow word pop.",
         base="#FFFFFF", highlight="#FFE14A", outline=8, shadow=0, highlight_mode="pop", margin_v=160),
    dict(id="bungee-block", name="Bungee Block", category="Bold & loud", tag="Urban", size=80, font="Bungee",
         css_font="'Arial Black', Impact, sans-serif",
         blurb="Sturdy sign-painter blocks with an orange pop on the spoken word.",
         base="#FFFFFF", highlight="#FF5A36", outline=6, shadow=4, highlight_mode="pop", margin_v=160, anim="fade"),
    dict(id="passion-punch", name="Passion Punch", category="Bold & loud", tag="Sports", size=116, font="Passion One",
         css_font="Impact, 'Arial Narrow', sans-serif", bold=True,
         blurb="Tall, loud yellow caps that flash white on the active word.",
         base="#FFD400", highlight="#FFFFFF", outline=8, shadow=4, highlight_mode="pop", margin_v=160, anim="slide"),

    # ---------------- Clean & minimal ----------------
    dict(id="clean-white", name="Clean White", category="Clean & minimal", tag="Safe default", size=80, font="Barlow",
         css_font="'Segoe UI', sans-serif", bold=True, upper=False,
         blurb="Sentence-case white captions with a light outline and a soft yellow highlight.",
         base="#FFFFFF", highlight="#FFE066", outline=3, shadow=2, highlight_mode="color", margin_v=110),
    dict(id="soft-shadow", name="Soft Shadow", category="Clean & minimal", tag="Apple-ish", size=80, font="Poppins",
         css_font="'Segoe UI', sans-serif", upper=False,
         blurb="No outline — just white type floating on a soft drop shadow. Very editorial.",
         base="#FFFFFF", highlight="#FFFFFF", outline=0, shadow=6, back_alpha=0x50,
         highlight_mode="none", margin_v=110),
    dict(id="podcast-bold", name="Podcast Bold", category="Clean & minimal", tag="Interview", size=86, font="Poppins",
         css_font="'Segoe UI', sans-serif", bold=True, upper=False,
         blurb="Bold sentence-case captions with a golden active word — the podcast clip standard.",
         base="#FFFFFF", highlight="#FFD400", outline=4, shadow=2, highlight_mode="color", margin_v=130),
    dict(id="documentary-serif", name="Documentary Serif", category="Clean & minimal", tag="Film", size=86, font="DM Serif Display",
         css_font="Georgia, 'Times New Roman', serif", upper=False,
         blurb="Timeless serif captions in warm cream for docs and essays.",
         base="#F5EFE3", highlight="#FFE9A8", outline=2, shadow=2, highlight_mode="color", margin_v=110),
    dict(id="minimal-caps", name="Minimal Caps", category="Clean & minimal", tag="Brand-safe", size=76, font="Barlow Condensed",
         css_font="'Bahnschrift SemiBold Condensed', 'Arial Narrow', sans-serif", bold=True,
         blurb="Small tracked capitals, no outline, gentle shadow. Lets the footage lead.",
         base="#FFFFFF", highlight="#FFFFFF", spacing=2, outline=0, shadow=3,
         highlight_mode="none", margin_v=100),
    dict(id="russo-tech", name="Russo Tech", category="Clean & minimal", tag="Explainers", size=86, font="Russo One",
         css_font="'Segoe UI', sans-serif",
         blurb="Geometric caps with a cool teal highlight for tutorials and product demos.",
         base="#FFFFFF", highlight="#54E2C4", outline=4, shadow=2, highlight_mode="color", margin_v=130),

    # ---------------- Editorial ----------------
    dict(id="magazine-serif", name="Magazine Serif", category="Editorial", tag="Feature", size=88, font="DM Serif Display",
         css_font="Georgia, 'Times New Roman', serif", upper=False,
         blurb="White serif captions with a gold-foil active word.",
         base="#FFFFFF", highlight="#FFD24A", outline=2, shadow=2, highlight_mode="color", margin_v=130, anim="fade"),
    dict(id="cinema-gold", name="Cinema Gold", category="Editorial", tag="Trailer", size=82, font="Marcellus",
         css_font="Georgia, 'Times New Roman', serif",
         blurb="Tracked champagne-gold capitals with a quiet fade — trailer-card energy.",
         base="#F4D58D", highlight="#FFFFFF", spacing=3, outline=2, shadow=2, highlight_mode="color", margin_v=120, anim="fade"),
    dict(id="luxe-script", name="Luxe Script", category="Editorial", tag="Wedding / travel", size=124, font="Great Vibes",
         css_font="'Segoe Script', 'Brush Script MT', cursive", upper=False,
         blurb="Flowing script in champagne cream with a gold active word.",
         base="#FFF2D9", highlight="#FFD24A", outline=3, shadow=2, highlight_mode="color", margin_v=130),
    dict(id="pull-quote", name="Pull Quote", category="Editorial", tag="Quote card", size=92, font="DM Serif Display",
         css_font="Georgia, 'Times New Roman', serif", italic=True, upper=False,
         blurb="Italic serif pull-quote captions with a honey-coloured highlight.",
         base="#FFFFFF", highlight="#FFC93C", outline=2, shadow=2, highlight_mode="color", margin_v=130, anim="fade"),
    dict(id="marcellus-caps", name="Marcellus Caps", category="Editorial", tag="Brand film", size=80, font="Marcellus",
         css_font="Georgia, 'Times New Roman', serif",
         blurb="Refined caps with generous tracking, ivory highlight, no stroke clutter.",
         base="#F3EFE6", highlight="#F6C453", spacing=2, outline=0, shadow=3, highlight_mode="color", margin_v=120),

    # ---------------- Fun & quirky ----------------
    dict(id="marker-yellow", name="Highlighter Marker", category="Fun & quirky", tag="Doodle", size=94, font="Permanent Marker",
         css_font="'Segoe Print', 'Comic Sans MS', cursive",
         blurb="Uppercase yellow marker letters with a chunky ink outline.",
         base="#FFE14A", highlight="#FFFFFF", outline=5, shadow=2, highlight_mode="pop", margin_v=150),
    dict(id="retro-lobster", name="Retro Diner", category="Fun & quirky", tag="Retro", size=104, font="Lobster",
         css_font="'Brush Script MT', 'Segoe Script', cursive", upper=False,
         blurb="Bouncy retro script in vanilla with a tangerine highlight.",
         base="#FFF1D0", highlight="#FF7A45", outline=4, shadow=2, highlight_mode="color", margin_v=140),
    dict(id="slab-punch", name="Slab Punch", category="Fun & quirky", tag="Poster", size=84, font="Alfa Slab One",
         css_font="Rockwell, Georgia, serif",
         blurb="Heavy slab-serif poster caps with a sunny active-word pop.",
         base="#FFFFFF", highlight="#FFD400", outline_col="#161616", outline=6, shadow=4, highlight_mode="pop", margin_v=160, anim="slide"),
    dict(id="righteous-heat", name="Righteous Heat", category="Fun & quirky", tag="Pop", size=86, font="Righteous",
         css_font="'Segoe UI', sans-serif",
         blurb="Rounded retro-futuristic caps with an orange active word.",
         base="#FFFFFF", highlight="#FF7A45", outline=5, shadow=2, highlight_mode="color", margin_v=150),
    dict(id="sporty-rowdies", name="Sporty Rowdies", category="Fun & quirky", tag="Sport", size=96, font="Rowdies",
         css_font="'Arial Black', Impact, sans-serif", bold=True,
         blurb="Bold athletic caps in yellow with a navy outline and white word pop.",
         base="#FFE14A", highlight="#FFFFFF", outline_col="#0F2747", outline=7, shadow=3, highlight_mode="pop", margin_v=160),
    dict(id="yeseva-bold", name="Bold Yeseva", category="Fun & quirky", tag="Boutique", size=90, font="Yeseva One",
         css_font="Georgia, 'Times New Roman', serif", upper=False,
         blurb="High-contrast display serif with an amber active word.",
         base="#FFFFFF", highlight="#FFB547", outline=3, shadow=2, highlight_mode="color", margin_v=140),
    dict(id="candy-script", name="Candy Script", category="Fun & quirky", tag="Sweet", size=102, font="Oleo Script",
         css_font="'Brush Script MT', 'Segoe Script', cursive", bold=True, upper=False,
         blurb="Plump script with a dark-cherry outline and lemon highlight.",
         base="#FFF7E6", highlight="#FFD400", outline_col="#3A0D0D", outline=5, shadow=2, highlight_mode="color", margin_v=140),
    dict(id="brush-script", name="Brush Script", category="Fun & quirky", tag="Hand-lettered", size=98, font="Kaushan Script",
         css_font="'Segoe Script', 'Brush Script MT', cursive", upper=False,
         blurb="Confident hand-brushed script, white with a yellow highlight and ink outline.",
         base="#FFFFFF", highlight="#FFD400", outline=4, shadow=2, highlight_mode="color", margin_v=140),

    # ---------------- Typewriter & tech ----------------
    dict(id="typewriter", name="Typewriter", category="Typewriter & tech", tag="ASMR / story", size=78, layout="type",
         font="Special Elite", css_font="'Courier New', Consolas, monospace", upper=False,
         blurb="Vintage typewriter keys tap the sentence out character by character.",
         base="#F5E9CF", highlight="#F5E9CF", box_bg=True, box_color="#14110C", box_pad=20, box_alpha=0x28,
         margin_v=120, cursor="_"),
    dict(id="terminal", name="Terminal", category="Typewriter & tech", tag="Coding reel", size=74, layout="type",
         font="Space Mono", css_font="Consolas, 'Courier New', monospace", bold=True, upper=False,
         blurb="Green-on-black terminal prompt that types itself out with a block cursor.",
         base="#7CFFB2", highlight="#7CFFB2", box_bg=True, box_color="#04120B", box_pad=22, box_alpha=0x20,
         margin_v=130, cursor="_", prompt="> "),
    dict(id="mono-caps", name="Mono Caps", category="Typewriter & tech", tag="Dev / SaaS", size=66, font="Space Mono",
         css_font="Consolas, 'Courier New', monospace", bold=True,
         blurb="Uppercase monospace captions with a mint highlight for dev and SaaS reels.",
         base="#FFFFFF", highlight="#54E2C4", outline=4, shadow=2, highlight_mode="color", margin_v=130),
    dict(id="fjalla-news", name="Fjalla News", category="Typewriter & tech", tag="News", size=88, font="Fjalla One",
         css_font="'Arial Narrow', Impact, sans-serif",
         blurb="Broadcast-style condensed caps, white with a news-yellow spoken word.",
         base="#FFFFFF", highlight="#FFD400", outline=6, shadow=3, highlight_mode="pop", margin_v=150, anim="slide"),
    dict(id="viral-soft-slide", name="Soft Slide", category="Typewriter & tech", tag="Vlog", size=86, font="Poppins",
         css_font="'Segoe UI', sans-serif", bold=True, upper=False,
         blurb="Friendly sentence-case captions that slide up once per phrase, active word in coral.",
         base="#FFFFFF", highlight="#FF6B6B", outline=4, shadow=2, highlight_mode="color", margin_v=140, anim="slide"),

    # ---------------- Animated (kinetic type trending on Reels / IG) ----------------
    # Modelled on the viral "stop-scroll" reel edits: bold colour-block cards,
    # mixed serif/display/script stacks, keyword boxes popping in word by word
    # and big centred type slamming into place. No neon, no blue.
    dict(id="crimson-card", name="Crimson Card", category="Animated", tag="Color block", size=132, font="Alfa Slab One",
         css_font="Rockwell, Georgia, serif", wpc=3,
         blurb="Full crimson card with huge cream slab caps that build word by word — the spoken keyword pops into a cream box.",
         upper=True, base="#F7EEDF", highlight="#F7EEDF", highlight_active="#C8102E",
         outline=0, shadow=0, highlight_mode="kinetic", anim="build",
         anchor="center", y_frac=0.47, card_bg=True, card_color="#C8102E", card_alpha=0x00),
    dict(id="cream-broadsheet", name="Cream Broadsheet", category="Animated", tag="Paper card", size=124, font="Anton",
         css_font="Impact, 'Arial Narrow', sans-serif", wpc=3,
         blurb="Warm cream card with ink-black condensed capitals; the active word flips into a red box with cream lettering.",
         upper=True, base="#171311", highlight="#C8102E", highlight_active="#F7EEDF",
         outline=0, shadow=0, highlight_mode="kinetic", anim="build",
         anchor="center", y_frac=0.47, card_bg=True, card_color="#F2EADF", card_alpha=0x00),
    dict(id="burgundy-editorial", name="Burgundy Editorial", category="Animated", tag="Dark card", size=112, font="Anton",
         css_font="Impact, 'Arial Narrow', sans-serif", wpc=4, layout="stack",
         blurb="Deep burgundy card, three-line mixed stack — italic serif kicker, heavy display headline, condensed close — built live with a cream keyword box.",
         upper=True, base="#F2E6D0", highlight="#F2E6D0", highlight_active="#420B15",
         outline=0, shadow=0, highlight_mode="kinetic", anim="build",
         anchor="center", y_frac=0.47, card_bg=True, card_color="#420B15", card_alpha=0x00,
         lines=[
             dict(font="DM Serif Display", bold=False, italic=True, scale=0.58, color="#F2E6D0", upper=False),
             dict(font="Anton", bold=False, italic=False, scale=1.0, color="#F2E6D0", upper=True),
             dict(font="Barlow Condensed", bold=True, italic=False, scale=0.66, color="#F2E6D0", upper=True),
         ]),
    dict(id="ceo-stack", name="CEO Stack", category="Animated", tag="3-line stack", size=112, font="Alfa Slab One",
         css_font="Rockwell, Georgia, serif", wpc=4, layout="stack",
         blurb="Paper card with a giant crimson slab word on top, a tight condensed line and an italic serif sign-off — the live word snaps into a red box.",
         upper=True, base="#C8102E", highlight="#C8102E", highlight_active="#F7EEDF",
         outline=0, shadow=0, highlight_mode="kinetic", anim="build",
         anchor="center", y_frac=0.46, card_bg=True, card_color="#F2EADF", card_alpha=0x00,
         lines=[
             dict(font="Alfa Slab One", bold=False, italic=False, scale=1.14, color="#C8102E", upper=True),
             dict(font="Barlow Condensed", bold=True, italic=False, scale=0.60, color="#171311", upper=True),
             dict(font="DM Serif Display", bold=False, italic=True, scale=0.72, color="#171311", upper=False),
         ]),
    dict(id="boxed-keyword", name="Boxed Keyword", category="Animated", tag="Keyword box", size=114, font="Barlow Condensed",
         css_font="'Bahnschrift SemiBold Condensed', Impact, sans-serif", bold=True, wpc=3,
         blurb="Cream condensed capitals floating over your footage with an ink outline; every word pops as it lands and the keyword flips into a crimson box.",
         upper=True, base="#F7EEDF", highlight="#C8102E", highlight_active="#F7EEDF",
         outline_col="#171311", outline=5, shadow=3, highlight_mode="kinetic", anim="build",
         anchor="center", y_frac=0.52),
    dict(id="tilted-tag", name="Tilted Tag", category="Animated", tag="Sticker tilt", size=116, font="DM Serif Display",
         css_font="Georgia, 'Times New Roman', serif", italic=True, upper=False, wpc=3,
         blurb="An italic serif phrase stamped on a tilted crimson plate — the whole sticker punches in with a twist, and the spoken word pops on a cream tag.",
         base="#F7EEDF", highlight="#F7EEDF", highlight_active="#C8102E",
         outline=0, shadow=0, highlight_mode="kinetic", anim="punch", tilt=-3.0,
         anchor="center", y_frac=0.44, box_bg=True, box_color="#C8102E", box_pad=30, box_alpha=0x00, plate=True),
    dict(id="serif-script", name="Serif & Script", category="Animated", tag="Mixed type", size=112, font="Alfa Slab One",
         css_font="Rockwell, Georgia, serif", wpc=4, layout="stack",
         blurb="Cream paper plate with three fonts in one caption — italic serif, heavy slab and handwritten script — revealed line by line with a springy word pop.",
         upper=False, base="#C8102E", highlight="#C8102E", highlight_active="#C8102E",
         outline=0, shadow=0, highlight_mode="pop", anim="build",
         anchor="center", y_frac=0.47, card_bg=True, card_color="#F2EADF", card_alpha=0x08,
         lines=[
             dict(font="DM Serif Display", bold=False, italic=True, scale=0.58, color="#C8102E", upper=False),
             dict(font="Alfa Slab One", bold=False, italic=False, scale=1.02, color="#C8102E", upper=False),
             dict(font="Kaushan Script", bold=False, italic=False, scale=0.76, color="#C8102E", upper=False),
         ]),
    dict(id="one-word-swap", name="One-Word Swap", category="Animated", tag="Word swap", size=172, font="Barlow Condensed",
         css_font="'Bahnschrift SemiBold Condensed', Impact, sans-serif", bold=True,
         blurb="One huge cream word at a time swapping in place with a springy twist, held together by a deep burgundy stroke.",
         layout="word", word_anim="swap", anchor="center", y_frac=0.50,
         base="#F7EEDF", outline_col="#3D0A12", outline=8, shadow=4),
    dict(id="ringed-word", name="Ringed Word", category="Animated", tag="Circled", size=138, font="Alfa Slab One",
         css_font="Rockwell, Georgia, serif",
         blurb="Burgundy card with one big cream slab word at a time and a hand-drawn ring that snaps around it as it pops in.",
         layout="word", word_anim="pop", ring=True, ring_color="#F4E9D4", ring_px=7,
         anchor="center", y_frac=0.50, base="#F4E9D4", outline=0, shadow=0,
         card_bg=True, card_color="#3D0A12", card_alpha=0x00),
    dict(id="crimson-italic", name="Crimson Italic", category="Animated", tag="Italic hook", size=118, font="Poppins",
         css_font="'Segoe UI', sans-serif", bold=True, italic=True, wpc=3,
         blurb="Heavy italic crimson capitals with a cream outline over your video; the live word snaps up and flips into a cream box with red lettering.",
         upper=True, base="#D7263D", highlight="#F7EEDF", highlight_active="#C8102E",
         outline_col="#F7EEDF", outline=5, shadow=3, highlight_mode="kinetic", anim="build",
         anchor="center", y_frac=0.50),
]

STACK_LINES = [
    dict(font="Barlow Condensed", bold=True, italic=False, scale=1.02, color="#FF5A36",
         active="#FFFFFF", upper=True, glow="#FF5A36"),
    dict(font="DM Serif Display", bold=False, italic=True, scale=0.66, color="#FFFFFF",
         active="#FFC83D", upper=False, glow=None),
    dict(font="Barlow", bold=True, italic=False, scale=0.72, color="#FFFFFF",
         active="#FFC83D", upper=True, glow=None),
]

STYLES: List[Dict[str, Any]] = []
for _i, _p in enumerate(_PRESETS):
    _s = dict(_DEFAULTS)
    _s.update(_p)
    _s["rank"] = _i + 1
    STYLES.append(_s)

STYLE_BY_ID: Dict[str, Dict[str, Any]] = {s["id"]: s for s in STYLES}
CATEGORIES: List[str] = []
for _s in STYLES:
    if _s["category"] not in CATEGORIES:
        CATEGORIES.append(_s["category"])

DEFAULT_STYLE = "viral-glow-word"


def get_style(style_id: Optional[str]) -> Dict[str, Any]:
    return STYLE_BY_ID.get(str(style_id or "")) or STYLE_BY_ID[DEFAULT_STYLE]


def resolve_style(style_id: Optional[str], opts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Apply user customisations (size, case, colours, font, position) to a preset."""
    base = get_style(style_id)
    st = dict(base)
    st["glows"] = [dict(g) for g in (base.get("glows") or [])]
    st["lines"] = base.get("lines")
    o = opts or {}

    try:
        sc = float(o.get("scale") or 1.0)
    except (TypeError, ValueError):
        sc = 1.0
    st["size_scale"] = min(1.8, max(0.55, sc))

    if "upper" in o and o["upper"] not in (None, ""):
        st["upper"] = str(o["upper"]).lower() in ("1", "true", "yes", "on")

    hi = norm_hex(o.get("highlight"))
    if hi:
        st["highlight"] = hi
        if st["layout"] == "stack" and not base.get("lines"):
            st["lines"] = _stack_lines(st, accent=hi)
    base_c = norm_hex(o.get("base"))
    if base_c:
        st["base"] = base_c
    font = str(o.get("font") or "").strip()
    if font and len(font) <= 40 and re.fullmatch(r"[A-Za-z0-9 _-]+", font):
        st["font"] = font
        st["bold"] = False
        st["italic"] = False
        if st["layout"] == "stack" and not base.get("lines"):
            st["lines"] = _stack_lines(st, headline_font=font)

    pos = str(o.get("position") or "").strip().lower()
    if pos in ("lower", "low", "bottom"):
        st["anchor"] = "bottom"
        if st["layout"] == "word":
            st["y_frac"] = 0.74
            st["anchor"] = "center"
        if st["layout"] == "stack":
            st["y_frac"] = 0.68
            st["anchor"] = "center"
    elif pos in ("center", "middle", "mid"):
        st["anchor"] = "center"
        st["y_frac"] = 0.56 if st["layout"] != "stack" else 0.47
    elif pos in ("upper", "high", "top"):
        st["anchor"] = "center"
        st["y_frac"] = 0.30
        if st["layout"] == "line":
            st["anchor"] = "center"
            st["y_frac"] = 0.24
    return st


def _stack_lines(st: Dict[str, Any], accent: Optional[str] = None, headline_font: Optional[str] = None) -> List[Dict[str, Any]]:
    specs = [dict(x) for x in (st.get("lines") or STACK_LINES)]
    if accent:
        specs[0]["glow"] = accent
        specs[0]["color"] = accent
    if headline_font:
        specs[0]["font"] = headline_font
        specs[0]["bold"] = False
    return specs


def _stack_specs(st: Dict[str, Any]) -> List[Dict[str, Any]]:
    if st.get("lines"):
        return st["lines"]
    return _stack_lines(st)


# --------------------------------------------------------------------------
# Public metadata
# --------------------------------------------------------------------------

def _public_css(st: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "font": st.get("css_font") or "sans-serif",
        "weight": 800 if st.get("bold") else 600,
        "italic": bool(st.get("italic")),
        "color": st["base"],
        "highlight": st["highlight"],
        "stroke": st["outline_col"] if st.get("outline") else None,
        "glow": (st.get("glows") or [{}])[0].get("color") if st.get("glows") else None,
        "upper": bool(st.get("upper")),
    }


def public_style(st: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": st["id"], "name": st["name"], "category": st["category"], "tag": st.get("tag", ""),
        "blurb": st.get("blurb", ""), "rank": st["rank"], "font": st["font"],
        "upper": bool(st.get("upper")), "layout": st.get("layout", "line"),
        "size": st["size"], "highlight": st["highlight"], "base": st["base"],
        "anchor": st.get("anchor", "bottom"), "position": _position_label(st),
        "motion": motion_label(st), "animated": bool(motion_kind(st)),
        "css": _public_css(st),
    }


_WORD_MOTION_LABELS = {
    "pop": "Pop-in", "bounce": "Bounce", "pulse": "Pulse", "fade": "Fade",
    "slide": "Slide up", "drop": "Drop in", "flicker": "Neon flicker",
    "jelly": "Jelly bounce", "glowpulse": "Glow pulse", "zoom": "Zoom punch",
    "shake": "Shake", "swap": "Swap pop",
}
_LINE_MOTION_LABELS = {
    "slide": "Slide up", "drop": "Drop in", "fade": "Fade-in", "pop": "Pop-in",
    "sweep": "Karaoke sweep", "build": "Build reveal", "shake": "Word shake", "weight": "Weight shift",
    "punch": "Punch-in", "kinetic": "Kinetic keyword pop",
}


def motion_kind(st: Dict[str, Any]) -> str:
    """Short id of the motion a preset plays ('' when it is static)."""
    layout = st.get("layout", "line")
    if layout == "word":
        return str(st.get("word_anim") or "pop")
    if layout == "type":
        return "type"
    if layout == "scramble":
        return "scramble"
    anim = str(st.get("anim") or "none")
    if layout == "stack":
        return "" if anim in ("", "none") else anim
    hm = str(st.get("highlight_mode") or "")
    if hm in ("shake", "weight", "kinetic"):
        return hm
    return "" if anim in ("", "none") else anim


def motion_label(st: Dict[str, Any]) -> str:
    k = motion_kind(st)
    if not k:
        return ""
    if k == "type":
        return "Typewriter"
    if k == "scramble":
        return "Scramble decode"
    if st.get("layout") == "word":
        return _WORD_MOTION_LABELS.get(k, k.title())
    return _LINE_MOTION_LABELS.get(k, k.title())


def _position_label(st: Dict[str, Any]) -> str:
    if st.get("anchor") == "bottom":
        return "lower"
    y = st.get("y_frac") or 0.5
    if y >= 0.64:
        return "lower"
    if y <= 0.34:
        return "upper"
    return "center"


def list_styles() -> List[Dict[str, Any]]:
    return [public_style(s) for s in STYLES]


def styles_brief() -> List[Dict[str, Any]]:
    return [{"id": s["id"], "name": s["name"], "category": s["category"], "tag": s.get("tag", "")} for s in STYLES]


def _windows_fonts_dir() -> Optional[Path]:
    import os
    w = os.environ.get("WINDIR") or os.environ.get("SystemRoot")
    return (Path(w) / "Fonts") if w else None


def font_choices() -> Dict[str, List[Dict[str, str]]]:
    bundled = []
    for fam, files in FONT_FILES.items():
        have = [f for f in files if (FONTS_DIR / f).is_file()]
        if have:
            bundled.append({"family": fam, "label": fam, "files": len(have)})
    system_fams = [{"family": "Impact (Windows)"}]  # placeholder replaced below
    system_fams = []
    wdir = _windows_fonts_dir()
    if wdir and wdir.is_dir():
        for fam, fname in WINDOWS_FONT_FILES:
            if (wdir / fname).is_file():
                system_fams.append({"family": fam, "label": fam + " · Windows", "file": fname})
    return {"bundled": bundled, "windows": system_fams}


# --------------------------------------------------------------------------
# Cues & tokens
# --------------------------------------------------------------------------

def _esc(text: Any) -> str:
    t = str(text if text is not None else "")
    t = t.replace("\r", " ").replace("\n", " ")
    t = t.replace("\\", "/").replace("{", "(").replace("}", ")")
    return re.sub(r"\s+", " ", t).strip()


def add_word_timings(cues: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return cues that are guaranteed to carry word timings."""
    out: List[Dict[str, Any]] = []
    for c in cues or []:
        try:
            start, end = float(c.get("start", 0.0)), float(c.get("end", 0.0))
        except (TypeError, ValueError):
            continue
        text = str(c.get("text", "")).strip()
        if end <= start:
            end = start + 0.4
        words = [dict(w) for w in (c.get("words") or []) if str(w.get("text", "")).strip()]
        if not words:
            toks = text.split()
            if not toks:
                continue
            weights = [max(1, len(t)) for t in toks]
            total = float(sum(weights))
            t = start
            for tok, wgt in zip(toks, weights):
                d = (end - start) * (wgt / total)
                words.append({"start": round(t, 3), "end": round(t + d, 3), "text": tok})
                t += d
        out.append({"start": start, "end": end, "text": " ".join(str(w["text"]) for w in words), "words": words})
    return out


def demo_cues(text: Optional[str], duration: float = 7.0, wpc: int = 4, start: float = 0.0,
              word_dur: float = 0.44, max_words: int = 16) -> List[Dict[str, Any]]:
    toks = [t for t in re.split(r"\s+", str(text or DEMO_TEXT).strip()) if t][:max_words]
    if not toks:
        toks = DEMO_TEXT.split()
    cues: List[Dict[str, Any]] = []
    t = 0.0
    for i in range(0, len(toks), max(1, wpc)):
        chunk = toks[i:i + max(1, wpc)]
        words = []
        for tok in chunk:
            words.append({"start": round(t, 3), "end": round(t + word_dur, 3), "text": tok})
            t += word_dur
        cues.append({"start": words[0]["start"], "end": words[-1]["end"],
                     "text": " ".join(chunk), "words": words})
    total = t
    room = max(0.5, float(duration) - 0.15)
    if total > room and total > 0:
        f = room / total
        for c in cues:
            c["start"] = c["start"] * f
            c["end"] = c["end"] * f
            for w in c["words"]:
                w["start"] = round(w["start"] * f, 3)
                w["end"] = round(w["end"] * f, 3)
    if start:
        for c in cues:
            c["start"] += start
            c["end"] += start
            for w in c["words"]:
                w["start"] += start
                w["end"] += start
    return cues


def cues_from_words(words: Sequence[Dict[str, Any]], layout: str = "line", wpc: int = 4) -> List[Dict[str, Any]]:
    """Group raw word timings into caption cues appropriate for a layout."""
    clean = []
    for w in words or []:
        try:
            txt = str(w.get("text", "")).strip()
            if not txt:
                continue
            s, e = float(w["start"]), float(w["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if e <= s:
            e = s + 0.08
        clean.append({"start": round(s, 3), "end": round(e, 3), "text": txt})
    if not clean:
        return []
    if layout == "word":
        return [{"start": w["start"], "end": w["end"], "text": w["text"], "words": [w]} for w in clean]
    from . import transcribe  # local import avoids a cycle at module load
    cues = transcribe.build_cues(clean, words_per_cue=max(1, int(wpc)))
    return add_word_timings(cues)


def preferred_wpc(st: Dict[str, Any], default_wpc: int = 4) -> int:
    if st.get("layout") == "word":
        return 1
    if st.get("wpc"):
        return int(st["wpc"])
    if st.get("layout") == "stack":
        return 4
    return max(1, int(default_wpc))


# --------------------------------------------------------------------------
# ASS rendering
# --------------------------------------------------------------------------

def _apply_case(text: Any, upper: bool) -> str:
    t = _esc(text)
    return t.upper() if upper else t


def _canvas_for(width: float, height: float) -> Tuple[int, int]:
    try:
        w, h = float(width or 1920), float(height or 1080)
    except (TypeError, ValueError):
        w, h = 1920.0, 1080.0
    if w <= 0 or h <= 0:
        return 1920, 1080
    if h > w * 1.12:
        return 1080, 1920
    if abs(w - h) <= min(w, h) * 0.12:
        return 1080, 1080
    return 1920, 1080


def _geometry(st: Dict[str, Any], PW: int, PH: int) -> Dict[str, Any]:
    S = PH / 1080.0
    size = max(18.0, float(st["size"]) * S * float(st.get("size_scale", 1.0)))
    anchor = st.get("anchor", "bottom")
    x = PW / 2.0
    if anchor == "bottom":
        y = PH - float(st.get("margin_v", 140)) * S
        an, an_num = "\\an2", 2
    else:
        yf = st.get("y_frac")
        if yf is None:
            yf = 0.52 if anchor == "center" else 0.22
        y = float(yf) * PH
        an, an_num = "\\an5", 5
    size_scale = float(st.get("size_scale", 1.0))
    outline_px = max(0, int(round(float(st.get("outline", 0)) * S * (size_scale if st.get("outline", 0) > 4 else 1.0))))
    shadow_px = max(0, int(round(float(st.get("shadow", 0)) * S)))
    border_style = 1
    outline_col = st.get("outline_col", "#000000")
    outline_alpha = int(st.get("outline_alpha", 0))
    box_pad = 0
    if st.get("box_bg"):
        border_style = 3
        box_pad = max(8, int(round(float(st.get("box_pad", 16)) * S * size_scale)))
        outline_px = box_pad
        outline_col = st.get("box_color", "#0E1116")
        outline_alpha = int(st.get("box_alpha", 0x20))
        shadow_px = 0
    return {
        "S": S, "size": size, "x": x, "y": y, "an": an, "an_num": an_num,
        "outline_px": outline_px, "shadow_px": shadow_px, "border_style": border_style,
        "outline_col": outline_col, "outline_alpha": outline_alpha, "box_pad": box_pad,
    }


def _active_token(tok: str, active: bool, st: Dict[str, Any], geo: Dict[str, Any],
                  base_col: Optional[str] = None) -> str:
    if not active:
        return tok
    mode = st.get("highlight_mode", "color")
    hi = st.get("highlight", "#FFD400")
    base = base_col or st.get("base", "#FFFFFF")
    base_bgr = _bgr(base)
    if mode == "none":
        return tok
    if mode == "pop":
        return "{\\c%s\\fscx116\\fscy116\\t(0,110,\\fscx100\\fscy100)}%s{\\c%s\\fscx100\\fscy100}" % (_bgr(hi), tok, base_bgr)
    if mode == "box":
        pad = max(8, int(geo["size"] * 0.24))
        txt = st.get("highlight_active", "#000000")
        restore = "{\\c%s\\bord%d\\3c%s\\shad%d}" % (
            base_bgr, geo["outline_px"], _bgr(geo["outline_col"]), geo["shadow_px"])
        return "{\\c%s\\bord%d\\3c%s\\shad0}%s%s" % (_bgr(txt), pad, _bgr(hi), tok, restore)
    if mode == "kinetic":
        # Keyword box that scales and pops in as the word lands (reel kinetic type).
        pad = max(8, int(round(geo["size"] * 0.22)))
        txt = st.get("highlight_active", "#141414")
        restore = "{\\c%s\\bord%d\\3c%s\\shad%d}" % (
            base_bgr, geo["outline_px"], _bgr(geo["outline_col"]), geo["shadow_px"])
        return ("{\\c%s\\bord%d\\3c%s\\shad0\\fscx62\\fscy62"
                "\\t(0,90,\\fscx116\\fscy116)\\t(90,180,\\fscx100\\fscy100)}%s%s") % (
            _bgr(txt), pad, _bgr(hi), tok, restore)
    if mode == "underline":
        return "{\\c%s\\u1}%s{\\c%s\\u0}" % (_bgr(hi), tok, base_bgr)
    if mode == "shake":
        return ("{\\c%s\\fscx118\\fscy118\\frz-4\\t(0,70,\\frz4)\\t(70,140,\\frz-3)"
                "\\t(140,230,\\frz0\\fscx100\\fscy100)}%s{\\c%s\\fscx100\\fscy100\\frz0}") % (_bgr(hi), tok, base_bgr)
    if mode == "weight":
        base_b = -1 if st.get("bold") else 0
        return ("{\\b1\\c%s\\fscx110\\fscy110\\t(0,110,\\fscx100\\fscy100)}%s{\\b%d\\c%s\\fscx100\\fscy100}") % (
            _bgr(hi), tok, base_b, base_bgr)
    return "{\\c%s}%s{\\c%s}" % (_bgr(hi), tok, base_bgr)


def _events_line(st, cues, PW, PH, geo) -> List[Tuple[int, float, float, str]]:
    S, x, y, size = geo["S"], geo["x"], geo["y"], geo["size"]
    anim = st.get("anim", "none")
    plate = bool(st.get("plate"))
    txt_layer = 1 if plate else 0
    geo_txt = dict(geo, outline_px=0, outline_col="#000000", shadow_px=0) if plate else geo
    plate_tags = ""
    if plate:
        # Backing plate: a second copy of the line with the text fill hidden so
        # only the opaque box border shows, letting keyword boxes pop on top.
        plate_tags = "{\\1a&HFF&\\bord%d\\3c%s\\3a&H%02X&\\shad0}" % (
            geo["box_pad"], _bgr(st.get("box_color", "#0E1116")), int(st.get("box_alpha", 0)) & 0xFF)
    max_chars = max(7, int(PW * 0.86 / (size * 0.56)))
    events: List[Tuple[int, float, float, str]] = []
    for cue in cues:
        words = cue.get("words") or []
        if not words:
            continue
        n = len(words)
        toks = [_apply_case(w["text"], st.get("upper", True)) for w in words]
        breaks = set()
        cur = 0
        for i, t in enumerate(toks):
            if i and cur + 1 + len(t) > max_chars:
                breaks.add(i)
                cur = len(t)
            else:
                cur += (1 if cur else 0) + len(t)

        tilt = float(st.get("tilt", 0.0) or 0.0)
        tilt_tag = ("\\frz%g" % tilt) if tilt else ""

        def prefix(k: int) -> str:
            tags: List[str] = []
            if k == 0 and anim == "slide":
                tags.append("\\move(%d,%d,%d,%d,0,180)" % (x, y + int(42 * S), x, y))
            elif k == 0 and anim == "drop":
                tags.append("\\move(%d,%d,%d,%d,0,180)" % (x, y - int(36 * S), x, y))
            else:
                tags.append("\\pos(%d,%d)" % (x, y))
                if tilt_tag:
                    tags.append(tilt_tag)
            if k == 0:
                if anim == "pop":
                    tags.append("\\fscx80\\fscy80\\t(0,120,\\fscx105\\fscy105)\\t(120,230,\\fscx100\\fscy100)")
                elif anim == "punch":
                    r0 = tilt - 5.0 if tilt else -4.0
                    r1 = tilt + 1.6
                    tags.append("\\fscx74\\fscy74\\frz%g\\t(0,110,\\fscx108\\fscy108\\frz%g)\\t(110,200,\\fscx100\\fscy100\\frz%g)" % (
                        r0, r1, tilt))
                    tags.append("\\fad(0,40)")
                elif anim == "fade":
                    tags.append("\\fad(180,60)")
                elif anim in ("slide", "drop"):
                    tags.append("\\fad(60,60)")
            if k == n - 1:
                if anim != "punch":
                    tags.append("\\fad(0,50)")
            return "{" + "".join(tags) + "}"

        def body(active: int) -> str:
            parts: List[str] = []
            for i, t in enumerate(toks):
                if i in breaks:
                    parts.append("\\N")
                elif i:
                    parts.append(" ")
                parts.append(_active_token(t, i == active, st, geo_txt))
            return "".join(parts)

        def plain(end: int) -> str:
            parts: List[str] = []
            for i in range(end + 1):
                if i in breaks:
                    parts.append("\\N")
                elif i:
                    parts.append(" ")
                parts.append(toks[i])
            return "".join(parts)

        if anim == "build":
            # Words accumulate one at a time and stay; the newest word is active.
            for k, w in enumerate(words):
                start = float(cue["start"]) if k == 0 else max(float(cue["start"]), float(w["start"]) - 0.02)
                end = float(cue["end"]) if k == n - 1 else max(start + 0.04, float(words[k + 1]["start"]) - 0.01)
                parts: List[str] = []
                for i in range(k + 1):
                    if i in breaks:
                        parts.append("\\N")
                    elif i:
                        parts.append(" ")
                    parts.append(_active_token(toks[i], i == k, st, geo_txt))
                tags = "{\\pos(%d,%d)%s%s}" % (x, y, tilt_tag, "\\fad(0,50)" if k == n - 1 else "")
                if plate:
                    events.append((0, start, end, tags + plate_tags + plain(k)))
                events.append((txt_layer, start, end, tags + "".join(parts)))
            continue

        for k, w in enumerate(words):
            start = float(cue["start"]) if k == 0 else max(float(cue["start"]), float(w["start"]) - 0.02)
            end = float(cue["end"]) if k == n - 1 else max(start + 0.04, float(words[k + 1]["start"]) - 0.01)
            if plate:
                events.append((0, start, end, prefix(k) + plate_tags + plain(n - 1)))
            events.append((txt_layer, start, end, prefix(k) + body(k)))
    return events


def _events_sweep(st, cues, PW, PH, geo) -> List[Tuple[int, float, float, str]]:
    """Real karaoke fill: unsung words in the base colour, \\kf wipes them to highlight."""
    S, x, y, size = geo["S"], geo["x"], geo["y"], geo["size"]
    max_chars = max(7, int(PW * 0.86 / (size * 0.56)))
    hi = st.get("highlight", "#FFD400")
    base = st.get("base", "#FFFFFF")
    events: List[Tuple[int, float, float, str]] = []
    for cue in cues:
        words = cue.get("words") or []
        if not words:
            continue
        toks = [_apply_case(w["text"], st.get("upper", True)) for w in words]
        breaks = set()
        cur = 0
        for i, t in enumerate(toks):
            if i and cur + 1 + len(t) > max_chars:
                breaks.add(i)
                cur = len(t)
            else:
                cur += (1 if cur else 0) + len(t)
        start, end = float(cue["start"]), float(cue["end"])
        if end <= start + 0.02:
            continue
        head = "{\\pos(%d,%d)\\1c%s\\2c%s\\fad(70,70)}" % (x, y, _bgr(hi), _bgr(base))
        parts: List[str] = [head]
        cursor = start
        n = len(words)
        for i, w in enumerate(words):
            try:
                ws, we = float(w["start"]), float(w["end"])
            except (KeyError, TypeError, ValueError):
                ws, we = cursor, cursor + 0.2
            ws = max(start, min(end, ws))
            we = max(ws + 0.04, min(end, we))
            if ws > cursor + 0.005:
                parts.append("{\\k%d}" % max(1, int(round((ws - cursor) * 100.0))))
            fill = (end - ws) if i == n - 1 else max(0.04, min(we, end) - ws)
            lead = "\\N" if i in breaks else ""
            tail = " " if i < n - 1 else ""
            parts.append("{\\kf%d}%s%s%s" % (max(1, int(round(fill * 100.0))), lead, toks[i], tail))
            cursor = max(cursor, we)
        events.append((0, start, end, "".join(parts)))
    return events


def _events_word(st, cues, PW, PH, geo) -> List[Tuple[int, float, float, str]]:
    S, x, y, base_size = geo["S"], geo["x"], geo["y"], geo["size"]
    anim = st.get("word_anim", "pop")
    glows = st.get("glows") or []
    ring_on = bool(st.get("ring"))
    layer_off = 1 if ring_on else 0
    base_layer = len(glows) + layer_off
    # mirrors the header style
    main_tags = "\\bord%d\\3c%s\\shad%d\\4c%s\\4a&H%02X&" % (
        geo["outline_px"], _bgr(st.get("outline_col", "#000000")), geo["shadow_px"],
        _bgr(st.get("back", "#000000")), int(st.get("back_alpha", 0x80)))
    ring_col = st.get("ring_color") or st.get("highlight") or "#FFFFFF"
    ring_px = max(2, int(round(float(st.get("ring_px", 6)) * S)))
    events: List[Tuple[int, float, float, str]] = []
    for cue in cues:
        words = cue.get("words") or []
        n = len(words)
        for k, w in enumerate(words):
            start = float(cue["start"]) if k == 0 else max(float(cue["start"]), float(w["start"]) - 0.02)
            end = float(cue["end"]) if k == n - 1 else max(start + 0.05, float(words[k + 1]["start"]) - 0.01)
            tok = _apply_case(w["text"], st.get("upper", True))
            if not tok:
                continue
            if ring_on:
                # Hand-drawn-ish ellipse stroked around the word (vector drawing).
                rx = min(PW * 0.44, max(base_size * 1.5, len(tok) * base_size * 0.36 + base_size * 0.45))
                ry = min(PH * 0.22, base_size * 0.95)
                kx, ky = 0.5523 * rx, 0.5523 * ry
                # Drawn in 0..2rx / 0..2ry box; libass anchors the drawing box
                # (not path origin) at \pos, so \an5 keeps the ellipse on the word.
                coords = [2 * rx, ry, 2 * rx, ry + ky, rx + kx, 2 * ry, rx, 2 * ry,
                          rx - kx, 2 * ry, 0, ry + ky, 0, ry,
                          0, ry - ky, rx - kx, 0, rx, 0,
                          rx + kx, 0, 2 * rx, ry - ky, 2 * rx, ry]
                path = "m %d %d b %d %d %d %d %d %d b %d %d %d %d %d %d b %d %d %d %d %d %d b %d %d %d %d %d %d" % tuple(
                    int(round(c)) for c in coords)
                ring = ("{\\an5\\pos(%d,%d)\\p1\\bord%d\\3c%s\\1a&HFF&\\shad0\\blur0\\fad(70,70)"
                        "\\frz-5\\fscx84\\fscy84\\t(0,170,\\fscx106\\fscy106)\\t(170,270,\\fscx100\\fscy100)}%s{\\p0}") % (
                    x, y, ring_px, _bgr(ring_col), path)
                events.append((0, start, end, ring))
            fs_adj = ""
            if len(tok) > 11:
                fs_adj = "\\fs%d" % int(max(base_size * 0.42, base_size * min(1.0, 11.0 / len(tok))))
            geo_tag = "\\an5\\pos(%d,%d)" % (x, y)
            if anim == "slide":
                geo_tag = "\\an5\\move(%d,%d,%d,%d,0,150)" % (x, y + int(36 * S), x, y)
            elif anim == "drop":
                geo_tag = "\\an5\\move(%d,%d,%d,%d,0,170)" % (x, y - int(40 * S), x, y)
            motion = ""
            if anim == "pop":
                motion = "\\fscx58\\fscy58\\t(0,100,\\fscx110\\fscy110)\\t(100,215,\\fscx100\\fscy100)"
            elif anim == "bounce":
                motion = "\\fscx100\\fscy100\\t(0,90,\\fscx114\\fscy84)\\t(90,220,\\fscx94\\fscy108)\\t(220,340,\\fscx100\\fscy100)"
            elif anim == "pulse":
                motion = "\\fscx100\\fscy100\\t(0,110,\\fscx112\\fscy112)\\t(110,270,\\fscx100\\fscy100)"
            elif anim == "flicker":
                motion = ("\\fscx100\\fscy100\\t(0,50,\\fscx107\\fscy107)\\t(50,110,\\fscx98\\fscy98)"
                          "\\t(110,170,\\fscx103\\fscy103)\\t(170,240,\\fscx100\\fscy100)")
            elif anim == "jelly":
                motion = ("\\fscx72\\fscy92\\frz-7\\t(0,90,\\fscx112\\fscy106\\frz4)"
                          "\\t(90,170,\\fscx95\\fscy98\\frz-2)\\t(170,250,\\fscx100\\fscy100\\frz0)")
            elif anim == "glowpulse":
                motion = ("\\fscx92\\fscy92\\t(0,130,\\fscx105\\fscy105)\\t(130,400,\\fscx97\\fscy97)"
                          "\\t(400,670,\\fscx104\\fscy104)\\t(670,940,\\fscx98\\fscy98)"
                          "\\t(940,1210,\\fscx103\\fscy103)\\t(1210,1480,\\fscx100\\fscy100)")
            elif anim == "zoom":
                motion = "\\fscx100\\fscy100\\t(0,70,\\fscx126\\fscy126)\\t(70,190,\\fscx100\\fscy100)"
            elif anim == "shake":
                motion = ("\\fscx100\\fscy100\\frz-3\\t(0,60,\\frz3\\fscx114\\fscy114)"
                          "\\t(60,120,\\frz-2)\\t(120,200,\\frz0\\fscx100\\fscy100)")
            elif anim == "swap":
                motion = ("\\fscx72\\fscy72\\frz3\\t(0,110,\\fscx108\\fscy108\\frz0)"
                          "\\t(110,200,\\fscx100\\fscy100)")
            elif anim == "fade":
                motion = ""
            pop_like = anim in ("pop", "bounce", "pulse", "flicker", "jelly", "glowpulse", "zoom", "shake", "swap")
            fade = "\\fad(%d,%d)" % ((0 if pop_like else 90), 45 if k < n - 1 else 70)
            for gi, g in enumerate(glows):
                galpha = int(g.get("alpha", 0x50))
                grow = max(1, int(round(float(g.get("grow", 4)) * S)))
                blur = max(0.5, float(g.get("blur", 10)) * S)
                gcol = _bgr(g.get("color", "#FFFFFF"))
                glow_motion = ""
                if anim == "glowpulse":
                    glow_motion = "\\t(0,220,\\blur%.1f)\\t(220,520,\\blur%.1f)\\t(520,820,\\blur%.1f)\\t(820,1120,\\blur%.1f)" % (
                        blur * 1.7, blur * 0.6, blur * 1.6, blur)
                tags = "{%s%s%s%s%s\\bord%d\\3c%s\\1c%s\\blur%.1f\\1a&H%02X&\\3a&H%02X&}" % (
                    geo_tag, motion, fs_adj, fade, glow_motion, grow, gcol, gcol, blur, galpha, galpha)
                events.append((gi + layer_off, start, end, tags + tok))
            tags = "{%s%s%s%s%s}" % (geo_tag, motion, fs_adj, fade, main_tags)
            events.append((base_layer, start, end, tags + tok))
    return events


def _events_stack(st, cues, PW, PH, geo) -> List[Tuple[int, float, float, str]]:
    S, x = geo["S"], geo["x"]
    base_size = geo["size"]
    y = float(st.get("y_frac") or 0.47) * PH
    specs = _stack_specs(st)
    hi_default = st.get("highlight", "#FFC83D")
    events: List[Tuple[int, float, float, str]] = []
    for cue in cues:
        words = cue.get("words") or []
        n = len(words)
        if not n:
            continue
        if n == 1:
            groups = [[0]]
        elif n == 2:
            groups = [[0], [1]]
        elif n == 3:
            groups = [[0], [1], [2]]
        else:
            a = max(1, int(round(n * 0.36)))
            b = max(1, int(round((n - a) * 0.42)))
            b = min(b, n - a - 1)
            groups = [list(range(0, a)), list(range(a, a + b)), list(range(a + b, n))]
        groups = groups[:max(1, len(specs))]

        anim = st.get("anim", "none")
        hm = st.get("highlight_mode", "color")

        def build(active: int, visible: List[List[int]]) -> str:
            lines_out: List[str] = []
            for gi, idxs in enumerate(visible):
                sp = specs[min(gi, len(specs) - 1)]
                fs = int(base_size * float(sp.get("scale", 0.8)))
                glow = sp.get("glow")
                col = sp.get("color", "#FFFFFF")
                tags = [
                    "\\fn" + str(sp.get("font", "Barlow")),
                    "\\fs%d" % fs,
                    "\\b%d" % (-1 if sp.get("bold") else 0),
                    "\\i%d" % (1 if sp.get("italic") else 0),
                    "\\c" + _bgr(col),
                    "\\fsp%.1f" % (float(sp.get("tracking", 0)) * S),
                ]
                out_px = max(0, int(2 * S))
                out_col = "#000000"
                if glow:
                    out_px = max(1, int(fs * 0.035))
                    out_col = glow
                    tags += [
                        "\\3c" + _bgr(glow),
                        "\\bord%d" % out_px,
                        "\\blur%.1f" % max(0.6, fs * 0.018),
                        "\\shad0",
                    ]
                else:
                    tags += ["\\bord0", "\\shad%d" % out_px, "\\blur0", "\\4c" + _bgr("#000000")]
                geo_line = dict(geo, size=float(fs), outline_px=out_px, outline_col=out_col,
                                shadow_px=0 if glow else out_px)
                parts = ["{" + "".join(tags) + "}"]
                # A freshly revealed line scales in as a block; later words only pop the active token.
                if anim == "build" and gi == len(visible) - 1 and active in idxs and idxs[0] == active:
                    parts.append("{\\fscx78\\fscy78\\t(0,100,\\fscx108\\fscy108)\\t(100,180,\\fscx100\\fscy100)}")
                for pos, wi in enumerate(idxs):
                    if pos:
                        parts.append(" ")
                    tok = _apply_case(words[wi]["text"], bool(sp.get("upper")))
                    if wi == active and hm != "none":
                        if hm == "color":
                            acol = sp.get("active") or hi_default
                            parts.append("{\\c%s}%s{\\c%s}" % (_bgr(acol), tok, _bgr(col)))
                        else:
                            parts.append(_active_token(tok, True, st, geo_line, base_col=col))
                    else:
                        parts.append(tok)
                if anim == "build":
                    parts.append("{\\fscx100\\fscy100}")
                lines_out.append("".join(parts))
            return "\\N".join(lines_out)

        group_of: Dict[int, int] = {}
        for gi, idxs in enumerate(groups):
            for wi in idxs:
                group_of[wi] = gi
        for k, w in enumerate(words):
            start = float(cue["start"]) if k == 0 else max(float(cue["start"]), float(w["start"]) - 0.02)
            end = float(cue["end"]) if k == n - 1 else max(start + 0.04, float(words[k + 1]["start"]) - 0.01)
            visible = groups[:group_of[k] + 1] if anim == "build" else groups
            pre = "{\\an5\\pos(%d,%d)%s}" % (x, y, "\\fad(90,0)" if k == 0 else "")
            events.append((0, start, end, pre + build(k, visible)))
    return events


def _wrap_string(text: str, max_chars: int) -> str:
    words = text.split(" ")
    lines: List[str] = []
    cur = ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > max_chars:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w) if cur else w
    if cur:
        lines.append(cur)
    return "\\N".join(lines)


def _events_type(st, cues, PW, PH, geo) -> List[Tuple[int, float, float, str]]:
    S, x, y, size = geo["S"], geo["x"], geo["y"], geo["size"]
    max_chars = max(12, int(PW * 0.84 / (size * 0.58)))
    cursor = st.get("cursor", "_")
    prompt = st.get("prompt", "")
    events: List[Tuple[int, float, float, str]] = []
    for cue in cues:
        words = cue.get("words") or []
        full = prompt + " ".join(_apply_case(w["text"], st.get("upper", False)) for w in words)
        if not full.strip():
            continue
        nchars = len(full)
        start, end = float(cue["start"]), float(cue["end"])
        dur = max(0.2, end - start)
        step = min(0.065, max(0.018, dur / (nchars + 3)))
        t = start
        geo_tag = "{\\an%s\\pos(%d,%d)}" % (geo["an_num"], x, y)
        # If the cue is long, scale typing so it completes by ~80% of the cue.
        if nchars * step > dur * 0.85:
            step = max(0.012, dur * 0.85 / nchars)
        for i in range(1, nchars + 1):
            if t >= end - 0.01:
                break
            seg_end = min(end, t + step, start + dur * 0.92)
            txt = _wrap_string(full[:i], max_chars) + cursor
            events.append((0, t, seg_end, geo_tag + _esc_breaks(txt)))
            t = seg_end
        if t < end - 0.02:
            tail = _wrap_string(full, max_chars) + (cursor if st.get("cursor_blink") else "")
            events.append((0, t, end, geo_tag + "{\\fad(0,80)}" + _esc_breaks(tail)))
    return events


def _esc_breaks(text: str) -> str:
    """Keep \\N line breaks while protecting braces in user text."""
    parts = text.split("\\N")
    return "\\N".join(_esc(p) for p in parts)


SCRAMBLE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789#$%&@?*"


def _events_scramble(st, cues, PW, PH, geo) -> List[Tuple[int, float, float, str]]:
    """Decode effect: each line resolves from a rapid shuffle of random glyphs."""
    import random
    size, x, y = geo["size"], geo["x"], geo["y"]
    max_chars = max(12, int(PW * 0.84 / (size * 0.60)))
    pool = _esc(st.get("scramble_chars") or SCRAMBLE_CHARS) or SCRAMBLE_CHARS
    events: List[Tuple[int, float, float, str]] = []
    for cue in cues:
        words = cue.get("words") or []
        full = " ".join(_apply_case(w["text"], st.get("upper", True)) for w in words)
        if not full.strip():
            continue
        start, end = float(cue["start"]), float(cue["end"])
        dur = max(0.2, end - start)
        total = len(full)
        sc = min(0.5, max(0.18, dur * 0.42), 0.026 * max(1, total))
        sc = min(sc, max(0.12, dur * 0.55))
        steps = max(4, min(14, int(round(sc / 0.035))))
        step = sc / steps
        rng = random.Random("%s|%.2f" % (full, start))
        geo_tag = "{\\an%s\\pos(%d,%d)}" % (geo["an_num"], x, y)

        def frame(progress: float) -> str:
            resolved = int(total * progress)
            chars = []
            for i, ch in enumerate(full):
                if ch == " ":
                    chars.append(" ")
                elif i < resolved:
                    chars.append(ch)
                else:
                    chars.append(pool[rng.randrange(len(pool))])
            return _esc_breaks(_wrap_string("".join(chars), max_chars))

        for s_i in range(steps):
            t0 = start + s_i * step
            t1 = min(end, start + (s_i + 1) * step + 0.004)
            if t1 <= t0 + 0.001:
                break
            events.append((0, t0, t1, geo_tag + frame(s_i / float(steps))))
        hold_start = min(end, start + sc)
        if hold_start < end - 0.01:
            tail = _esc_breaks(_wrap_string(full, max_chars)) + (st.get("cursor", "") or "")
            events.append((0, hold_start, end, geo_tag + "{\\fad(0,70)}" + tail))
    return events


def render_ass(cues: Sequence[Dict[str, Any]], style_id: Optional[str] = None,
               opts: Optional[Dict[str, Any]] = None, width: float = 1920, height: float = 1080) -> str:
    """Compile cues into a complete ASS script for the chosen style + overrides."""
    st = resolve_style(style_id, opts)
    PW, PH = _canvas_for(width, height)
    geo = _geometry(st, PW, PH)
    fixed = add_word_timings(cues)
    layout = st.get("layout", "line")

    base = st.get("base", "#FFFFFF")
    header_col = base
    secondary = st.get("highlight", "#FFD400")
    back_alpha = int(st.get("back_alpha", 0x80))
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: %d\n"
        "PlayResY: %d\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n"
        "YCbCr Matrix: TV.709\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Kit,%s,%d,%s,%s,%s,%s,%d,%d,0,0,100,100,%.1f,0,%d,%d,%d,%d,60,60,%d,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    ) % (
        PW, PH,
        str(st.get("font", "Anton")), int(round(geo["size"])),
        _scol(header_col, 0), _scol(secondary, 0),
        _scol(geo["outline_col"], geo["outline_alpha"]),
        _scol(st.get("back", "#000000"), back_alpha),
        -1 if st.get("bold") else 0, -1 if st.get("italic") else 0,
        float(st.get("spacing", 0)) * geo["S"],
        geo["border_style"], geo["outline_px"], geo["shadow_px"], geo["an_num"],
        max(0, int(round(float(st.get("margin_v", 140)) * geo["S"] if st.get("anchor") == "bottom" else 0))),
    )

    if layout == "word":
        events = _events_word(st, fixed, PW, PH, geo)
    elif layout == "stack":
        events = _events_stack(st, fixed, PW, PH, geo)
    elif layout == "scramble":
        events = _events_scramble(st, fixed, PW, PH, geo)
    elif layout == "type":
        events = _events_type(st, fixed, PW, PH, geo)
    elif st.get("anim") == "sweep":
        events = _events_sweep(st, fixed, PW, PH, geo)
    else:
        events = _events_line(st, fixed, PW, PH, geo)

    events = [e for e in events if e[2] > e[1] + 0.001]

    if st.get("card_bg"):
        # Full-frame colour card behind the captions (kinetic type reels look);
        # contiguous cues merge into one card so it does not blink between words.
        card_col = norm_hex(st.get("card_color")) or "#101010"
        card_a = int(st.get("card_alpha", 0)) & 0xFF
        runs: List[List[float]] = []
        for cue in fixed:
            s, e = float(cue["start"]), float(cue["end"])
            if e <= s + 0.01:
                continue
            if runs and s <= runs[-1][1] + 0.12:
                runs[-1][1] = max(runs[-1][1], e)
            else:
                runs.append([s, e])
        draw = ("{\\an7\\pos(0,0)\\p1\\bord0\\shad0\\1c%s\\1a&H%02X&\\fad(110,110)}"
                "m 0 0 l %d 0 %d %d 0 %d{\\p0}") % (_bgr(card_col), card_a, PW, PW, PH, PH)
        card_events = [(0, s, e, draw) for s, e in runs]
        events = card_events + [(layer + 1, s, e, text) for layer, s, e, text in events]

    events.sort(key=lambda e: (round(e[1], 3), e[0]))
    lines = []
    for layer, start, end, text in events:
        if end <= start:
            end = start + 0.05
        lines.append("Dialogue: %d,%s,%s,Kit,,0,0,0,,%s" % (
            int(layer), formats._ass_time(start), formats._ass_time(end), text))
    return header + "\n".join(lines) + "\n"


def write_style_ass(cues: Sequence[Dict[str, Any]], path: Path, style_id: Optional[str] = None,
                    opts: Optional[Dict[str, Any]] = None, width: float = 1920, height: float = 1080) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = render_ass(cues, style_id, opts, width=width, height=height)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
    return path


def styled_ass_for_words(words: Sequence[Dict[str, Any]], style_id: Optional[str], opts: Optional[Dict[str, Any]] = None,
                         default_wpc: int = 4) -> Tuple[str, List[Dict[str, Any]]]:
    """Return (ass_text, cues) for a raw words list and a style."""
    st = resolve_style(style_id, opts)
    cues = cues_from_words(words, layout=st.get("layout", "line"), wpc=preferred_wpc(st, default_wpc))
    return render_ass(cues, style_id, opts, width=1920, height=1080), cues
