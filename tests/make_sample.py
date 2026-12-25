"""Generate synthetic test media (no external assets needed).

Outputs under tests/media/:
  sample_main.mp4  - 24s 720p30, scene-ish content, beeps with silences
  sample_scenes.mp4 - 3 hard-cut color scenes (cuts at 3s and 6s)
  beats.wav        - 120 BPM click track, 20s
  speech.wav       - flite TTS speech (if the ffmpeg build supports flite)
  face.mp4         - drawn moving face (for reframe tracking)
  broll/           - 3 tiny clips named after keywords
"""

import math
import subprocess
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent / "media"


def run(cmd):
    proc = subprocess.run([str(c) for c in cmd],
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        raise RuntimeError("command failed (%d): %s\n%s"
                           % (proc.returncode, " ".join(str(c) for c in cmd), proc.stderr[-800:]))


def sample_main():
    out = OUT / "sample_main.mp4"
    if out.exists():
        return out
    audio_expr = (
        "if(lt(t,3)+between(t,6,9)+between(t,12,15)+between(t,18,21),"
        "0.5*sin(2*PI*440*t),0)"
    )
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=24",
        "-f", "lavfi", "-i", "aevalsrc='%s':s=44100:d=24" % audio_expr,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", str(out),
    ])
    return out


def sample_scenes():
    out = OUT / "sample_scenes.mp4"
    if out.exists():
        return out
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "color=c=red:s=640x360:d=3:r=30",
        "-f", "lavfi", "-i", "color=c=blue:s=640x360:d=3:r=30",
        "-f", "lavfi", "-i", "color=c=0x228822:s=640x360:d=3:r=30",
        "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "25", "-pix_fmt", "yuv420p",
        str(out),
    ])
    return out


def beats():
    out = OUT / "beats.wav"
    if out.exists():
        return out
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i",
        "aevalsrc='0.7*sin(2*PI*880*t)*exp(-40*mod(t,0.5))':s=44100:d=20",
        str(out),
    ])
    return out


def speech():
    out = OUT / "speech.wav"
    if out.exists():
        return out
    text = ("Hello world. This is a test of the automatic caption system. "
            "We are checking subtitles today. Thank you for watching.")
    try:
        run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "flite=text='%s':voice=slt" % text,
            "-ar", "16000", str(out),
        ])
        return out
    except subprocess.CalledProcessError:
        print("[sample] flite not available - speech sample skipped")
        return None


def face_video():
    out = OUT / "face.mp4"
    if out.exists():
        return out
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("[sample] pillow missing - face sample skipped")
        return None
    frames = OUT / "face_frames"
    frames.mkdir(exist_ok=True)
    for i in range(90):
        img = Image.new("RGB", (640, 360), (18, 18, 22))
        d = ImageDraw.Draw(img)
        x = int(220 + 120 * math.sin(i / 15.0))
        d.ellipse([x, 110, x + 130, 260], fill=(224, 172, 140))          # face
        d.ellipse([x + 32, 160, x + 50, 178], fill=(25, 25, 25))          # eye L
        d.ellipse([x + 80, 160, x + 98, 178], fill=(25, 25, 25))          # eye R
        d.arc([x + 40, 190, x + 92, 226], 20, 160, fill=(90, 40, 40), width=4)  # mouth
        img.save(frames / ("f_%03d.png" % i))
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-framerate", "25", "-i", str(frames / "f_%03d.png"),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        str(out),
    ])
    return out


def broll_library():
    lib = OUT / "broll"
    lib.mkdir(exist_ok=True)
    specs = {
        "city_night.mp4": "0x1a2a44",
        "coffee_closeup.mp4": "0x4a2e1a",
        "beach_sunset.mp4": "0x44301a",
    }
    for name, color in specs.items():
        out = lib / name
        if out.exists():
            continue
        run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=c=%s:s=640x360:d=2" % color,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p",
            str(out),
        ])
    return lib


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    made = []
    for fn in (sample_main, sample_scenes, beats, speech, face_video, broll_library):
        p = fn()
        if p:
            made.append(str(p))
    print("[sample] ready:")
    for m in made:
        print("   " + m)


if __name__ == "__main__":
    main()
