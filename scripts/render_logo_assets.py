#!/usr/bin/env python3
"""Render Grok Bot logo, state strip, and animated GIF from the live pygame UI."""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image  # noqa: E402

from grok_spot.ui import UIState, ensure_pygame, render_frame  # noqa: E402

ASSETS = ROOT / "assets"
SIZE = 480


def _surface_to_image(surface) -> Image.Image:
    pygame = ensure_pygame(dummy=True)
    raw = pygame.image.tostring(surface, "RGBA")
    return Image.frombytes("RGBA", surface.get_size(), raw)


def render_logo() -> Image.Image:
    state = UIState(mode="idle", persona="snarky", caption="")
    # t=0.4 keeps the eyes open and the idle smirk readable.
    surface = render_frame(
        state, 0.4, size=SIZE, circular=True, transparent=True, show_captions=False, show_clock=False
    )
    return _surface_to_image(surface)


def render_states() -> Image.Image:
    panels = [
        UIState(mode="idle", persona="snarky"),
        UIState(mode="listening", persona="snarky", audio_level=0.8, caption=""),
        UIState(mode="thinking", persona="snarky", caption=""),
        UIState(mode="speaking", persona="snarky", audio_level=0.85, caption="Obviously."),
    ]
    times = [0.4, 1.1, 2.0, 3.2]
    images = [
        _surface_to_image(
            render_frame(state, t, size=SIZE, circular=True, transparent=False, show_captions=True)
        )
        for state, t in zip(panels, times)
    ]
    gap = 16
    label_h = 36
    width = SIZE * 4 + gap * 5
    height = SIZE + gap * 2 + label_h
    strip = Image.new("RGBA", (width, height), (8, 9, 12, 255))
    labels = ["Idle", "Listening", "Thinking", "Speaking"]
    try:
        from PIL import ImageDraw, ImageFont

        draw = ImageDraw.Draw(strip)
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 20)
    except Exception:
        draw = None
        font = None
    for index, (image, label) in enumerate(zip(images, labels)):
        x = gap + index * (SIZE + gap)
        strip.paste(image, (x, gap), image)
        if draw and font:
            bbox = draw.textbbox((0, 0), label, font=font)
            tw = bbox[2] - bbox[0]
            draw.text((x + (SIZE - tw) / 2, gap + SIZE + 6), label, fill=(214, 222, 230, 255), font=font)
    return strip


def render_gif() -> list[Image.Image]:
    frames: list[Image.Image] = []
    # Idle with a blink, then listening, thinking, speaking.
    timeline: list[tuple[UIState, float]] = []
    for i in range(20):
        t = 2.15 + i / 12.0
        timeline.append((UIState(mode="idle", persona="snarky"), t))
    for i in range(14):
        t = 1.6 + i / 12.0
        level = 0.35 + 0.55 * abs(__import__("math").sin(t * 6))
        timeline.append((UIState(mode="listening", persona="snarky", audio_level=level, caption=""), t))
    for i in range(14):
        t = 2.9 + i / 12.0
        timeline.append((UIState(mode="thinking", persona="snarky", caption=""), t))
    for i in range(16):
        t = 4.2 + i / 12.0
        level = 0.4 + 0.5 * abs(__import__("math").sin(t * 8))
        timeline.append(
            (UIState(mode="speaking", persona="snarky", audio_level=level, caption="Obviously."), t)
        )
    for state, t in timeline:
        surface = render_frame(state, t, size=SIZE, circular=True, transparent=False, show_captions=True)
        frames.append(_surface_to_image(surface).convert("P", palette=Image.ADAPTIVE, colors=128))
    return frames


def main() -> int:
    ASSETS.mkdir(parents=True, exist_ok=True)
    logo = render_logo()
    logo.save(ASSETS / "grok-bot-logo.png")

    states = render_states()
    states.save(ASSETS / "grok-bot-states.png")

    frames = render_gif()
    frames[0].save(
        ASSETS / "grok-bot-animated.gif",
        save_all=True,
        append_images=frames[1:],
        duration=80,
        loop=0,
        optimize=False,
        disposal=2,
    )
    print(f"wrote {ASSETS / 'grok-bot-logo.png'}")
    print(f"wrote {ASSETS / 'grok-bot-states.png'}")
    print(f"wrote {ASSETS / 'grok-bot-animated.gif'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
