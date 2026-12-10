#!/usr/bin/env python3
"""Astral Age Sprint: One Minute of Star Magic.

Generates video.mp4 (1080x1920, 60 s, H.264 + AAC) end to end from code:
procedural nebula skies, a hooded traveller who opens and closes the film,
chrome rings, glowing sigils, crystal fields and an original synth-pad score.
No borrowed footage, art, music or characters: every pixel and every note is
computed here from numpy/Pillow primitives.

Usage: python3 make_video.py [out.mp4]   (writes frames to /tmp/astral-frames)
Requires: numpy, Pillow, ffmpeg/ffprobe on PATH.
"""
import math
import os
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
FPS = 24
DUR = 60
NFRAMES = FPS * DUR
FRAMES_DIR = "/home/hatch/workspace/tmp-astral-frames"
SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

rng = np.random.default_rng(7394)


def lerp(a, b, t):
    return a + (b - a) * t


def nebula(top, bottom, blobs, seed):
    """Vertical gradient + soft colour blobs + starfield, as a PIL image."""
    r = np.random.default_rng(seed)
    y = np.linspace(0, 1, H)[:, None]
    x = np.linspace(0, 1, W)[None, :]
    base = np.zeros((H, W, 3), dtype=np.float64)
    for c in range(3):
        base[:, :, c] = lerp(top[c], bottom[c], y)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    for (cx, cy, rad, col, amp) in blobs:
        d2 = ((xx - cx * W) ** 2 + (yy - cy * H) ** 2) / (rad * W) ** 2
        glow = amp * np.exp(-d2)
        for c in range(3):
            base[:, :, c] += glow * col[c]
    # faint grain so gradients band less
    base += r.normal(0, 3.0, (H, W, 1))
    img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(img, "RGBA")
    stars = r.random((520, 2))
    for sx, sy in stars:
        px, py = sx * W, sy * H
        br = int(120 + 135 * r.random())
        rad = 1 if r.random() < 0.85 else 2
        d.ellipse([px - rad, py - rad, px + rad, py + rad],
                  fill=(br, br, min(255, br + 30), 255))
    return img


def screen(base, layer):
    """Screen-blend an RGBA layer over an RGB base image (PIL C ops)."""
    scr = ImageChops.screen(base, layer.convert("RGB"))
    return Image.composite(scr, base, layer.split()[3])


