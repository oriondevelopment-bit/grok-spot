"""480x480 circular UI for Echo Spot and desktop preview."""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from grok_spot.bot_face import DEMO_SEQUENCE, draw_grok_bot, load_fonts

logger = logging.getLogger("grok_spot.ui")


@dataclass
class UIState:
    mode: str = "idle"
    caption: str = ""
    audio_level: float = 0.0
    muted: bool = False
    timer_label: str | None = None
    status: str = "idle"
    persona: str = "snarky"
    alert: bool = False
    extra: dict = field(default_factory=dict)


def circle_mask_alpha(size: int) -> list[list[int]]:
    """Return a size x size alpha mask (255 inside the circle, 0 outside)."""
    radius = size / 2.0
    cx = cy = radius - 0.5
    mask: list[list[int]] = []
    for y in range(size):
        row = []
        for x in range(size):
            dx = x - cx
            dy = y - cy
            row.append(255 if (dx * dx + dy * dy) <= (radius - 1) ** 2 else 0)
        mask.append(row)
    return mask


def ensure_pygame(*, dummy: bool = False):
    if dummy:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    import pygame

    if not pygame.get_init():
        pygame.init()
    if not pygame.font.get_init():
        pygame.font.init()
    return pygame


def render_frame(
    state: UIState | None = None,
    t: float = 0.0,
    *,
    size: int = 480,
    circular: bool = True,
    transparent: bool = False,
    show_captions: bool = True,
    show_clock: bool = True,
    dummy: bool = True,
):
    """Render one Grok Bot frame to an offscreen pygame Surface."""
    pygame = ensure_pygame(dummy=dummy)
    frame_state = state or UIState()
    surface = pygame.Surface((size, size), pygame.SRCALPHA)
    fonts = load_fonts(pygame, size)
    draw_grok_bot(
        pygame,
        surface,
        frame_state,
        t,
        size=size,
        show_captions=show_captions,
        show_clock=show_clock,
        fonts=fonts,
        circular=circular,
        transparent=transparent,
    )
    return surface


def surface_to_png_bytes(surface) -> bytes:
    pygame = ensure_pygame(dummy=True)
    import io

    buffer = io.BytesIO()
    pygame.image.save(surface, buffer, "PNG")
    return buffer.getvalue()


class RoundUI:
    def __init__(
        self,
        size: int = 480,
        fps: int = 30,
        circular: bool = True,
        show_captions: bool = True,
        on_key: Callable[[str], None] | None = None,
        persona: str = "snarky",
    ):
        self.size = size
        self.fps = fps
        self.circular = circular
        self.show_captions = show_captions
        self.on_key = on_key
        self.state = UIState(persona=persona)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._started = threading.Event()
        self.error: str | None = None

    def update(self, **kwargs) -> None:
        with self._lock:
            extra = kwargs.pop("extra", None)
            for key, value in kwargs.items():
                if hasattr(self.state, key):
                    setattr(self.state, key, value)
            if isinstance(extra, dict):
                self.state.extra.update(extra)

    def snapshot(self) -> UIState:
        with self._lock:
            return UIState(
                mode=self.state.mode,
                caption=self.state.caption,
                audio_level=self.state.audio_level,
                muted=self.state.muted,
                timer_label=self.state.timer_label,
                status=self.state.status,
                persona=self.state.persona,
                alert=self.state.alert,
                extra=dict(self.state.extra),
            )

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="grok-spot-ui", daemon=True)
        self._thread.start()
        self._started.wait(timeout=5)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _run(self) -> None:
        try:
            pygame = ensure_pygame(dummy=False)
            pygame.display.set_caption("grok-spot")
            screen = pygame.display.set_mode((self.size, self.size))
        except Exception as exc:  # noqa: BLE001
            self.error = f"unable to open display: {exc}"
            logger.error(self.error)
            self._started.set()
            return

        clock = pygame.time.Clock()
        fonts = load_fonts(pygame, self.size)
        canvas = pygame.Surface((self.size, self.size), pygame.SRCALPHA)
        self._started.set()
        t0 = time.monotonic()

        while not self._stop.is_set():
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self._stop.set()
                elif event.type == pygame.KEYDOWN and self.on_key:
                    self.on_key(pygame.key.name(event.key))

            state = self.snapshot()
            t = time.monotonic() - t0
            draw_grok_bot(
                pygame,
                canvas,
                state,
                t,
                size=self.size,
                show_captions=self.show_captions,
                show_clock=True,
                fonts=fonts,
                circular=self.circular,
                transparent=False,
            )
            screen.fill((0, 0, 0))
            screen.blit(canvas, (0, 0))
            pygame.display.flip()
            clock.tick(self.fps)

        pygame.display.quit()


class HeadlessUI:
    def __init__(self) -> None:
        self.state = UIState()

    def update(self, **kwargs) -> None:
        extra = kwargs.pop("extra", None)
        for key, value in kwargs.items():
            if hasattr(self.state, key):
                setattr(self.state, key, value)
        if isinstance(extra, dict):
            self.state.extra.update(extra)

    def start(self) -> None:
        return None

    def stop(self) -> None:
        return None


def demo_state_at(elapsed: float) -> UIState:
    """Return the demo UI state for a looping showcase timeline."""
    cycle = sum(duration for _, duration in DEMO_SEQUENCE)
    t = elapsed % cycle
    cursor = 0.0
    mode = "idle"
    for name, duration in DEMO_SEQUENCE:
        if t < cursor + duration:
            mode = name
            break
        cursor += duration
    audio = 0.0
    persona = "snarky"
    caption = ""
    if mode == "listening":
        audio = 0.35 + 0.55 * abs(math.sin(elapsed * 6.0))
        caption = ""
    elif mode == "thinking":
        caption = ""
    elif mode == "speaking":
        audio = 0.4 + 0.5 * abs(math.sin(elapsed * 8.0))
        caption = "On it."
        persona = "friendly"
    elif mode == "snarky":
        audio = 0.45 + 0.45 * abs(math.sin(elapsed * 8.5))
        caption = "Obviously."
        persona = "snarky"
        mode = "speaking"
    return UIState(
        mode=mode,
        caption=caption,
        audio_level=audio,
        status=mode,
        persona=persona,
    )


def run_demo_ui(*, size: int = 480, fps: int = 30, seconds: float | None = None) -> int:
    """Cycle the round UI through showcase states. No API key or mic required."""
    try:
        pygame = ensure_pygame(dummy=False)
        pygame.display.set_caption("grok-spot demo")
        screen = pygame.display.set_mode((size, size))
    except Exception as exc:  # noqa: BLE001
        logger.error("unable to open demo display: %s", exc)
        return 1

    clock = pygame.time.Clock()
    fonts = load_fonts(pygame, size)
    canvas = pygame.Surface((size, size), pygame.SRCALPHA)
    t0 = time.monotonic()
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN and event.key in {pygame.K_ESCAPE, pygame.K_q}:
                running = False
        elapsed = time.monotonic() - t0
        if seconds is not None and elapsed >= seconds:
            break
        state = demo_state_at(elapsed)
        draw_grok_bot(
            pygame,
            canvas,
            state,
            elapsed,
            size=size,
            show_captions=True,
            show_clock=True,
            fonts=fonts,
            circular=True,
            transparent=False,
        )
        screen.fill((0, 0, 0))
        screen.blit(canvas, (0, 0))
        pygame.display.flip()
        clock.tick(fps)
    pygame.display.quit()
    return 0