def glow_layer(draw_fn, blur=10):
    """Draw at full res, blur at quarter res, return a full-res layer.

    Draw callbacks use full-resolution coordinates; only the blur runs
    small, which keeps the glow cheap without moving it."""
    full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(full)
    draw_fn(d, W, H)
    q = full.resize((W // 4, H // 4)).filter(
        ImageFilter.GaussianBlur(max(2, blur // 3)))
    return q.resize((W, H))


def traveller(d, cx, cy, s, orb_phase, scale=1.0):
    """Hooded traveller silhouette with a glowing staff orb. (cx, cy) = feet."""
    s *= scale
    # cloak: flared robe
    d.polygon([(cx - 52 * s, cy), (cx + 52 * s, cy),
               (cx + 30 * s, cy - 300 * s), (cx + 26 * s, cy - 330 * s),
               (cx - 26 * s, cy - 330 * s), (cx - 30 * s, cy - 300 * s)],
              fill=(16, 10, 34, 255))
    # shoulders / hood
    d.ellipse([cx - 46 * s, cy - 420 * s, cx + 46 * s, cy - 330 * s],
              fill=(16, 10, 34, 255))
    # face shadow with two glowing eyes
    d.ellipse([cx - 26 * s, cy - 408 * s, cx + 26 * s, cy - 356 * s],
              fill=(4, 2, 10, 255))
    pulse = 200 + int(55 * math.sin(orb_phase))
    for ex in (-11, 11):
        d.ellipse([cx + ex * s - 4 * s, cy - 388 * s,
                   cx + ex * s + 4 * s, cy - 380 * s],
                  fill=(255, pulse, 140, 255))
    # staff with orb
    sx = cx + 74 * s
    d.line([sx, cy - 10 * s, sx, cy - 430 * s], fill=(70, 55, 90, 255),
           width=max(2, int(7 * s)))
    orb_r = 26 * s * (1 + 0.08 * math.sin(orb_phase))
    d.ellipse([sx - orb_r, cy - 462 * s - orb_r, sx + orb_r,
               cy - 462 * s + orb_r], fill=(255, 214, 130, 255))


def crystal(d, cx, cy, w, h, hue):
    d.polygon([(cx, cy - h), (cx + w * 0.42, cy - h * 0.25),
               (cx + w * 0.3, cy + h * 0.55), (cx - w * 0.3, cy + h * 0.55),
               (cx - w * 0.42, cy - h * 0.25)], fill=hue + (235,))
    d.polygon([(cx, cy - h), (cx + w * 0.42, cy - h * 0.25),
               (cx, cy + h * 0.55)], fill=(255, 255, 255, 90))
    d.polygon([(cx, cy - h), (cx - w * 0.42, cy - h * 0.25),
               (cx, cy + h * 0.55)], fill=(255, 255, 255, 40))


def text_centre(img, y, text, font_path, size, fill, glow=True):
    font = ImageFont.truetype(font_path, size)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    bbox = d.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    d.text(((W - tw) / 2, y), text, font=font, fill=fill + (255,))
    if glow:
        # blur at quarter res, then screen-blend the glow back in
        q = layer.resize((W // 4, H // 4)).filter(ImageFilter.GaussianBlur(4))
        img.paste(screen(img, q.resize((W, H))), (0, 0))
    img.paste(layer, (0, 0), layer)
    return img


_BASE_CACHE = {}


def scene_base(i):
    """Static background per scene index (0..7). Cached: built once."""
    if i in _BASE_CACHE:
        return _BASE_CACHE[i]
    bg = _scene_base_uncached(i)
    _BASE_CACHE[i] = bg
    return bg


def _scene_base_uncached(i):
    if i == 0:
        return nebula((24, 8, 52), (8, 4, 26),
                      [(0.5, 0.30, 0.55, (150, 60, 190), 0.85),
                       (0.15, 0.75, 0.4, (40, 90, 180), 0.6),
                       (0.85, 0.65, 0.35, (200, 90, 120), 0.5)], 11)
    if i == 1:
        return nebula((6, 26, 44), (20, 4, 40),
                      [(0.5, 0.5, 0.6, (30, 170, 170), 0.8),
                       (0.8, 0.2, 0.35, (190, 60, 160), 0.55)], 22)
    if i == 2:
        return nebula((40, 8, 46), (10, 4, 30),
                      [(0.5, 0.42, 0.5, (190, 50, 150), 0.9),
                       (0.2, 0.85, 0.4, (90, 40, 170), 0.6)], 33)
    if i == 3:
        return nebula((8, 30, 48), (6, 10, 34),
                      [(0.3, 0.3, 0.5, (40, 160, 190), 0.8),
                       (0.75, 0.7, 0.45, (60, 90, 220), 0.6)], 44)
    if i == 4:
        return nebula((16, 8, 48), (6, 4, 24),
                      [(0.5, 0.25, 0.55, (120, 70, 200), 0.85),
                       (0.85, 0.8, 0.4, (30, 120, 190), 0.5)], 55)
    if i == 5:
        return nebula((52, 14, 40), (20, 6, 30),
                      [(0.5, 0.45, 0.65, (230, 90, 120), 0.9),
                       (0.2, 0.2, 0.4, (240, 170, 80), 0.55),
                       (0.85, 0.85, 0.4, (180, 60, 140), 0.5)], 66)
    if i == 6:
        return nebula((30, 12, 50), (8, 4, 26),
                      [(0.5, 0.45, 0.5, (240, 200, 120), 1.0),
                       (0.15, 0.8, 0.4, (150, 70, 190), 0.6)], 77)
    return nebula((22, 8, 50), (8, 4, 26),
                  [(0.5, 0.28, 0.55, (150, 60, 190), 0.85),
                   (0.8, 0.7, 0.4, (230, 170, 90), 0.55),
                   (0.15, 0.75, 0.35, (40, 110, 190), 0.5)], 88)


def render_frame(f):
    """One frame: f in 0..1439. Scene = f // 180, local time t in 0..7.5 s."""
    scene = min(7, f // 180)
    lt = (f % 180) / FPS
    ft = f / FPS
    img = scene_base(scene).copy()
    cx, cy = W // 2, 1330

    if scene == 0:
        # opening: traveller rises into frame, orb glow, title
        bob = 8 * math.sin(ft * 1.4)
        gl = glow_layer(lambda d, w, h: d.ellipse(
            [w // 2 + 92 - 190, 750 - 190, w // 2 + 92 + 190, 750 + 190],
            fill=(255, 200, 110, 150)), 26)
        img = screen(img, gl)
        d = ImageDraw.Draw(img, "RGBA")
        traveller(d, cx, cy + int(bob), 1.25, ft * 2.0)
        text_centre(img, 300, "ASTRAL AGE", SERIF, 110, (255, 226, 160))
        text_centre(img, 470, "a one-minute star spell", SANS, 44,
                    (210, 190, 255))
    elif scene == 1:
        # chrome rings turning over a teal nebula
        ang = lt * 12
        for k, (rad, col) in enumerate([(420, (90, 230, 230)),
                                        (300, (240, 120, 220)),
                                        (190, (255, 220, 140))]):
            gl = glow_layer(
                lambda d, w, h, rad=rad, col=col, ang=ang, k=k: (
                    d.ellipse([w // 2 - rad, 480 - rad * 0.75,
                               w // 2 + rad, 480 + rad * 0.75],
                              outline=col + (220,), width=7),
                    d.arc([w // 2 - rad, 480 - rad * 0.75,
                           w // 2 + rad, 480 + rad * 0.75],
                          start=ang + k * 40, end=ang + k * 40 + 120,
                          fill=(255, 255, 255, 255), width=12)),
                14)
            img = screen(img, gl)
        d = ImageDraw.Draw(img, "RGBA")
        traveller(d, cx, 1560, 0.85, ft * 2.0)
        text_centre(img, 1560, "the rings remember every sky", SANS, 40,
                    (190, 240, 255))
    elif scene == 2:
        # glowing sigil + crystals
        rot = int(lt * 6)
        sig = Image.new("RGBA", (700, 700), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sig)
        sd.ellipse([40, 40, 660, 660], outline=(255, 120, 210, 255), width=8)
        sd.ellipse([110, 110, 590, 590], outline=(255, 220, 150, 230),
                   width=5)
        for a in range(0, 360, 30):
            r1, r2 = 250, 300
            x1 = 350 + r1 * math.cos(math.radians(a))
            y1 = 350 + r1 * math.sin(math.radians(a))
            x2 = 350 + r2 * math.cos(math.radians(a))
            y2 = 350 + r2 * math.sin(math.radians(a))
            sd.line([x1, y1, x2, y2], fill=(255, 200, 120, 255), width=6)
        sd.polygon([(350, 150), (520, 450), (180, 450)],
                   outline=(140, 230, 255, 255), width=6)
        sig = sig.rotate(rot, resample=Image.BICUBIC, center=(350, 350))
        full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        full.paste(sig.filter(ImageFilter.GaussianBlur(16)), (190, 480))
        img = screen(img, full)
        full2 = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        full2.paste(sig, (190, 480), sig)
        img.paste(full2, (0, 0), full2)
        d = ImageDraw.Draw(img, "RGBA")
        for (px, py, w, h, hue) in [(250, 1500, 130, 260, (150, 90, 230)),
                                    (540, 1560, 110, 210, (90, 200, 230)),
                                    (820, 1490, 140, 280, (230, 110, 190))]:
            crystal(d, px, py, w, h, hue)
        text_centre(img, 330, "the sigil wakes", SERIF, 72, (255, 210, 235))
    elif scene == 3:
        # crystal field, slow drift
        gl = glow_layer(lambda d, w, h: d.ellipse(
            [w // 2 - 120, 950 - 120, w // 2 + 120, 950 + 120],
            fill=(170, 230, 255, 130)), 30)
        img = screen(img, gl)
        d = ImageDraw.Draw(img, "RGBA")
        drift = int(18 * math.sin(lt * 0.8))
        for (px, py, w, h, hue) in [
                (200, 700, 150, 340, (90, 200, 230)),
                (520, 950, 190, 430, (150, 100, 240)),
                (860, 640, 130, 300, (240, 120, 200)),
                (340, 1350, 170, 380, (120, 220, 200)),
                (760, 1420, 150, 330, (200, 140, 250))]:
            crystal(d, px + drift, py, w, h, hue)
        text_centre(img, 300, "crystals hum the old songs", SANS, 42,
                    (200, 240, 255))
    elif scene == 4:
        # star bridge: traveller crosses a diagonal beam, comet passes
        gl = glow_layer(lambda d, w, h: d.polygon(
            [(60, 1500), (1020, 900), (1020, 960), (60, 1560)],
            fill=(255, 220, 150, 170)), 22)
        img = screen(img, gl)
        d = ImageDraw.Draw(img, "RGBA")
        prog = lt / 7.5
        tx = int(lerp(180, 900, prog))
        ty = int(lerp(1420, 1080, prog))
        traveller(d, tx, ty, 1.0, ft * 2.2)
        # comet
        cxm = int(lerp(1000, 120, prog))
        cym = int(lerp(300, 620, prog))
        d.line([cxm, cym, cxm + 220, cym - 90], fill=(255, 255, 255, 220),
               width=6)
        d.ellipse([cxm - 14, cym - 14, cxm + 14, cym + 14],
                  fill=(255, 240, 190, 255))
        text_centre(img, 300, "one step between the stars", SANS, 42,
                    (220, 210, 255))
    elif scene == 5:
        # nebula bloom + shooting stars
        gl = glow_layer(lambda d, w, h: d.ellipse(
            [w // 2 - 260, 700 - 260, w // 2 + 260, 700 + 260],
            fill=(255, 150, 140, 120)), 34)
        img = screen(img, gl)
        d = ImageDraw.Draw(img, "RGBA")
        for k in range(3):
            p = ((lt * 0.35 + k * 0.33) % 1.0)
            sx = int(lerp(950, 150, p))
            sy = int(200 + 420 * p + 120 * k)
            d.line([sx, sy, sx + 200, sy - 70], fill=(255, 255, 255, 200),
                   width=5)
        traveller(d, cx, 1560, 0.9, ft * 2.0)
        text_centre(img, 330, "the sky opens its eyes", SERIF, 66,
                    (255, 214, 180))
    elif scene == 6:
        # portal: bright gate, traveller before it, light rays
        gl = glow_layer(lambda d, w, h: d.ellipse(
            [w // 2 - 210, 760 - 330, w // 2 + 210, 760 + 330],
            fill=(255, 236, 170, 220)), 30)
        img = screen(img, gl)
        d = ImageDraw.Draw(img, "RGBA")
        d.ellipse([cx - 210, 430, cx + 210, 1090],
                  outline=(255, 240, 190, 255), width=10)
        d.ellipse([cx - 150, 500, cx + 150, 1020],
                  outline=(255, 200, 140, 220), width=5)
        traveller(d, cx, 1560, 1.05, ft * 2.4)
        text_centre(img, 300, "step through", SERIF, 84, (255, 236, 180))
    else:
        # closing: traveller under the stars again, orb raised high
        bob = 8 * math.sin(ft * 1.4)
        gl = glow_layer(lambda d, w, h: d.ellipse(
            [w // 2 + 92 - 190, 750 - 190, w // 2 + 92 + 190, 750 + 190],
            fill=(255, 200, 110, 150)), 26)
        img = screen(img, gl)
        d = ImageDraw.Draw(img, "RGBA")
        traveller(d, cx, cy + int(bob), 1.25, ft * 2.0)
        text_centre(img, 300, "ASTRAL AGE", SERIF, 110, (255, 226, 160))
        text_centre(img, 470, "the journey begins", SANS, 44,
                    (210, 190, 255))
    return img


def make_audio(path):
    """Original 60 s synth-pad score: slow chords + pentatonic plucks."""
    sr = 44100
    t = np.arange(sr * DUR) / sr
    audio = np.zeros_like(t)
    # chord roots (Hz): Am, F, C, G — 15 s each
    chords = [[110.0, 164.81, 220.0, 261.63, 329.63],
              [87.31, 174.61, 220.0, 261.63, 349.23],
              [130.81, 164.81, 196.0, 261.63, 329.63],
              [98.0, 146.83, 196.0, 246.94, 293.66]]
    for ci, freqs in enumerate(chords):
        seg = (t >= ci * 15) & (t < (ci + 1) * 15)
        tt = t - ci * 15
        env = np.minimum(1, tt / 3.0) * np.minimum(
            1, np.maximum(0, (15 - tt) / 3.0))
        for fi, fr in enumerate(freqs):
            det = 1.0 + 0.0015 * (1 if fi % 2 else -1)
            audio[seg] += (0.10 / len(freqs)) * env[seg] * (
                np.sin(2 * np.pi * fr * det * tt[seg])
                + 0.4 * np.sin(2 * np.pi * fr * 2 * tt[seg]))
        # slow shimmer tremolo
        audio[seg] *= 1 + 0.12 * np.sin(2 * np.pi * 0.11 * tt[seg])
    # pentatonic plucks (A C D E G across octaves)
    scale = [220.0, 261.63, 293.66, 329.63, 392.0, 440.0, 523.25, 587.33]
    notes = [(2.0, 0), (5.5, 2), (9.0, 4), (13.0, 3), (17.5, 5), (21.0, 4),
             (25.0, 6), (29.5, 5), (33.0, 7), (37.5, 6), (41.0, 4),
             (45.5, 5), (49.0, 7), (53.0, 6), (57.0, 4)]
    for start, idx in notes:
        fr = scale[idx]
        mask = (t >= start) & (t < start + 2.5)
        tt = t[mask] - start
        decay = np.exp(-tt * 2.2)
        audio[mask] += 0.16 * decay * np.sin(2 * np.pi * fr * tt)
        audio[mask] += 0.05 * decay * np.sin(2 * np.pi * fr * 2 * tt)
    # fade in/out + soft limiter
    fade = np.minimum(1, t / 2.0) * np.minimum(1, (DUR - t) / 2.0)
    audio *= fade
    audio = np.tanh(audio * 1.4) * 0.8
    stereo = np.column_stack([audio, audio * 0.96])
    pcm = (np.clip(stereo, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "video.mp4"
    start = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    end = int(sys.argv[3]) if len(sys.argv) > 3 else NFRAMES
    os.makedirs(FRAMES_DIR, exist_ok=True)
    if os.environ.get("ASTRAL_FRAMES_ONLY") != "1":
        make_audio("/tmp/astral-audio.wav")
    for f in range(start, end):
        out_path = os.path.join(FRAMES_DIR, "frame-%04d.jpg" % f)
        if os.path.exists(out_path):
            continue
        frame = render_frame(f)
        frame.save(out_path, quality=92)
        if f % 240 == 0:
            print("frame %d/%d" % (f, NFRAMES), flush=True)
    if os.environ.get("ASTRAL_FRAMES_ONLY") == "1":
        print("frames %d..%d done" % (start, end))
        return
    cmd = ["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS),
           "-i", os.path.join(FRAMES_DIR, "frame-%04d.jpg"),
           "-i", "/tmp/astral-audio.wav",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19",
           "-c:a", "aac", "-b:a", "128k", "-shortest", out]
    subprocess.run(cmd, check=True)
    print(out)


if __name__ == "__main__":
    main()
